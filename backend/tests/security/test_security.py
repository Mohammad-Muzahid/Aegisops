"""Security tests: role checks, headers, approval expiry, secrets in logs."""

import asyncio
import logging
from datetime import timedelta

from aegisops.core.logging import redact


def _as(user, roles):
    return {"X-AegisOps-User": user, "X-AegisOps-Roles": roles}


def test_roles_are_enforced(client):
    guest, ops, lead = _as("guest", "viewer"), _as("ops.amina", "operator"), _as("lead.omar", "approver")
    body = {"title": "Payment API failing", "description": "HTTP 500"}
    assert client.post("/api/v1/incidents", json=body, headers=guest).status_code == 403
    inc = client.post("/api/v1/incidents", json=body, headers=ops).json()
    client.post(
        f"/api/v1/incidents/{inc['id']}/status", json={"status": "investigating", "reason": "start"}, headers=ops
    )
    apr = client.post(
        f"/api/v1/incidents/{inc['id']}/approvals",
        json={"action": "restart payment-service", "permission": "modification", "reason": "pool exhausted"},
        headers=ops,
    ).json()
    assert (
        client.post(f"/api/v1/approvals/{apr['id']}/approve", json={}, headers=ops).status_code == 403
    )  # operator is not approver
    assert client.post(f"/api/v1/approvals/{apr['id']}/approve", json={}, headers=lead).status_code == 200
    # every role can read what it works on; reading grants nothing else
    for who in (guest, ops, lead):
        assert client.get(f"/api/v1/incidents/{inc['id']}", headers=who).status_code == 200
        assert client.get("/api/v1/approvals", headers=who).status_code == 200
    assert client.post("/api/v1/incidents", json=body, headers=lead).status_code == 403  # approver is not operator


def test_security_headers(client):
    r = client.get("/health")
    assert r.headers["Content-Security-Policy"].startswith("default-src 'none'")
    assert r.headers["X-Frame-Options"] == "DENY"
    assert "Content-Security-Policy" not in client.get("/docs").headers  # the interactive docs need scripts


def test_secrets_never_reach_the_logs(caplog):
    from aegisops.core.logging import RedactingFilter

    assert redact("calling with api_key=sk-ant-REALLOOKINGKEY1234567890") == "calling with api_key=[redacted]"
    assert "[redacted]" in redact(
        "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJndWVzdCJ9.c2lnbmF0dXJlLXZhbHVl"
    )
    assert redact('{"password": "hunter2hunter2"}') == '{"password": "[redacted]"}'
    record = logging.LogRecord("t", logging.INFO, "", 0, "token=%s", ("ghp_" + "a" * 36,), None)
    RedactingFilter().filter(record)
    assert "ghp_" not in record.getMessage()


def test_expired_approvals_cannot_be_approved(client):
    ops = {"X-AegisOps-User": "ops.amina", "X-AegisOps-Roles": "operator"}
    lead = {"X-AegisOps-User": "lead.omar", "X-AegisOps-Roles": "approver"}
    inc = client.post(
        "/api/v1/incidents", json={"title": "Payment API failing", "description": "HTTP 500"}, headers=ops
    ).json()
    client.post(
        f"/api/v1/incidents/{inc['id']}/status", json={"status": "investigating", "reason": "start"}, headers=ops
    )
    apr = client.post(
        f"/api/v1/incidents/{inc['id']}/approvals",
        json={"action": "restart x", "permission": "modification", "reason": "pool exhausted"},
        headers=ops,
    ).json()
    store = client.app.state.store

    async def age() -> None:
        a = await store.get_approval(apr["id"])
        a.requested_at = a.requested_at - timedelta(hours=3)
        await store.save_approval(a)

    if hasattr(store, "_sessions"):
        client.portal.call(age)
    else:
        asyncio.run(age())
    r = client.post(f"/api/v1/approvals/{apr['id']}/approve", json={}, headers=lead)
    assert r.status_code == 409 and "expired" in r.json()["detail"]
