from tests.api.test_incidents import APPROVER, INCIDENT, OPERATOR, VIEWER

RESTART = {
    "action": "restart payment-service",
    "permission": "modification",
    "reason": "pool exhausted",
    "rollback": "none needed",
}


def investigating(client):
    inc = client.post("/api/v1/incidents", json=INCIDENT, headers=OPERATOR).json()
    client.post(f"/api/v1/incidents/{inc['id']}/status", json={"status": "investigating", "reason": "start"})
    return inc


def request(client, inc, body=RESTART):
    r = client.post(f"/api/v1/incidents/{inc['id']}/approvals", json=body, headers=OPERATOR)
    assert r.status_code == 201, r.text
    return r.json()


def test_request_sets_risk_and_waits(client):
    inc = investigating(client)
    apr = request(client, inc)
    assert apr["status"] == "pending"
    assert apr["risk"] == "high"  # modification during a high-severity incident
    assert client.get(f"/api/v1/incidents/{inc['id']}").json()["status"] == "awaiting_approval"
    assert len(client.get("/api/v1/approvals", params={"status": "pending"}).json()) == 1


def test_read_only_actions_need_no_approval(client):
    inc = investigating(client)
    r = client.post(
        f"/api/v1/incidents/{inc['id']}/approvals",
        json={**RESTART, "permission": "read_only"},
        headers=OPERATOR,
    )
    assert r.status_code == 409


def test_approve_moves_incident_to_executing(client):
    inc = investigating(client)
    apr = request(client, inc)
    r = client.post(f"/api/v1/approvals/{apr['id']}/approve", json={"note": "go"}, headers=APPROVER)
    assert r.status_code == 200
    assert r.json()["decided_by"] == "lead.omar"
    assert client.get(f"/api/v1/incidents/{inc['id']}").json()["status"] == "executing"
    again = client.post(f"/api/v1/approvals/{apr['id']}/reject", json={}, headers=APPROVER)
    assert again.status_code == 409


def test_reject_returns_incident_to_investigation(client):
    inc = investigating(client)
    apr = request(client, inc)
    client.post(f"/api/v1/approvals/{apr['id']}/reject", json={"note": "too risky"}, headers=APPROVER)
    assert client.get(f"/api/v1/incidents/{inc['id']}").json()["status"] == "investigating"


def test_only_approvers_decide_and_never_their_own(client):
    inc = investigating(client)
    apr = request(client, inc)
    assert client.post(f"/api/v1/approvals/{apr['id']}/approve", json={}, headers=VIEWER).status_code == 403
    own = {"X-AegisOps-User": "ops.amina", "X-AegisOps-Roles": "operator,approver"}
    assert client.post(f"/api/v1/approvals/{apr['id']}/approve", json={}, headers=own).status_code == 403


def test_every_decision_is_audited_and_on_the_timeline(client):
    inc = investigating(client)
    apr = request(client, inc)
    client.post(f"/api/v1/approvals/{apr['id']}/approve", json={"note": "go"}, headers=APPROVER)
    actions = [a["action"] for a in client.get("/api/v1/audit").json()["items"]]
    assert "approval.request" in actions
    assert "approval.approve" in actions
    types = [e["type"] for e in client.get(f"/api/v1/incidents/{inc['id']}/events").json()]
    assert "approval_requested" in types
    assert "approval_decided" in types


def test_dashboard_summary(client):
    inc = investigating(client)
    request(client, inc)
    s = client.get("/api/v1/dashboard/summary").json()
    assert s["incidents_active"] == 1
    assert s["approvals_pending"] == 1
    assert s["by_status"] == {"awaiting_approval": 1}
