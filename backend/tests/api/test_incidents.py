OPERATOR = {"X-AegisOps-User": "ops.amina", "X-AegisOps-Roles": "operator"}
APPROVER = {"X-AegisOps-User": "lead.omar", "X-AegisOps-Roles": "approver"}
VIEWER = {"X-AegisOps-User": "guest", "X-AegisOps-Roles": "viewer"}
INCIDENT = {
    "title": "Payment API failing",
    "description": "HTTP 500 errors on /pay",
    "affected_services": ["payment-service"],
}


def create(client, body=INCIDENT, headers=OPERATOR):
    r = client.post("/api/v1/incidents", json=body, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def test_create_classifies_severity_and_records_timeline_and_audit(client):
    inc = create(client)
    assert inc["id"] == "INC-0001"
    assert inc["severity"] == "high"
    assert inc["status"] == "open"
    assert inc["created_by"] == "ops.amina"
    events = client.get(f"/api/v1/incidents/{inc['id']}/events").json()
    assert [e["type"] for e in events] == ["created"]
    audit = client.get("/api/v1/audit").json()["items"]
    assert audit[0]["action"] == "incident.create"
    assert audit[0]["actor"] == "ops.amina"


def test_explicit_severity_wins(client):
    assert create(client, {**INCIDENT, "severity": "critical"})["severity"] == "critical"


def test_idempotency_key_returns_the_same_incident(client):
    h = {**OPERATOR, "Idempotency-Key": "alert-42"}
    first = client.post("/api/v1/incidents", json=INCIDENT, headers=h)
    again = client.post("/api/v1/incidents", json=INCIDENT, headers=h)
    assert first.status_code == 201
    assert again.status_code == 200
    assert again.json()["id"] == first.json()["id"]
    assert client.get("/api/v1/incidents").json()["total"] == 1


def test_list_filters_and_pages(client):
    for i in range(3):
        create(client, {**INCIDENT, "title": f"Incident {i}"})
    page = client.get("/api/v1/incidents", params={"limit": 2}).json()
    assert page["total"] == 3
    assert len(page["items"]) == 2
    assert page["items"][0]["title"] == "Incident 2"  # newest first
    assert client.get("/api/v1/incidents", params={"status": "resolved"}).json()["total"] == 0


def test_unknown_incident_is_404_with_code(client):
    r = client.get("/api/v1/incidents/INC-9999")
    assert r.status_code == 404
    assert r.json()["code"] == "not_found"


def test_bad_input_is_refused(client):
    assert client.post("/api/v1/incidents", json={"title": "x", "description": "y"}).status_code == 422
    bad = {**INCIDENT, "affected_services": ["../etc/passwd"]}
    assert client.post("/api/v1/incidents", json=bad).status_code == 422
    assert client.get("/api/v1/incidents", params={"limit": 1000}).status_code == 422


def test_viewer_cannot_create(client):
    r = client.post("/api/v1/incidents", json=INCIDENT, headers=VIEWER)
    assert r.status_code == 403


def test_unknown_role_is_refused(client):
    r = client.get("/api/v1/incidents", headers={"X-AegisOps-Roles": "superuser"})
    assert r.status_code == 400


def test_status_flow_and_resolution_needs_validation(client):
    inc = create(client)
    url = f"/api/v1/incidents/{inc['id']}/status"
    for s in ("investigating", "executing", "validating"):
        assert client.post(url, json={"status": s, "reason": "next step"}).status_code == 200
    refused = client.post(url, json={"status": "resolved", "reason": "looks fine"})
    assert refused.status_code == 409
    ok = client.post(url, json={"status": "resolved", "reason": "checks green", "validation_passed": True})
    assert ok.status_code == 200
    assert ok.json()["resolved_at"] is not None
    assert client.post(url, json={"status": "investigating", "reason": "again"}).status_code == 409


def test_invalid_transition_is_409(client):
    inc = create(client)
    r = client.post(f"/api/v1/incidents/{inc['id']}/status", json={"status": "executing", "reason": "skip"})
    assert r.status_code == 409
    assert r.json()["code"] == "conflict"


def test_cancel_and_notes(client):
    inc = create(client)
    note = client.post(f"/api/v1/incidents/{inc['id']}/notes", json={"message": "Customer reported"})
    assert note.status_code == 201
    assert (
        client.post(f"/api/v1/incidents/{inc['id']}/cancel", json={"reason": "duplicate"}).json()["status"]
        == "cancelled"
    )
    assert client.post(f"/api/v1/incidents/{inc['id']}/cancel", json={"reason": "again"}).status_code == 409


def test_production_refuses_the_development_identity(settings):
    from fastapi.testclient import TestClient

    from aegisops.core.config import Environment
    from aegisops.main import create_app

    settings.environment = Environment.PRODUCTION
    r = TestClient(create_app(settings)).get("/api/v1/incidents")
    assert r.status_code == 401


def test_response_headers(client):
    r = client.get("/health", headers={"X-Request-ID": "abc-123"})
    assert r.headers["X-Request-ID"] == "abc-123"
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert "app;dur=" in r.headers["Server-Timing"]
    evil = client.get("/health", headers={"X-Request-ID": "<script>"})
    assert evil.headers["X-Request-ID"] != "<script>"
