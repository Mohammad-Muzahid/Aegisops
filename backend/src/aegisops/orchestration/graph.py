"""The investigation workflow as a LangGraph state graph.

    supervisor ─► it_ops ┐
               ├► software_engineering ┤  (in parallel, only those the supervisor chose)
               ├► security ┤
               └► database ┘─► rca ─► remediation ─┬─► approval (pauses for a person) ─► execute
                                                    ├─► execute ─► validate ─┬─► report
                                                    └─► report               └─► supervisor (next round)

Each node runs one agent with a timeout. An agent that fails or times out is recorded as an observation and
the investigation continues with the other agents' evidence. The approval node uses `interrupt`: the graph
stops, the checkpoint is saved, and it resumes only with a person's decision.
How to add an agent: register it in the `agents` mapping and add its node and edges below.
"""

import asyncio
import logging
import time
from collections.abc import Callable, Mapping
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import interrupt

from aegisops.agents.base import Agent, AgentContext, AgentResult
from aegisops.domain.enums import ApprovalStatus, IncidentStatus, StatementKind
from aegisops.observability import agent_trace, metrics
from aegisops.orchestration import routing
from aegisops.orchestration.guardrails import Limits
from aegisops.orchestration.state import AuditItem, Finding, IncidentState

log = logging.getLogger("aegisops.graph")
NodeFn = Callable[[IncidentState, RunnableConfig], Any]


def _ctx(config: RunnableConfig) -> AgentContext:
    ctx = (config.get("configurable") or {}).get("ctx")
    if not isinstance(ctx, AgentContext):
        raise RuntimeError("Graph invoked without an AgentContext in config['configurable']['ctx']")
    return ctx


def _apply(name: str, result: AgentResult) -> dict[str, Any]:
    update: dict[str, Any] = {
        "evidence": result.evidence,
        "agent_findings": result.findings,
        "messages": [m.model_dump(mode="json") for m in result.messages],
        "tool_calls": result.tool_calls,
        "audit_trail": [AuditItem(actor=name, action="agent.run", detail=f"{len(result.evidence)} evidence, "
                                  f"{len(result.findings)} findings, {result.tool_calls} tool calls")],
    }  # fmt: skip
    update.update(result.updates)
    return update


def agent_node(agent: Agent, limits: Limits) -> NodeFn:
    async def node(state: IncidentState, config: RunnableConfig) -> dict[str, Any]:
        ctx = _ctx(config)
        start = time.perf_counter()
        try:
            with agent_trace.observe(agent.name, as_type="agent", input={"incident": state.incident_id}) as obs:
                result = await asyncio.wait_for(agent.run(state, ctx), timeout=limits.agent_timeout_s)
                obs.update(output={"evidence": len(result.evidence), "findings": len(result.findings)})
        except TimeoutError:
            reason = f"{agent.name} did not finish within {limits.agent_timeout_s:.0f}s"
        except Exception as exc:  # a failed agent must not stop the investigation
            log.exception("agent failed", extra={"agent": agent.name})
            reason = f"{agent.name} failed: {type(exc).__name__}: {exc}"
        else:
            metrics.AGENT.labels(agent.name, "ok").observe(time.perf_counter() - start)
            return _apply(agent.name, result)
        metrics.AGENT.labels(agent.name, "error").observe(time.perf_counter() - start)
        return {
            "agent_findings": [
                Finding(agent=agent.name, kind=StatementKind.OBSERVATION, statement=reason, confidence=1.0)
            ],
            "audit_trail": [AuditItem(actor=agent.name, action="agent.error", detail=reason)],
        }

    node.__name__ = agent.name
    return node


def approval_node(state: IncidentState) -> dict[str, Any]:
    """Pauses the graph until a person decides. Resumed with {"approved": bool, "by": str, "note": str}."""
    plan = state.remediation_plan
    decision = interrupt(
        {
            "incident_id": state.incident_id,
            "approval_id": state.approval_id,
            "steps": [s.model_dump(mode="json") for s in (plan.steps if plan else [])],
            "risk": plan.risk if plan else None,
        }
    )
    approved = bool(decision.get("approved"))
    return {
        "approval_status": ApprovalStatus.APPROVED if approved else ApprovalStatus.REJECTED,
        "status": IncidentStatus.EXECUTING if approved else IncidentStatus.INVESTIGATING,
        "audit_trail": [AuditItem(actor=str(decision.get("by", "unknown")), action="approval.decision",
                                  detail=("approved" if approved else "rejected") + f": {decision.get('note') or ''}")],
    }  # fmt: skip


def build_graph(
    agents: Mapping[str, Agent], limits: Limits, checkpointer: BaseCheckpointSaver[str] | None = None
) -> CompiledStateGraph[IncidentState, None, IncidentState, IncidentState]:
    g: StateGraph[IncidentState, None, IncidentState, IncidentState] = StateGraph(IncidentState)
    for name in ("supervisor", *routing.SPECIALISTS, "rca", "remediation", "execute", "validate", "report"):
        g.add_node(name, agent_node(agents[name], limits))  # type: ignore[call-overload]
    g.add_node("approval", approval_node)

    g.add_edge(START, "supervisor")
    g.add_conditional_edges(
        "supervisor", lambda s: routing.after_supervisor(s, limits), [*routing.SPECIALISTS, "report"]
    )
    for name in routing.SPECIALISTS:
        g.add_edge(name, "rca")
    g.add_edge("rca", "remediation")
    g.add_conditional_edges(
        "remediation", lambda s: routing.after_remediation(s, limits), ["approval", "execute", "report"]
    )
    g.add_conditional_edges("approval", routing.after_approval, ["execute", "report"])
    g.add_edge("execute", "validate")
    g.add_conditional_edges("validate", lambda s: routing.after_validation(s, limits), ["report", "supervisor"])
    g.add_edge("report", END)
    return g.compile(checkpointer=checkpointer)
