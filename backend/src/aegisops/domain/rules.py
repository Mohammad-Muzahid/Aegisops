"""Deterministic rules: severity from text, allowed status changes, risk of an action.

Plain code on purpose: these decisions must be predictable, testable and free. No LLM here.
"""

import re

from aegisops.domain.enums import IncidentStatus, RiskLevel, Severity, ToolPermission

_SEVERITY_WORDS: list[tuple[Severity, re.Pattern[str]]] = [
    (
        Severity.CRITICAL,
        re.compile(r"\b(outage|down|unavailable|data loss|breach|ransomware|all users)\b", re.I),
    ),
    (
        Severity.HIGH,
        re.compile(r"\b(5\d\d|failing|failure|errors?|crash\w*|security|unauthori[sz]ed|leak)\b", re.I),
    ),
    (Severity.MEDIUM, re.compile(r"\b(slow|latency|timeouts?|degraded|warning|memory|disk)\b", re.I)),
]


def classify_severity(text: str) -> Severity:
    """Highest severity whose words appear in the text; LOW when none do."""
    for severity, pattern in _SEVERITY_WORDS:
        if pattern.search(text):
            return severity
    return Severity.LOW


_S = IncidentStatus
TRANSITIONS: dict[IncidentStatus, set[IncidentStatus]] = {
    _S.OPEN: {_S.INVESTIGATING, _S.CANCELLED},
    _S.INVESTIGATING: {_S.AWAITING_APPROVAL, _S.EXECUTING, _S.VALIDATING, _S.FAILED, _S.CANCELLED},
    _S.AWAITING_APPROVAL: {_S.EXECUTING, _S.INVESTIGATING, _S.CANCELLED},
    _S.EXECUTING: {_S.VALIDATING, _S.FAILED},
    _S.VALIDATING: {_S.RESOLVED, _S.INVESTIGATING, _S.FAILED},
    _S.RESOLVED: set(),
    _S.FAILED: {_S.INVESTIGATING},
    _S.CANCELLED: set(),
}
TERMINAL = {_S.RESOLVED, _S.CANCELLED}


def can_transition(current: IncidentStatus, new: IncidentStatus) -> bool:
    return new in TRANSITIONS[current]


def action_risk(permission: ToolPermission, severity: Severity) -> RiskLevel:
    """Risk of running an action of this permission class during an incident of this severity."""
    if permission is ToolPermission.DESTRUCTIVE:
        return RiskLevel.CRITICAL
    if permission is ToolPermission.MODIFICATION:
        return RiskLevel.HIGH if severity in (Severity.HIGH, Severity.CRITICAL) else RiskLevel.MEDIUM
    return RiskLevel.LOW


def needs_approval(permission: ToolPermission) -> bool:
    """Anything that changes a system needs a person's approval; reading and analysis do not."""
    return permission in (ToolPermission.MODIFICATION, ToolPermission.DESTRUCTIVE)
