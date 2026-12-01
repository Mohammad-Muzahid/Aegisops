"""Runs evaluation scenarios through the real agents and LangGraph workflow.

Offline (default): tools answer from the scenario fixtures, so results are reproducible and need no Docker.
The model is either a deterministic stand-in that agrees with the signal ranking (`fake`, used in CI to
test the deterministic pipeline) or a real model (`ollama:qwen3:14b`, `anthropic:claude-opus-5-5`…).
Approval is given automatically by the evaluator so the full path (execute, validate) is measured.
"""

import re
import time
from pathlib import Path
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from aegisops.a2a.messages import MessageBus
from aegisops.agents.base import Agent, AgentContext
from aegisops.agents.database.agent import DatabaseAgent
from aegisops.agents.execute.agent import ExecutionAgent
from aegisops.agents.it_ops.agent import ItOpsAgent
from aegisops.agents.rca.agent import RcaAgent
from aegisops.agents.remediation.agent import RemediationAgent
from aegisops.agents.reporting.agent import ReportingAgent
from aegisops.agents.security.agent import SecurityAgent
from aegisops.agents.software_engineering.agent import SoftwareEngineeringAgent
from aegisops.agents.supervisor.agent import SupervisorAgent
from aegisops.agents.validation.agent import ValidationAgent
from aegisops.domain.enums import Severity
from aegisops.evaluation.metrics import ScenarioResult, score
from aegisops.evaluation.scenarios import FixtureGateway, Scenario
from aegisops.llm.base import LLMRequest
from aegisops.llm.providers.fake import FakeProvider
from aegisops.llm.router import ModelRouter, build_router
from aegisops.orchestration.checkpoints import serializer
from aegisops.orchestration.graph import build_graph
from aegisops.orchestration.guardrails import Limits
from aegisops.orchestration.runtime import AGENT_NAMES
from aegisops.orchestration.state import IncidentState
from aegisops.rag.knowledge import MemoryKnowledge

FIXTURE_REPO = "evaluation-fixture-repo"  # git and code tools answer from fixtures for this name


def agrees_with_signals(request: LLMRequest[Any]) -> dict[str, Any]:
    """Deterministic stand-in model: interprets nothing, agrees with the top signal-ranked cause."""
    name = request.schema.__name__
    if name == "_Review":
        text = request.messages[0]["content"]
        m = re.search(r"Candidates from signal scoring:\n- ([a-z_]+): support ([0-9.]+)", text)
        cause = m.group(1) if m else "unknown"
        return {
            "cause": cause,
            "confidence": float(m.group(2)) if m else 0.0,
            "explanation": f"Signals point to {cause}",
        }
    if name == "_Summary":
        return {"summary": "Evaluation run summary.", "recommendations": []}
    return {"statements": []}


def make_router(model: str, settings: Any) -> ModelRouter:
    if model == "fake":
        return ModelRouter({"fake": FakeProvider(agrees_with_signals)}, "fake:eval", "fake:eval")
    router = build_router(settings)
    router.default = router.reasoning = model
    return router


async def run_scenario(
    s: Scenario, router: ModelRouter, knowledge: MemoryKnowledge | None, limits: Limits
) -> ScenarioResult:
    approved: set[str] = set()
    gateway = FixtureGateway(s, approved)
    agents: dict[str, Agent] = {
        "supervisor": SupervisorAgent(), "it_ops": ItOpsAgent(), "database": DatabaseAgent(),
        "software_engineering": SoftwareEngineeringAgent(FIXTURE_REPO), "security": SecurityAgent(FIXTURE_REPO),
        "rca": RcaAgent(), "remediation": RemediationAgent(), "execute": ExecutionAgent(),
        "validate": ValidationAgent(settle_s=0, attempts=1, interval_s=0), "report": ReportingAgent(),
    }  # fmt: skip
    graph = build_graph(agents, limits, InMemorySaver(serde=serializer()))
    ctx = AgentContext(tools=gateway, llm=router, bus=MessageBus(AGENT_NAMES), limits=limits, knowledge=knowledge)
    config: Any = {"configurable": {"thread_id": s.incident_id, "ctx": ctx}}
    start = time.perf_counter()
    state = IncidentState(incident_id=s.incident_id, description=f"{s.title}. {s.description}",
                          severity=Severity(s.severity), affected_services=s.affected_services)  # fmt: skip
    await graph.ainvoke(state, config)
    snap = await graph.aget_state(config)
    if "approval" in snap.next:  # the evaluator approves, as a person would after reading the plan
        approved.add("EVAL-APPROVAL")
        await graph.aupdate_state(config, {"approval_id": "EVAL-APPROVAL"})
        await graph.ainvoke(Command(resume={"approved": True, "by": "evaluator"}), config)
        snap = await graph.aget_state(config)
    final = IncidentState.model_validate(snap.values).model_dump(mode="json")
    return score(s, final, gateway.history, router.totals(), time.perf_counter() - start, limits.confidence_threshold)


async def knowledge_base(folder: Path) -> MemoryKnowledge:
    from aegisops.memory.embeddings import HashEmbedder  # noqa: PLC0415

    kb = MemoryKnowledge(HashEmbedder())
    await kb.ingest(folder)
    return kb
