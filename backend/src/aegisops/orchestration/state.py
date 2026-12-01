"""Typed state of one investigation (short-term memory), passed through the LangGraph graph.

Lists that several agents append to in parallel use `operator.add` as their reducer, so parallel branches
merge instead of overwriting each other. Nothing here is free text that another agent has to re-parse:
evidence, findings and candidates are structured.
"""

import operator
from datetime import UTC, datetime
from typing import Annotated, Any

from pydantic import BaseModel, Field

from aegisops.domain.enums import ApprovalStatus, IncidentStatus, RiskLevel, Severity, StatementKind, ToolPermission


def _now() -> datetime:
    return datetime.now(UTC)


class Evidence(BaseModel):
    """Something a tool returned. `source` is where it came from; `live` separates system evidence from
    retrieved knowledge (runbooks, past incidents) so the RCA can tell them apart."""

    id: str
    source: str  # metrics, logs, traces, code, git, deployment, security, database, runbook, history
    tool: str
    summary: str
    data: dict[str, Any] = Field(default_factory=dict)
    live: bool = True
    signals: list[str] = Field(default_factory=list)  # normalised markers, e.g. "db_pool_exhausted"
    at: datetime = Field(default_factory=_now)


class Finding(BaseModel):
    agent: str
    kind: StatementKind
    statement: str
    confidence: float = Field(ge=0, le=1)
    evidence_ids: list[str] = Field(default_factory=list)


class RootCauseCandidate(BaseModel):
    cause: str  # short machine label, e.g. "database_connection_exhaustion"
    explanation: str
    confidence: float = Field(ge=0, le=1)
    supporting_evidence: list[str] = Field(default_factory=list)
    contradicting_evidence: list[str] = Field(default_factory=list)
    kind: StatementKind = StatementKind.HYPOTHESIS


class RemediationStep(BaseModel):
    action: str  # machine action name, e.g. "restart_service"
    target: str
    description: str
    permission: ToolPermission
    params: dict[str, Any] = Field(default_factory=dict)


class RemediationPlan(BaseModel):
    steps: list[RemediationStep]
    rollback: str
    validation: list[str]
    risk: RiskLevel = RiskLevel.LOW
    rationale: str = ""


class AuditItem(BaseModel):
    actor: str
    action: str
    detail: str
    at: datetime = Field(default_factory=_now)


class IncidentState(BaseModel):
    incident_id: str
    description: str
    severity: Severity = Severity.MEDIUM
    status: IncidentStatus = IncidentStatus.INVESTIGATING
    classification: str | None = None
    affected_services: list[str] = Field(default_factory=list)
    plan: list[str] = Field(default_factory=list)  # specialist agents the supervisor assigned
    evidence: Annotated[list[Evidence], operator.add] = Field(default_factory=list)
    agent_findings: Annotated[list[Finding], operator.add] = Field(default_factory=list)
    messages: Annotated[list[dict[str, Any]], operator.add] = Field(default_factory=list)
    root_cause_candidates: list[RootCauseCandidate] = Field(default_factory=list)
    confidence: float = 0.0
    remediation_plan: RemediationPlan | None = None
    approval_status: ApprovalStatus | None = None
    approval_id: str | None = None
    execution_result: dict[str, Any] | None = None
    validation_result: dict[str, Any] | None = None
    report: dict[str, Any] | None = None
    audit_trail: Annotated[list[AuditItem], operator.add] = Field(default_factory=list)
    iterations: int = 0
    tool_calls: Annotated[int, operator.add] = 0
    started_at: datetime = Field(default_factory=_now)
    stop_reason: str | None = None
