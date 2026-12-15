"""Automatic checks: schedule, detection, no duplicate incidents, roles; and the AI model choice."""

import asyncio
from datetime import timedelta
from types import SimpleNamespace

import pytest
from mcp.server.mcpserver import MCPServer
from pydantic import ValidationError

from aegisops.core.errors import ConflictError
from aegisops.domain.enums import IncidentStatus, Severity
from aegisops.domain.models import Actor, utcnow
from aegisops.services.audit import AuditService
from aegisops.services.automation import AUTO, STATE, AutomationConfig, AutomationService, problems
from aegisops.services.incidents import IncidentService
from aegisops.services.store import MemoryStore

ME = Actor(id="me")
HEALTHY = {"measured": True, "up": 1, "error_rate": 0.0, "db_pool_in_use": 3.0, "db_pool_max": 20.0, "p95_ms": 40}


@pytest.fixture
def world():
    metrics = {"payment-service": dict(HEALTHY), "user-service": dict(HEALTHY)}
    server = MCPServer("test")

    @server.tool()
    def service_health() -> dict:
        return {"services": [{"name": n} for n in metrics]}

    @server.tool()
    def service_metrics(service: str, window: str = "5m") -> dict:
        return metrics[service]

    store = MemoryStore()
    audit = AuditService(store)
    incidents = IncidentService(store, audit)
    started = []

    async def start(incident_id, actor):
        started.append(incident_id)

    permissions = {"service_health": "read_only", "service_metrics": "read_only"}
    auto = AutomationService(store, incidents, SimpleNamespace(start=start), audit, server, permissions)
    return SimpleNamespace(auto=auto, metrics=metrics, store=store, incidents=incidents, started=started)


@pytest.mark.parametrize(("every", "unit", "seconds"), [
    (10, "seconds", 10), (5, "minutes", 300), (2, "hours", 7200), (30, "days", 2_592_000)])  # fmt: skip
def test_schedule_units(every, unit, seconds):
    assert AutomationConfig(every=every, unit=unit).interval_s == seconds


@pytest.mark.parametrize(("every", "unit"), [(9, "seconds"), (31, "days"), (0, "minutes"), (5, "weeks")])
def test_schedule_limits(every, unit):
    with pytest.raises(ValidationError):
        AutomationConfig(every=every, unit=unit)


def test_limits_match_the_alert_rules():
    assert problems(HEALTHY) == []
    assert problems({"up": 0})[0][0] is Severity.CRITICAL
    assert problems({**HEALTHY, "error_rate": 0.05}) == []
    both = problems({**HEALTHY, "error_rate": 0.3, "db_pool_in_use": 20.0})
    assert [s for s, _ in both] == [Severity.HIGH, Severity.HIGH]


async def test_off_by_default_then_runs_once_per_interval(world):
    assert await world.auto.tick() is False
    await world.auto.save(AutomationConfig(enabled=True, every=10, unit="seconds"), ME)
    assert await world.auto.tick() is True
    assert await world.auto.tick() is False
    old = (utcnow() - timedelta(seconds=11)).isoformat()
    await world.store.save_setting(STATE, {"last_run_at": old}, "t")
    assert await world.auto.tick() is True
    await world.auto.save(AutomationConfig(enabled=False), ME)
    assert (await world.auto.view())["next_run_at"] is None
    assert world.started == []  # healthy services: nothing was investigated


async def test_fault_opens_one_incident_and_waits_after_it_ends(world):
    world.metrics["payment-service"]["error_rate"] = 0.4
    first = (await world.auto.run_now(ME))["last_result"]
    assert first["checked"] == 2 and len(first["opened"]) == 1 and world.started == first["opened"]
    again = (await world.auto.run_now(ME))["last_result"]
    assert again["opened"] == [] and again["problems"][0]["note"] == "already open"
    await world.incidents.transition(first["opened"][0], IncidentStatus.CANCELLED, AUTO, "test")
    quiet = (await world.auto.run_now(ME))["last_result"]
    assert quiet["opened"] == [] and quiet["problems"][0]["note"] == "quiet period"
    done = await world.incidents.get(first["opened"][0])
    done.updated_at = utcnow() - timedelta(minutes=31)
    await world.store.save_incident(done)
    assert len((await world.auto.run_now(ME))["last_result"]["opened"]) == 1


async def test_faults_of_one_check_share_one_incident(world):
    world.metrics["user-service"]["p95_ms"] = 2000
    world.metrics["payment-service"] |= {"error_rate": 0.4, "db_pool_in_use": 20.0}
    result = (await world.auto.run_now(ME))["last_result"]
    assert len(world.started) == 1 and len(result["problems"]) == 2
    incident = await world.incidents.get(world.started[0])
    assert incident.title.startswith("payment-service") and incident.severity is Severity.HIGH
    assert set(incident.affected_services) == {"payment-service", "user-service"}


async def test_unreadable_measurements_open_nothing(world):
    world.metrics["payment-service"] = {"measured": False, "up": 0}  # monitoring has no sample yet
    result = (await world.auto.run_now(ME))["last_result"]
    assert result["error"] and result["opened"] == [] and world.started == []


async def test_broken_monitoring_is_reported(world):
    del world.metrics["payment-service"]["error_rate"]
    world.auto._permissions = {}
    result = (await world.auto.run_now(ME))["last_result"]
    assert "Could not read" in result["error"] and world.started == []


async def test_down_is_confirmed_before_it_becomes_an_incident(world):
    world.auto.confirm_s = 0.05
    world.metrics["user-service"]["up"] = 0
    check = asyncio.create_task(world.auto.run_now(ME))
    await asyncio.sleep(0.02)
    world.metrics["user-service"]["up"] = 1  # it was only restarting
    await check
    assert world.started == []
    world.metrics["user-service"]["up"] = 0
    await world.auto.run_now(ME)
    assert len(world.started) == 1


async def test_two_checks_never_overlap(world):
    async with world.auto._lock() as mine:
        assert mine
        with pytest.raises(ConflictError):
            await world.auto.run_now(ME)


def test_api_roles_and_validation(client):
    viewer = {"X-AegisOps-User": "guest", "X-AegisOps-Roles": "viewer"}
    operator = {"X-AegisOps-User": "ops", "X-AegisOps-Roles": "operator"}
    body = {"enabled": True, "every": 30, "unit": "seconds"}
    assert client.get("/api/v1/automation", headers=viewer).json()["enabled"] is False
    assert client.put("/api/v1/automation", json=body, headers=viewer).status_code == 403
    assert client.put("/api/v1/automation", json={**body, "every": 1}, headers=operator).status_code == 422
    assert client.put("/api/v1/automation", json=body, headers=operator).json()["every"] == 30
    assert client.get("/api/v1/automation", headers=viewer).json()["enabled"] is True
    assert client.put("/api/v1/ai-model", json={"connection": "rules", "model": "signals"}, headers=operator).status_code == 403  # fmt: skip


def test_ai_model_choice_is_saved_and_used(client, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    url = "/api/v1/ai-model"
    assert client.put(url, json={"connection": "rules", "model": "signals"}).status_code == 200
    view = client.get(url).json()
    assert view["current"] == {"connection": "rules", "model": "signals"} and view["saved"]
    router = (
        asyncio.run(client.app.state.ai_models.router()) if client.app.state.settings.database_url is None else None
    )
    if router:
        assert router.default == router.reasoning == "rules:signals"
    missing = client.put(url, json={"connection": "anthropic", "model": "claude-opus-5-5"})
    assert missing.status_code == 409 and "ANTHROPIC_API_KEY" in missing.text
    assert client.post(f"{url}/test").json()["ok"] is True
    assert client.post(f"{url}/rules/connect").status_code == 409
