"""RCA Agent: correlates the specialists' evidence into ranked root-cause candidates with confidence.

Method:
    1. Deterministic scoring: every cause in agents/catalog.py is scored by the signals found (live evidence
       only; history and runbooks never count as proof).
    2. Retrieval: runbook sections for the top candidates are attached as cited, non-live knowledge.
    3. Model review (reasoning model): the model sees the candidates, the evidence and the runbook excerpts,
       and must pick from the catalogue (or "unknown"), cite evidence ids, and list contradicting evidence.
    4. Confidence = 0.6 x deterministic support + 0.4 x model confidence when the model agrees with a
       supported cause; a cause the signals do not support is capped at 0.4 and labelled a hypothesis.
Does not: execute changes or query systems directly.
"""

from pydantic import BaseModel, Field

from aegisops.a2a.messages import AgentMessage, MessageType
from aegisops.agents import catalog
from aegisops.agents.base import AgentContext, AgentResult
from aegisops.agents.common import STATEMENT_RULES, Collector, evidence_brief
from aegisops.domain.enums import StatementKind
from aegisops.llm.base import LLMError, LLMInvalidOutput, LLMRefusal, LLMRequest, LLMUnavailable
from aegisops.llm.router import Task
from aegisops.orchestration.state import Evidence, Finding, IncidentState, RootCauseCandidate


class _Review(BaseModel):
    cause: str = Field(description="One of the catalogue names, or 'unknown'")
    confidence: float = Field(ge=0, le=1)
    explanation: str = Field(max_length=1200)
    supporting_evidence: list[str] = Field(default_factory=list)
    contradicting_evidence: list[str] = Field(default_factory=list)
    alternative: str | None = None


class RcaAgent:
    name = "rca"

    async def run(self, state: IncidentState, ctx: AgentContext) -> AgentResult:
        live = [e for e in state.evidence if e.live]
        signals = {s for e in live for s in e.signals}
        scored = catalog.score(signals)
        col = Collector(self.name, ctx)
        if ctx.knowledge is not None and scored:
            query = " ".join(c.title for c, _, _ in scored[:2]) + " " + state.description
            for chunk in await ctx.knowledge.search(query, k=3):
                col.add(
                    "runbook",
                    "knowledge_search",
                    f"{chunk.citation}: {chunk.text[:400]}",
                    {"citation": chunk.citation, "score": chunk.score},
                    [],
                    live=False,
                )
        evidence = state.evidence + col.evidence

        candidates: list[RootCauseCandidate] = []
        for cause, support, hits in scored[:3]:
            ids = [e.id for e in live if set(e.signals) & set(hits)]
            candidates.append(
                RootCauseCandidate(
                    cause=cause.name,
                    explanation=f"{cause.title}: signals {', '.join(hits)}",
                    confidence=support,
                    supporting_evidence=ids,
                    kind=StatementKind.INFERENCE if support >= 0.5 else StatementKind.HYPOTHESIS,
                )
            )

        review, gap = await self._review(state, ctx, candidates, evidence)
        if review is not None:
            candidates = self._merge(candidates, review, {e.id for e in evidence})
        candidates.sort(key=lambda c: -c.confidence)
        top = candidates[0] if candidates else None
        findings = []
        if top:
            findings.append(
                Finding(
                    agent=self.name,
                    kind=top.kind,
                    statement=f"Most likely root cause: {top.cause} — {top.explanation}",
                    confidence=top.confidence,
                    evidence_ids=top.supporting_evidence,
                )
            )
        else:
            findings.append(
                Finding(
                    agent=self.name,
                    kind=StatementKind.HYPOTHESIS,
                    statement="Evidence is not sufficient to name a root cause",
                    confidence=0.0,
                )
            )
        if gap:
            findings.append(Finding(agent=self.name, kind=StatementKind.OBSERVATION, statement=gap, confidence=1.0))
        msg = ctx.bus.send(
            AgentMessage(
                sender=self.name,
                recipient="supervisor",
                message_type=MessageType.RESULT,
                payload={"top": top.cause if top else None},
                confidence=top.confidence if top else 0,
                evidence=top.supporting_evidence if top else [],
            )
        )
        return AgentResult(
            evidence=col.evidence,
            findings=findings,
            messages=[msg],
            tool_calls=col.calls,
            updates={"root_cause_candidates": candidates, "confidence": top.confidence if top else 0.0},
        )

    async def _review(
        self, state: IncidentState, ctx: AgentContext, candidates: list[RootCauseCandidate], evidence: list[Evidence]
    ) -> tuple[_Review | None, str | None]:
        if not evidence:
            return None, None
        names = ", ".join(c.name for c in catalog.CAUSES)
        request = LLMRequest(
            system=(
                "You are the root-cause analyst of an incident response team. Decide the most likely root cause.\n"
                f"{STATEMENT_RULES}\nChoose `cause` from: {names}, or 'unknown' if the evidence does not support any. "
                "Live evidence proves; retrieved knowledge (runbooks, past incidents) only suggests where to look. "
                "Cite evidence ids that exist. List evidence that contradicts your choice."
            ),
            messages=[
                {
                    "role": "user",
                    "content": (
                        f"Incident {state.incident_id}: {state.description}\n\nCandidates from signal scoring:\n"
                        + "\n".join(f"- {c.cause}: support {c.confidence} ({c.explanation})" for c in candidates)
                        + f"\n\nEvidence:\n{evidence_brief(evidence)}\n\nSpecialist findings:\n"
                        + "\n".join(f"- [{f.kind}] {f.agent}: {f.statement}" for f in state.agent_findings[:30])
                    ),
                }
            ],
            schema=_Review,
            max_tokens=4000,
        )
        try:
            return (await ctx.llm.complete(self.name, Task.RCA, request)).output, None
        except (LLMError, LLMUnavailable, LLMInvalidOutput, LLMRefusal) as exc:
            return None, f"model review unavailable ({type(exc).__name__}); ranking by signals only"

    @staticmethod
    def _merge(candidates: list[RootCauseCandidate], review: _Review, known: set[str]) -> list[RootCauseCandidate]:
        support = {c.cause: c for c in candidates}
        cited = [i for i in review.supporting_evidence if i in known]
        against = [i for i in review.contradicting_evidence if i in known]
        if review.cause in support:
            c = support[review.cause]
            c.confidence = (
                round(0.6 * c.confidence + 0.4 * review.confidence, 3) if not against else round(0.6 * c.confidence, 3)
            )
            c.explanation = review.explanation
            c.supporting_evidence = sorted(set(c.supporting_evidence) | set(cited))
            c.contradicting_evidence = against
            c.kind = (
                StatementKind.INFERENCE if c.confidence >= 0.5 and c.supporting_evidence else StatementKind.HYPOTHESIS
            )
        elif (
            review.cause in catalog.BY_NAME
        ):  # the model's choice has no signal support: keep it, but as a weak hypothesis
            candidates.append(
                RootCauseCandidate(
                    cause=review.cause,
                    explanation=review.explanation,
                    confidence=min(review.confidence, 0.4),
                    supporting_evidence=cited,
                    contradicting_evidence=against,
                    kind=StatementKind.HYPOTHESIS,
                )
            )
        return candidates
