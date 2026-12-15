"""Reporting Agent: the incident report — summary, root cause with confidence, evidence, timeline, actions,
validation, recommendations, and the model cost of the investigation.

The structure is assembled deterministically from the state; the model writes only the plain-language
summary (with a template fallback). Every claim in the report keeps its statement kind.
"""

from pydantic import BaseModel, Field

from aegisops.agents.base import AgentContext, AgentResult
from aegisops.agents.untrusted import fence, screen
from aegisops.domain.enums import IncidentStatus, StatementKind
from aegisops.llm.base import LLMError, LLMInvalidOutput, LLMRefusal, LLMRequest, LLMUnavailable
from aegisops.llm.router import Task
from aegisops.orchestration.state import IncidentState


class _Summary(BaseModel):
    summary: str = Field(max_length=1500)
    recommendations: list[str] = Field(default_factory=list, max_length=6)


class ReportingAgent:
    name = "report"

    async def run(self, state: IncidentState, ctx: AgentContext) -> AgentResult:
        top = state.root_cause_candidates[0] if state.root_cause_candidates else None
        passed = bool((state.validation_result or {}).get("passed"))
        executed = bool((state.execution_result or {}).get("ok"))
        if passed:
            status, outcome = IncidentStatus.RESOLVED, "resolved: remediation executed and validation passed"
        elif state.remediation_plan and not executed and state.approval_status in (None, "pending"):
            status, outcome = (
                IncidentStatus.AWAITING_APPROVAL if state.approval_id else IncidentStatus.INVESTIGATING,
                "awaiting a decision"
                if state.approval_id
                else "not certain enough to ask for a fix; handed over with the analysis"
                if state.remediation_plan.steps
                else "no automatic fix for this cause; handed over with the analysis",
            )
        elif state.approval_status == "rejected":
            status, outcome = IncidentStatus.INVESTIGATING, "remediation rejected by a person; handed over"
        else:
            status, outcome = (
                IncidentStatus.FAILED if executed else IncidentStatus.INVESTIGATING,
                (
                    "remediation did not restore service"
                    if executed
                    else "no automatic remediation; handed over with the analysis"
                ),
            )
        root = (
            {
                "cause": top.cause,
                "confidence": top.confidence,
                "kind": top.kind,
                "explanation": top.explanation,
                "supporting_evidence": top.supporting_evidence,
                "contradicting_evidence": top.contradicting_evidence,
            }
            if top
            else None
        )
        summary, recs, note = await self._summary(state, ctx, outcome)
        report = {
            "incident_id": state.incident_id,
            "outcome": outcome,
            "status": status,
            "summary": summary,
            "root_cause": root,
            "alternatives": [{"cause": c.cause, "confidence": c.confidence} for c in state.root_cause_candidates[1:4]],
            "evidence": [
                {"id": e.id, "source": e.source, "summary": e.summary, "live": e.live, "signals": e.signals}
                for e in state.evidence
            ],
            "findings": [
                {
                    "agent": f.agent,
                    "kind": f.kind,
                    "statement": f.statement,
                    "confidence": f.confidence,
                    "evidence": f.evidence_ids,
                }
                for f in state.agent_findings
            ],
            "plan": state.remediation_plan.model_dump(mode="json") if state.remediation_plan else None,
            "approval": state.approval_status,
            "execution": state.execution_result,
            "validation": state.validation_result,
            "timeline": [
                {"at": a.at.isoformat(), "actor": a.actor, "action": a.action, "detail": a.detail}
                for a in state.audit_trail
            ],
            "recommendations": recs,
            "llm": ctx.llm.totals(),
            "rounds": state.iterations,
            "tool_calls": state.tool_calls,
            "note": note,
        }
        return AgentResult(updates={"report": report, "status": status, "stop_reason": outcome})

    async def _summary(
        self, state: IncidentState, ctx: AgentContext, outcome: str
    ) -> tuple[str, list[str], str | None]:
        top = state.root_cause_candidates[0] if state.root_cause_candidates else None
        fallback = (
            (
                f"{state.description}. Most likely root cause: {top.cause} (confidence {top.confidence:.2f}, {top.kind}). "
                f"Outcome: {outcome}."
            )
            if top
            else f"{state.description}. Root cause not determined. Outcome: {outcome}."
        )
        facts = "\n".join(
            f"- [{f.kind}] {screen(f.statement)}"
            for f in state.agent_findings
            if f.kind in (StatementKind.FACT, StatementKind.INFERENCE, StatementKind.RECOMMENDATION)
        )[:6000]
        block, rule = fence(f"Incident: {screen(state.description)}\nStatements:\n{facts}")
        request = LLMRequest(
            system="Write a short incident summary for engineers and managers. Use only the statements given; keep their certainty "
            "(do not turn an inference into a fact). Plain language, no jargon without explanation.\n"
            f"{rule}",
            messages=[
                {
                    "role": "user",
                    "content": (
                        f"Outcome: {outcome}\n"
                        f"Conclusion of the root-cause analysis: {top.cause if top else 'not determined'} "
                        f"(confidence {top.confidence if top else 0:.2f}, {top.kind if top else 'hypothesis'}): "
                        f"{screen(top.explanation) if top else ''}\n"
                        "Lead with this conclusion. Specialist statements the analysis did not support are context only.\n"
                        f"{block}"
                    ),
                }
            ],
            schema=_Summary,
            max_tokens=1500,
        )
        try:
            out = (await ctx.llm.complete(self.name, Task.REPORT, request)).output
            return out.summary, out.recommendations, None
        except (LLMError, LLMUnavailable, LLMInvalidOutput, LLMRefusal) as exc:
            return fallback, [], f"summary written from template ({type(exc).__name__})"
