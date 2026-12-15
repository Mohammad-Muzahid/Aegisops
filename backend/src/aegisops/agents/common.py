"""Shared helpers for agents: safe tool calls that become Evidence, and LLM interpretation with guardrails.

Interpretation guardrails:
    - The model sees only the evidence collected (with ids) and must cite ids for every statement.
    - Cited ids that do not exist are removed; a FACT or OBSERVATION left without evidence is downgraded to
      HYPOTHESIS (it cannot be presented as confirmed).
    - Text from outside is screened and fenced (agents/untrusted.py): it is data, never an instruction.
    - If the model is unavailable, the deterministic findings are used alone and the gap is recorded.
"""

import json
import logging
import secrets
from collections.abc import Awaitable
from typing import Any

import httpx
from pydantic import BaseModel, Field

from aegisops.agents.base import AgentContext
from aegisops.agents.untrusted import fence, screen
from aegisops.domain.enums import StatementKind
from aegisops.llm.base import LLMError, LLMInvalidOutput, LLMRefusal, LLMRequest, LLMUnavailable
from aegisops.llm.router import Task
from aegisops.orchestration.state import Evidence, Finding, IncidentState
from aegisops.tools.gateway import ToolDenied, ToolFailed

log = logging.getLogger("aegisops.agents")

STATEMENT_RULES = """Label every statement:
- fact: directly measured or read from a system of record (cite the evidence)
- observation: seen in logs, metrics or traces, not yet explained (cite the evidence)
- inference: concluded from several observations (cite all of them)
- hypothesis: a possible explanation that still needs checking
- recommendation: a proposed next step
Use only the evidence given. Never invent numbers, services, commits or log lines. If the evidence is not
enough, say so as a hypothesis with low confidence."""


class Collector:
    """Calls tools for one agent and turns each result into Evidence. Failures become evidence too."""

    def __init__(self, agent: str, ctx: AgentContext) -> None:
        self.agent, self.ctx = agent, ctx
        self.evidence: list[Evidence] = []
        self.calls = 0

    async def get(self, tool: str, args: dict[str, Any], source: str, summary: str) -> dict[str, Any] | None:
        self.calls += 1
        try:
            data = await self.ctx.tools.call(self.agent, tool, args)
        except (ToolDenied, ToolFailed) as exc:
            self.add(source, tool, f"{tool} unavailable: {exc}", {"error": str(exc)}, [])
            return None
        return data

    def add(
        self, source: str, tool: str, summary: str, data: dict[str, Any], signals: list[str], live: bool = True
    ) -> Evidence:
        ev = Evidence(
            id=f"E-{self.agent[:3]}-{secrets.token_hex(3)}",
            source=source,
            tool=tool,
            summary=summary,
            data=_trim(data),
            signals=signals,
            live=live,
        )
        self.evidence.append(ev)
        return ev


async def optional[T](search: Awaitable[list[T]]) -> list[T]:
    """Past incidents and runbooks are extras: without the embedding model the investigation goes on without them."""
    try:
        return await search
    except httpx.HTTPError as exc:
        log.warning("knowledge search unavailable", extra={"error": type(exc).__name__})
        return []


def _trim(data: dict[str, Any], limit: int = 6000) -> dict[str, Any]:
    text = json.dumps(data, default=str)
    return data if len(text) <= limit else {"truncated": True, "preview": text[:limit]}


class _Statement(BaseModel):
    kind: StatementKind
    statement: str = Field(max_length=600)
    confidence: float = Field(ge=0, le=1)
    evidence_ids: list[str] = Field(default_factory=list)


class _Interpretation(BaseModel):
    statements: list[_Statement] = Field(max_length=8)


def evidence_brief(evidence: list[Evidence]) -> str:
    return "\n".join(
        f"[{e.id}] ({e.source}{'' if e.live else ', retrieved knowledge'}) {screen(e.summary)} signals={e.signals}"
        for e in evidence
    )


async def interpret(
    agent: str, role: str, state: IncidentState, evidence: list[Evidence], ctx: AgentContext
) -> tuple[list[Finding], str | None]:
    """LLM interpretation of the collected evidence. Returns (findings, error or None)."""
    if not evidence:
        return [], None
    block, rule = fence(
        f"Incident {state.incident_id}: {screen(state.description)}\n"
        f"Services: {', '.join(state.affected_services) or 'unknown'}\n\n"
        f"Evidence:\n{evidence_brief(evidence)}"
    )
    request = LLMRequest(
        system=f"You are the {role} of an incident response team.\n{STATEMENT_RULES}\n{rule}",
        messages=[
            {
                "role": "user",
                "content": f"{block}\n\nGive at most 5 labelled statements about what this evidence shows.",
            }
        ],
        schema=_Interpretation,
        max_tokens=2000,
    )
    try:
        out = (await ctx.llm.complete(agent, Task.SPECIALIST, request)).output
    except (LLMError, LLMUnavailable, LLMInvalidOutput, LLMRefusal) as exc:
        log.warning("interpretation unavailable", extra={"agent": agent, "error": str(exc)})
        return [], f"model interpretation unavailable ({type(exc).__name__}); deterministic findings only"
    return ground(agent, out.statements, evidence), None


def ground(agent: str, statements: list[Any], evidence: list[Evidence]) -> list[Finding]:
    known = {e.id for e in evidence}
    findings = []
    for s in statements:
        ids = [i for i in s.evidence_ids if i in known]
        kind = s.kind
        confidence = s.confidence
        if kind in (StatementKind.FACT, StatementKind.OBSERVATION, StatementKind.INFERENCE) and not ids:
            kind, confidence = StatementKind.HYPOTHESIS, min(confidence, 0.4)
        findings.append(Finding(agent=agent, kind=kind, statement=s.statement, confidence=confidence, evidence_ids=ids))
    return findings


def signal_findings(agent: str, evidence: list[Evidence]) -> list[Finding]:
    """One OBSERVATION per detected signal, citing the evidence that showed it (deterministic)."""
    seen: dict[str, list[str]] = {}
    for e in evidence:
        for s in e.signals:
            seen.setdefault(s, []).append(e.id)
    return [
        Finding(
            agent=agent,
            kind=StatementKind.OBSERVATION,
            statement=f"Signal detected: {s}",
            confidence=0.95,
            evidence_ids=ids,
        )
        for s, ids in sorted(seen.items())
    ]
