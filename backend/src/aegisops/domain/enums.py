"""Enumerations shared by every layer."""

from enum import StrEnum


class Severity(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class IncidentStatus(StrEnum):
    OPEN = "open"
    INVESTIGATING = "investigating"
    AWAITING_APPROVAL = "awaiting_approval"
    EXECUTING = "executing"
    VALIDATING = "validating"
    RESOLVED = "resolved"
    FAILED = "failed"
    CANCELLED = "cancelled"


class StatementKind(StrEnum):
    """How sure a statement is. Agents must label every statement; an inference is never shown as a fact."""

    FACT = "fact"  # directly measured or read from a system of record
    OBSERVATION = "observation"  # seen in logs, metrics or traces, not yet explained
    INFERENCE = "inference"  # concluded from several observations
    HYPOTHESIS = "hypothesis"  # possible explanation still to be tested
    RECOMMENDATION = "recommendation"  # proposed action


class ToolPermission(StrEnum):
    READ_ONLY = "read_only"
    ANALYSIS = "analysis"
    MODIFICATION = "modification"
    DESTRUCTIVE = "destructive"


class ApprovalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"


class RiskLevel(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class Role(StrEnum):
    VIEWER = "viewer"  # read everything
    OPERATOR = "operator"  # create and investigate incidents
    APPROVER = "approver"  # approve or reject risky actions
    ADMIN = "admin"  # everything, including configuration
