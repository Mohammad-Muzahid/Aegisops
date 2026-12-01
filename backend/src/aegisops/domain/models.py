"""Domain models: incidents, timeline events, approvals, audit entries and the acting user or agent."""

from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field

from aegisops.domain.enums import ApprovalStatus, IncidentStatus, RiskLevel, Role, Severity, ToolPermission


def utcnow() -> datetime:
    return datetime.now(UTC)


class Actor(BaseModel):
    """Who did something: a person (kind=user) or an agent (kind=agent)."""

    id: str
    kind: str = Field(default="user", pattern="^(user|agent|system)$")
    roles: list[Role] = Field(default_factory=lambda: [Role.VIEWER])

    def has(self, role: Role) -> bool:
        """Admins hold every role; every role includes read access (viewer). Operator and approver stay
        separate: operating does not grant approving, and approving does not grant operating."""
        if Role.ADMIN in self.roles or role in self.roles:
            return True
        return role is Role.VIEWER and bool(self.roles)


class Incident(BaseModel):
    id: str
    title: str
    description: str
    severity: Severity
    status: IncidentStatus = IncidentStatus.OPEN
    affected_services: list[str] = Field(default_factory=list)
    created_by: str
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)
    resolved_at: datetime | None = None
    root_cause: str | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)


class IncidentEvent(BaseModel):
    """One line of an incident timeline."""

    id: int
    incident_id: str
    type: str  # created, status_changed, finding, approval_requested, approval_decided, note…
    message: str
    actor: str
    data: dict[str, Any] = Field(default_factory=dict)
    at: datetime = Field(default_factory=utcnow)


class Approval(BaseModel):
    """A risky action waiting for (or decided by) a person."""

    id: str
    incident_id: str
    action: str  # e.g. "restart payment-service"
    permission: ToolPermission
    risk: RiskLevel
    reason: str  # why the agent proposes it
    rollback: str | None = None
    status: ApprovalStatus = ApprovalStatus.PENDING
    requested_by: str
    requested_at: datetime = Field(default_factory=utcnow)
    decided_by: str | None = None
    decided_at: datetime | None = None
    decision_note: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)  # what the execution step will run once approved


class AuditEntry(BaseModel):
    """Append-only record of an important action."""

    id: int
    actor: str
    actor_kind: str
    action: str  # incident.create, approval.approve, tool.call…
    target: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)
    at: datetime = Field(default_factory=utcnow)
