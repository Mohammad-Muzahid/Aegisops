"""End to end through the API: incident → investigation → approval → execution → validation → resolved.

Real graph, real agents, real gateway and approval checks; the environment is a fake MCP server (a payment
service with an exhausted database pool that recovers once the fix is applied) and the model is scripted.
"""

import time
from typing import Any

import pytest
from fastapi.testclient import TestClient
from mcp.server.mcpserver import MCPServer

from aegisops.llm.providers.fake import FakeProvider
from aegisops.llm.router import ModelRouter
from aegisops.main import create_app
from aegisops.memory.embeddings import HashEmbedder
from aegisops.memory.long_term import MemoryLongTerm
from aegisops.orchestration import runtime as rt
from aegisops.orchestration.graph import build_graph
from aegisops.rag.knowledge import MemoryKnowledge
from tests.agents.fakes import DB_EXHAUSTION

OPERATOR = {"X-AegisOps-User": "ops.amina", "X-AegisOps-Roles": "operator"}
APPROVER = {"X-AegisOps-User": "lead.omar", "X-AegisOps-Roles": "approver"}


class World:
    """The fake environment: broken until clear_fault + restart are executed."""

    def __init__(self) -> None:
        self.fixed = False
        self.actions: list[str] = []

    def server(self) -> MCPServer:
        s = MCPServer("fake-env")
        healthy = {**DB_EXHAUSTION["service_metrics"], "error_rate": 0.0, "p95_ms": 40, "db_pool_in_use": 2}

        @s.tool()
        def service_health() -> dict:
            return DB_EXHAUSTION["service_health"]

        @s.tool()
        def service_metrics(service: str, window: str = "5m") -> dict:
            return healthy if self.fixed else DB_EXHAUSTION["service_metrics"]

        @s.tool()
        def logs_search(service: str, level: str = "warning", window: str = "15m", limit: int = 100) -> dict:
            return {"counts": {}, "lines": []} if self.fixed else DB_EXHAUSTION["logs_search"]

        @s.tool()
        def traces_slowest(service: str, window: str = "15m", limit: int = 10) -> dict:
            return DB_EXHAUSTION["traces_slowest"]

        @s.tool()
        def db_stats() -> dict:
            return DB_EXHAUSTION["db_stats"]

        @s.tool()
        def deployments_recent(limit: int = 10) -> dict:
            return DB_EXHAUSTION["deployments_recent"]

        @s.tool()
        def security_events(window: str = "15m") -> dict:
            return DB_EXHAUSTION["security_events"]

        @s.tool()
        def clear_fault(fault: str) -> dict:
            self.actions.append(f"clear_fault {fault}")
            self.fixed = True
            return {"cleared": fault}

        @s.tool()
        def restart_service(service: str) -> dict:
            self.actions.append(f"restart_service {service}")
            return {"restarted": service}

        return s


PERMS = {
    name: "read_only"
    for name in (
        "service_health",
        "service_metrics",
        "logs_search",
        "traces_slowest",
        "db_stats",
        "deployments_recent",
        "security_events",
    )
} | {"clear_fault": "modification", "restart_service": "modification"}


def answer(request) -> dict[str, Any]:
    name = request.schema.__name__
    if name == "_Review":
        return {
            "cause": "database_connection_exhaustion",
            "confidence": 0.9,
            "explanation": "Pool at its limit with waiting requests and held transactions",
            "supporting_evidence": [],
        }
    if name == "_Summary":
        return {
            "summary": "Payment errors were caused by an exhausted database pool; fixed and verified.",
            "recommendations": ["Add a pool alert"],
        }
    return {"statements": []}


@pytest.fixture
def world():
    return World()


@pytest.fixture
def app_client(settings, world):
    async def runtime_factory(saver):
        lim = rt.limits(settings)
        agents = rt.agents(settings, rt.Path("/nonexistent"))
        knowledge = MemoryKnowledge(HashEmbedder())
        await knowledge.ingest(rt.Path(__file__).resolve().parents[3] / "docs" / "runbooks")
        return rt.Runtime(
            build_graph(agents, lim, saver), lim, knowledge, MemoryLongTerm(HashEmbedder()), world.server(), PERMS
        )

    def router_factory():
        return ModelRouter({"fake": FakeProvider(answer)}, "fake:small", "fake:strong")

    with TestClient(create_app(settings, runtime_factory=runtime_factory, router_factory=router_factory)) as c:
        yield c


def wait(client, incident_id, statuses, timeout=20):
    deadline = time.time() + timeout
    while time.time() < deadline:
        r = client.get(f"/api/v1/incidents/{incident_id}/investigation")
        if r.status_code == 200 and r.json()["status"] in statuses:
            return r.json()
        time.sleep(0.1)
    raise AssertionError(
        f"investigation did not reach {statuses}: {r.json() if r.status_code == 200 else r.status_code}"
    )


def test_full_flow_pauses_for_approval_and_resolves_after_validation(app_client, world):
    c = app_client
    inc = c.post(
        "/api/v1/incidents",
        json={
            "title": "Investigate why the payment API is failing",
            "description": "payment API returning HTTP 500",
            "affected_services": ["payment-service"],
        },
        headers=OPERATOR,
    ).json()
    assert c.post(f"/api/v1/incidents/{inc['id']}/investigate", headers=OPERATOR).status_code == 202
    snap = wait(c, inc["id"], {"awaiting_approval"})

    state = snap["state"]
    assert state["root_cause_candidates"][0]["cause"] == "database_connection_exhaustion"
    assert state["confidence"] >= 0.7
    assert any(e["source"] == "runbook" and not e["live"] for e in state["evidence"])  # cited knowledge, not proof
    assert world.actions == []  # nothing changed before approval
    assert c.get(f"/api/v1/incidents/{inc['id']}").json()["status"] == "awaiting_approval"
    [approval] = c.get("/api/v1/approvals", params={"status": "pending"}).json()
    assert approval["params"]["tools"] == ["clear_fault", "restart_service"]
    assert approval["risk"] == "high"

    assert (
        c.post(f"/api/v1/approvals/{approval['id']}/approve", json={"note": "go"}, headers=APPROVER).status_code == 200
    )
    final = wait(c, inc["id"], {"finished"})
    assert world.actions == ["clear_fault db_connection_exhaustion", "restart_service payment-service"]
    assert final["report"]["status"] == "resolved"
    assert final["state"]["validation_result"]["passed"] is True
    incident = c.get(f"/api/v1/incidents/{inc['id']}").json()
    assert (incident["status"], incident["root_cause"]) == ("resolved", "database_connection_exhaustion")
    audit = [a["action"] for a in c.get("/api/v1/audit", params={"limit": 200}).json()["items"]]
    assert "tool.call" in audit and "approval.approve" in audit and "investigation.finish" in audit
    assert final["usage"]["calls"] >= 2
    [row] = c.get("/api/v1/investigations").json()
    assert (row["incident_id"], row["status"]) == (inc["id"], "finished") and row["outcome"].startswith("resolved")
    assert {"it_ops", "execute"} <= {a["agent"] for a in row["agent_runs"]}


def test_rejection_changes_nothing(app_client, world):
    c = app_client
    inc = c.post(
        "/api/v1/incidents",
        json={
            "title": "Payment API failing",
            "description": "HTTP 500 on /pay",
            "affected_services": ["payment-service"],
        },
        headers=OPERATOR,
    ).json()
    c.post(f"/api/v1/incidents/{inc['id']}/investigate", headers=OPERATOR)
    wait(c, inc["id"], {"awaiting_approval"})
    [approval] = c.get("/api/v1/approvals", params={"status": "pending"}).json()
    c.post(f"/api/v1/approvals/{approval['id']}/reject", json={"note": "not now"}, headers=APPROVER)
    final = wait(c, inc["id"], {"finished"})
    assert world.actions == []
    assert final["report"]["approval"] == "rejected"
    assert c.get(f"/api/v1/incidents/{inc['id']}").json()["status"] == "investigating"


def test_cannot_start_twice(app_client):
    c = app_client
    inc = c.post(
        "/api/v1/incidents", json={"title": "Payment API failing", "description": "HTTP 500"}, headers=OPERATOR
    ).json()
    c.post(f"/api/v1/incidents/{inc['id']}/investigate", headers=OPERATOR)
    wait(c, inc["id"], {"awaiting_approval", "finished"})
    again = c.post(f"/api/v1/incidents/{inc['id']}/investigate", headers=OPERATOR)
    assert again.status_code in (202, 409)
    assert c.get("/api/v1/investigations/graph").json()["nodes"][0] == "supervisor"


def test_dashboard_can_call_read_tools_but_never_changing_ones(app_client, world):
    c = app_client
    names = {t["name"]: t["permission"] for t in c.get("/api/v1/tools").json()}
    assert names["service_metrics"] == "read_only"
    assert c.post("/api/v1/tools/service_metrics", json={"service": "payment-service"}).json()["db_pool_in_use"] == 20
    refused = c.post("/api/v1/tools/restart_service", json={"service": "payment-service"})
    assert refused.status_code == 403
    assert world.actions == []
    assert c.post("/api/v1/tools/nope", json={}).status_code == 404


def test_investigation_snapshots_keep_their_thread_in_postgres():
    import asyncio

    from aegisops.database.session import make_engine, make_sessions
    from aegisops.database.store import PgStore
    from aegisops.domain.models import Incident
    from tests.conftest import TEST_DB, db_ready_async

    async def run():
        if not await db_ready_async():
            pytest.skip("test database not reachable")
        engine = make_engine(TEST_DB)
        try:
            store = PgStore(make_sessions(engine))
            await store.save_incident(Incident(id="INC-T1", title="t", description="d", severity="low", created_by="x"))
            await store.save_investigation(
                "INC-T1",
                {
                    "status": "running",
                    "progress": {"supervisor": {"status": "done"}},
                    "thread": "INC-T1:1",
                    "agent_runs": [{"agent": "rca"}],
                    "usage": {"calls": 2},
                },
            )
            got = await store.get_investigation("INC-T1")
            assert got["thread"] == "INC-T1:1"
            assert got["progress"] == {"supervisor": {"status": "done"}}
            assert got["usage"] == {"calls": 2} and got["agent_runs"] == [{"agent": "rca"}]
            assert (await store.list_investigations(5))[0]["agent_runs"] == [{"agent": "rca"}]
        finally:
            await engine.dispose()

    asyncio.run(run())
