"""The workflow with scripted agents: routing, parallel specialists, approval pause and resume, failure
recovery, guardrails and checkpoints. Real agents are tested in Phase 6."""

from typing import Any

import pytest
from langgraph.types import Command

from aegisops.a2a.messages import MessageBus
from aegisops.agents.base import AgentContext, AgentResult
from aegisops.domain.enums import ApprovalStatus, IncidentStatus, StatementKind, ToolPermission
from aegisops.llm.providers.fake import FakeProvider
from aegisops.llm.router import ModelRouter
from aegisops.orchestration.checkpoints import checkpointer
from aegisops.orchestration.graph import build_graph
from aegisops.orchestration.guardrails import Limits
from aegisops.orchestration.state import Evidence, Finding, IncidentState, RemediationPlan, RemediationStep
from tests.conftest import TEST_DB, db_ready_async


class Scripted:
    def __init__(self, name: str, fn=None, fail: bool = False) -> None:
        self.name, self.fn, self.fail, self.runs = name, fn, fail, 0

    async def run(self, state: IncidentState, ctx: AgentContext) -> AgentResult:
        self.runs += 1
        if self.fail:
            raise RuntimeError("tool backend down")
        return self.fn(state) if self.fn else AgentResult()


def specialist(name: str):
    return Scripted(name, lambda s: AgentResult(
        evidence=[Evidence(id=f"{name}-1", source="metrics", tool="t", summary=f"{name} saw it")],
        findings=[Finding(agent=name, kind=StatementKind.OBSERVATION, statement="seen", confidence=0.9)],
        tool_calls=2,
    ))  # fmt: skip


def agents(permission=ToolPermission.MODIFICATION, validation_passes=True, **overrides: Any):
    plan = RemediationPlan(
        steps=[RemediationStep(action="restart_service", target="payment-service", description="restart",
                               permission=permission)],
        rollback="none", validation=["error rate < 1%"],
    )  # fmt: skip
    base = {
        "supervisor": Scripted(
            "supervisor",
            lambda s: AgentResult(
                updates={
                    "plan": ["it_ops", "database"],
                    "iterations": s.iterations + 1,
                    "classification": "api_failure",
                }
            ),
        ),
        "it_ops": specialist("it_ops"),
        "software_engineering": specialist("software_engineering"),
        "security": specialist("security"),
        "database": specialist("database"),
        "rca": Scripted("rca", lambda s: AgentResult(updates={"confidence": 0.85})),
        "remediation": Scripted("remediation", lambda s: AgentResult(updates={"remediation_plan": plan})),
        "execute": Scripted("execute", lambda s: AgentResult(updates={"execution_result": {"ok": True}})),
        "validate": Scripted(
            "validate", lambda s: AgentResult(updates={"validation_result": {"passed": validation_passes}})
        ),
        "report": Scripted("report", lambda s: AgentResult(updates={"report": {"done": True}})),
    }
    base.update(overrides)
    return base


def ctx() -> AgentContext:
    router = ModelRouter({"fake": FakeProvider(lambda r: {})}, "fake:a", "fake:b")
    return AgentContext(tools=None, llm=router, bus=MessageBus(set()), limits=Limits())  # type: ignore[arg-type]


def cfg(thread: str) -> dict[str, Any]:
    return {"configurable": {"thread_id": thread, "ctx": ctx()}}


def start() -> IncidentState:
    return IncidentState(incident_id="INC-0001", description="payment API failing")


async def test_only_chosen_specialists_run_in_parallel_and_merge():
    a = agents(permission=ToolPermission.READ_ONLY)
    async with checkpointer(None) as cp:
        out = await build_graph(a, Limits(), cp).ainvoke(start(), cfg("t1"))
    assert a["it_ops"].runs == 1 and a["database"].runs == 1
    assert a["security"].runs == 0 and a["software_engineering"].runs == 0
    assert {e.id for e in out["evidence"]} == {"it_ops-1", "database-1"}
    assert out["tool_calls"] == 4
    assert out["report"] == {"done": True}


async def test_risky_plan_pauses_for_approval_and_resumes():
    a = agents()
    async with checkpointer(None) as cp:
        graph = build_graph(a, Limits(), cp)
        first = await graph.ainvoke(start(), cfg("t2"))
        assert "__interrupt__" in first
        assert a["execute"].runs == 0  # nothing executed before a person decided
        pending = first["__interrupt__"][0].value
        assert pending["steps"][0]["action"] == "restart_service"
        out = await graph.ainvoke(Command(resume={"approved": True, "by": "lead.omar"}), cfg("t2"))
    assert out["approval_status"] == ApprovalStatus.APPROVED
    assert a["execute"].runs == 1 and out["report"] == {"done": True}


async def test_rejection_skips_execution():
    a = agents()
    async with checkpointer(None) as cp:
        graph = build_graph(a, Limits(), cp)
        await graph.ainvoke(start(), cfg("t3"))
        out = await graph.ainvoke(Command(resume={"approved": False, "by": "lead.omar", "note": "no"}), cfg("t3"))
    assert a["execute"].runs == 0
    assert out["status"] == IncidentStatus.INVESTIGATING


async def test_low_confidence_never_acts():
    a = agents(rca=Scripted("rca", lambda s: AgentResult(updates={"confidence": 0.4})))
    async with checkpointer(None) as cp:
        out = await build_graph(a, Limits(confidence_threshold=0.7), cp).ainvoke(start(), cfg("t4"))
    assert "__interrupt__" not in out
    assert a["execute"].runs == 0


async def test_failed_agent_is_recorded_and_investigation_continues():
    a = agents(permission=ToolPermission.READ_ONLY, database=Scripted("database", fail=True))
    async with checkpointer(None) as cp:
        out = await build_graph(a, Limits(), cp).ainvoke(start(), cfg("t5"))
    assert any("database failed" in f.statement for f in out["agent_findings"])
    assert out["report"] == {"done": True}


async def test_failed_validation_reinvestigates_until_the_limit():
    a = agents(permission=ToolPermission.READ_ONLY, validation_passes=False)
    async with checkpointer(None) as cp:
        out = await build_graph(a, Limits(max_iterations=2), cp).ainvoke(start(), cfg("t6"))
    assert a["supervisor"].runs == 2  # one retry round, then stop
    assert out["iterations"] == 2
    assert out["report"] == {"done": True}


async def test_checkpoint_in_postgres_survives_a_new_graph_instance():
    if not await db_ready_async():
        pytest.skip("test database not reachable")
    a = agents()
    async with checkpointer(TEST_DB) as cp:
        await build_graph(a, Limits(), cp).ainvoke(start(), cfg("pg-1"))
    async with checkpointer(TEST_DB) as cp:  # "after a restart": new saver, new graph
        graph = build_graph(a, Limits(), cp)
        snapshot = await graph.aget_state(cfg("pg-1"))
        assert snapshot.next == ("approval",)
        out = await graph.ainvoke(Command(resume={"approved": True, "by": "x"}), cfg("pg-1"))
    assert out["report"] == {"done": True}
