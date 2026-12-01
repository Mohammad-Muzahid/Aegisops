"""Request and response bodies of API v1. Domain models are returned as they are; inputs are validated."""

from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from aegisops.domain.enums import IncidentStatus, Severity, ToolPermission

ServiceName = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]{0,62}$")]


class Page[T](BaseModel):
    items: list[T]
    total: int
    limit: int
    offset: int


class IncidentCreate(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=3, max_length=5000)
    severity: Severity | None = None  # left empty: classified from the text
    affected_services: list[ServiceName] = Field(default_factory=list, max_length=20)


class StatusChange(BaseModel):
    status: IncidentStatus
    reason: str = Field(min_length=3, max_length=1000)
    validation_passed: bool = False


class CancelRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=1000)


class NoteCreate(BaseModel):
    message: str = Field(min_length=1, max_length=5000)


class ApprovalCreate(BaseModel):
    action: str = Field(min_length=3, max_length=300)
    permission: ToolPermission
    reason: str = Field(min_length=3, max_length=2000)
    rollback: str | None = Field(default=None, max_length=2000)


class Decision(BaseModel):
    note: str | None = Field(default=None, max_length=1000)
