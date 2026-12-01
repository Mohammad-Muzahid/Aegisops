"""Remediation Agent: turns the top root cause into a plan (steps, rollback, validation) and a risk level.

Deterministic: steps come from the cause catalogue; the target service is the one whose evidence showed the
signals. Risk is computed by domain/rules.action_risk (the highest step risk). No step runs here: execution
happens only after approval. Does not: execute anything.
"""

from aegisops.agents import catalog
from aegisops.agents.base import AgentContext, AgentResult
from aegisops.domain.enums import RiskLevel, StatementKind
from aegisops.domain.rules import action_risk
from aegisops.orchestration.state import Finding, IncidentState, RemediationPlan, RemediationStep

_ORDER = [RiskLevel.LOW, RiskLevel.MEDIUM, RiskLevel.HIGH, RiskLevel.CRITICAL]


def _service_for(state: IncidentState, cause: catalog.Cause, default: str) -> str:
    """The service whose live evidence shows the cause's defining signal (then any of its signals)."""
    for wanted in (set(cause.required) or set(cause.signals), set(cause.signals)):
        for e in state.evidence:
            if e.live and set(e.signals) & wanted and e.data.get("service"):
                return str(e.data["service"])
    return default


class RemediationAgent:
    name = "remediation"

    async def run(self, state: IncidentState, ctx: AgentContext) -> AgentResult:
        top = state.root_cause_candidates[0] if state.root_cause_candidates else None
        cause = catalog.BY_NAME.get(top.cause) if top else None
        if cause is None:
            return AgentResult(
                findings=[
                    Finding(
                        agent=self.name,
                        kind=StatementKind.RECOMMENDATION,
                        confidence=1.0,
                        statement="No automatic remediation: root cause unknown; hand over to an engineer with the evidence",
                    )
                ],
                updates={"remediation_plan": None},
            )
        steps = []
        for s in cause.remediation:
            target = _service_for(state, cause, s.target) if s.action != "clear_fault" else s.target
            params = {"fault": s.fault} if s.action == "clear_fault" else {"service": target}
            steps.append(
                RemediationStep(
                    action=s.action, target=target, description=s.description, permission=s.permission, params=params
                )
            )
        risk = max((action_risk(s.permission, state.severity) for s in steps), key=_ORDER.index, default=RiskLevel.LOW)
        plan = RemediationPlan(
            steps=steps,
            rollback=cause.rollback,
            validation=list(cause.validation),
            risk=risk,
            rationale=f"Remediation for {cause.title} (confidence {state.confidence:.2f})",
        )
        statement = (
            "; ".join(f"{s.action} {s.target}" for s in steps) or "no automatic step: needs a code change"
        ) + f" (risk {risk})"
        return AgentResult(
            findings=[
                Finding(
                    agent=self.name, kind=StatementKind.RECOMMENDATION, statement=statement, confidence=state.confidence
                )
            ],
            updates={"remediation_plan": plan},
        )
