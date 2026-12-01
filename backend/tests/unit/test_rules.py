import pytest

from aegisops.domain.enums import IncidentStatus as S
from aegisops.domain.enums import RiskLevel, Severity, ToolPermission
from aegisops.domain.rules import action_risk, can_transition, classify_severity, needs_approval


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Payment API is down for all users", Severity.CRITICAL),
        ("payment API returning HTTP 500 errors", Severity.HIGH),
        ("checkout is slow, p95 latency doubled", Severity.MEDIUM),
        ("update the runbook wording", Severity.LOW),
        ("Unauthorized logins on admin panel", Severity.HIGH),
    ],
)
def test_severity_is_classified_from_words(text, expected):
    assert classify_severity(text) is expected


def test_resolved_and_cancelled_are_final():
    assert not can_transition(S.RESOLVED, S.INVESTIGATING)
    assert not can_transition(S.CANCELLED, S.OPEN)


def test_resolution_only_through_validation():
    assert can_transition(S.VALIDATING, S.RESOLVED)
    assert not any(can_transition(s, S.RESOLVED) for s in S if s is not S.VALIDATING)


def test_execution_never_skips_validation():
    assert can_transition(S.EXECUTING, S.VALIDATING)
    assert not can_transition(S.EXECUTING, S.RESOLVED)


def test_risk_and_approval_by_permission():
    assert action_risk(ToolPermission.DESTRUCTIVE, Severity.LOW) is RiskLevel.CRITICAL
    assert action_risk(ToolPermission.MODIFICATION, Severity.HIGH) is RiskLevel.HIGH
    assert action_risk(ToolPermission.MODIFICATION, Severity.LOW) is RiskLevel.MEDIUM
    assert action_risk(ToolPermission.READ_ONLY, Severity.CRITICAL) is RiskLevel.LOW
    assert needs_approval(ToolPermission.MODIFICATION)
    assert needs_approval(ToolPermission.DESTRUCTIVE)
    assert not needs_approval(ToolPermission.ANALYSIS)
