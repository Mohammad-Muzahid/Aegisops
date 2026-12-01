"""Routing decisions between graph steps. Plain functions of the state: deterministic and unit-tested."""

from aegisops.domain.enums import ToolPermission
from aegisops.domain.rules import needs_approval
from aegisops.orchestration.guardrails import Limits, breach
from aegisops.orchestration.state import IncidentState

SPECIALISTS = ("it_ops", "software_engineering", "security", "database")


def after_supervisor(state: IncidentState, limits: Limits) -> list[str]:
    """The specialists to run in parallel, or the report when a limit is reached."""
    if breach(state, limits) and state.iterations > 1:
        return ["report"]
    chosen = [a for a in state.plan if a in SPECIALISTS]
    return chosen or list(SPECIALISTS)


def after_remediation(state: IncidentState, limits: Limits) -> str:
    plan = state.remediation_plan
    if plan is None or not plan.steps:
        return "report"  # nothing safe to do automatically: hand over with the analysis
    if state.confidence < limits.confidence_threshold:
        return "report"  # not sure enough to act: stop and say so
    if any(needs_approval(s.permission) for s in plan.steps):
        return "approval"
    return "execute"


def after_approval(state: IncidentState) -> str:
    return "execute" if state.approval_status == "approved" else "report"


def after_validation(state: IncidentState, limits: Limits) -> str:
    result = state.validation_result or {}
    if result.get("passed"):
        return "report"
    return "report" if breach(state, limits) else "supervisor"


def only_read(permission: ToolPermission) -> bool:
    return permission in (ToolPermission.READ_ONLY, ToolPermission.ANALYSIS)
