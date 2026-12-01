"""Security tests: sign-in, tokens, role checks, development identity, rate limits, headers, approval expiry,
secrets in logs, and refusal of changing tools from the dashboard."""

import asyncio
import logging
from datetime import timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from aegisops.core.config import Environment, Settings
from aegisops.core.logging import redact
from aegisops.domain.enums import Role
from aegisops.main import create_app
from aegisops.security import tokens
from aegisops.security.passwords import hash_password, verify_password

SECRET = "x" * 40


@pytest.fixture
def secure(settings: Settings):
    s = settings.model_copy(
        update={"auth_secret": SecretStr(SECRET), "allow_dev_identity": False, "login_rate_limit_per_minute": 5}
    )
    with TestClient(create_app(s)) as c:
        users = c.app.state.users
        for name, roles in (
            ("admin", [Role.ADMIN]),
            ("ops.amina", [Role.OPERATOR]),
            ("lead.omar", [Role.APPROVER]),
            ("guest", [Role.VIEWER]),
        ):
            c.portal.call(users.upsert, name, name.title(), roles, f"{name}-correct-horse")
        yield c


def login(c, user, password=None):
    r = c.post("/api/v1/auth/login", json={"username": user, "password": password or f"{user}-correct-horse"})
    return r


def bearer(c, user):
    return {"Authorization": f"Bearer {login(c, user).json()['access_token']}"}


def test_passwords_are_hashed_and_checked():
    h = hash_password("correct-horse-battery")
    assert "correct-horse" not in h and h.startswith("$argon2id$")
    assert verify_password("correct-horse-battery", h)
    assert not verify_password("wrong", h)
    assert not verify_password("anything", None)
    with pytest.raises(ValueError):
        hash_password("short")


def test_login_and_me(secure):
    r = login(secure, "ops.amina")
    assert r.status_code == 200 and r.json()["user"]["roles"] == ["operator"]
    me = secure.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"}).json()
    assert me == {"username": "ops.amina", "roles": ["operator"]}


def test_wrong_password_and_unknown_user_look_the_same(secure):
    a = login(secure, "ops.amina", "nope")
    b = login(secure, "nobody", "nope")
    assert a.status_code == b.status_code == 401
    assert a.json()["detail"] == b.json()["detail"]
    actions = [x["action"] for x in secure.get("/api/v1/audit", headers=bearer(secure, "guest")).json()["items"]]
    assert actions.count("auth.login_failed") == 2


def test_dev_identity_refused_when_disabled(secure):
    r = secure.get("/api/v1/incidents", headers={"X-AegisOps-User": "x", "X-AegisOps-Roles": "admin"})
    assert r.status_code == 401
    assert secure.get("/api/v1/auth/mode").json() == {"dev_identity": False, "sign_in": True}


def test_tampered_forged_and_expired_tokens_are_refused(secure):
    good = login(secure, "guest").json()["access_token"]
    head, body, sig = good.split(".")
    tampered = f"{head}.{body[:-2]}xx.{sig}"
    forged = jwt.encode(
        {"sub": "guest", "roles": ["admin"], "iss": "aegisops", "exp": 9999999999}, "attacker-secret", algorithm="HS256"
    )
    none_alg = jwt.encode(
        {"sub": "guest", "roles": ["admin"], "iss": "aegisops", "exp": 9999999999}, None, algorithm="none"
    )
    expired, _ = tokens.issue("guest", [Role.VIEWER], SECRET, ttl_minutes=-1)
    for t in (tampered, forged, none_alg, expired):
        assert secure.get("/api/v1/incidents", headers={"Authorization": f"Bearer {t}"}).status_code == 401


def test_roles_are_enforced(secure):
    guest, ops, lead = bearer(secure, "guest"), bearer(secure, "ops.amina"), bearer(secure, "lead.omar")
    body = {"title": "Payment API failing", "description": "HTTP 500"}
    assert secure.post("/api/v1/incidents", json=body, headers=guest).status_code == 403
    inc = secure.post("/api/v1/incidents", json=body, headers=ops).json()
    secure.post(
        f"/api/v1/incidents/{inc['id']}/status", json={"status": "investigating", "reason": "start"}, headers=ops
    )
    apr = secure.post(
        f"/api/v1/incidents/{inc['id']}/approvals",
        json={"action": "restart payment-service", "permission": "modification", "reason": "pool exhausted"},
        headers=ops,
    ).json()
    assert (
        secure.post(f"/api/v1/approvals/{apr['id']}/approve", json={}, headers=ops).status_code == 403
    )  # operator is not approver
    assert secure.post(f"/api/v1/approvals/{apr['id']}/approve", json={}, headers=lead).status_code == 200
    assert secure.get("/api/v1/auth/users", headers=ops).status_code == 403
    assert secure.get("/api/v1/auth/users", headers=bearer(secure, "admin")).status_code == 200
    # every role can read what it works on; reading grants nothing else
    for who in (guest, ops, lead):
        assert secure.get(f"/api/v1/incidents/{inc['id']}", headers=who).status_code == 200
        assert secure.get("/api/v1/approvals", headers=who).status_code == 200
    assert secure.post("/api/v1/incidents", json=body, headers=lead).status_code == 403  # approver is not operator


def test_admin_cannot_lock_themselves_out(secure):
    admin = bearer(secure, "admin")
    r = secure.put("/api/v1/auth/users", json={"username": "admin", "roles": ["viewer"]}, headers=admin)
    assert r.status_code == 409


def test_login_is_rate_limited(secure):
    codes = [login(secure, "ops.amina", "wrong").status_code for _ in range(7)]
    assert codes[:5] == [401] * 5
    assert 429 in codes[5:]


def test_security_headers(secure):
    r = secure.get("/health")
    assert r.headers["Content-Security-Policy"].startswith("default-src 'none'")
    assert r.headers["X-Frame-Options"] == "DENY"
    assert "Content-Security-Policy" not in secure.get("/docs").headers  # the interactive docs need scripts


def test_production_requires_a_strong_secret():
    with pytest.raises(ValueError):
        Settings(environment=Environment.PRODUCTION, _env_file=None)  # type: ignore[call-arg]
    Settings(environment=Environment.PRODUCTION, auth_secret=SecretStr(SECRET), _env_file=None)  # type: ignore[call-arg]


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
