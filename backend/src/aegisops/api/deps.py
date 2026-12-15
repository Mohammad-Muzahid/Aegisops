"""FastAPI dependencies: the services held on app.state and the acting user.

There is no sign-in: AegisOps runs on one person's computer and answers only to it (api/middleware.py refuses
other hosts and other websites). The `X-AegisOps-User` and `X-AegisOps-Roles` headers say who acts, for the audit
trail and to keep roles apart (an operator cannot approve); they are not a protection against other programs
on the same computer.
"""

from typing import Annotated, cast

from fastapi import Depends, Header, HTTPException, Request, status

from aegisops.core.config import Settings
from aegisops.domain.enums import Role
from aegisops.domain.models import Actor
from aegisops.services.approvals import ApprovalService
from aegisops.services.audit import AuditService
from aegisops.services.dashboard import DashboardService
from aegisops.services.incidents import IncidentService


def settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


def incidents(request: Request) -> IncidentService:
    return cast(IncidentService, request.app.state.incidents)


def approvals(request: Request) -> ApprovalService:
    return cast(ApprovalService, request.app.state.approvals)


def audit(request: Request) -> AuditService:
    return cast(AuditService, request.app.state.audit)


def dashboard(request: Request) -> DashboardService:
    return cast(DashboardService, request.app.state.dashboard)


def actor(
    request: Request,
    user: Annotated[str | None, Header(alias="X-AegisOps-User", max_length=64, pattern=r"^[\w.@-]+$")] = None,
    roles: Annotated[str | None, Header(alias="X-AegisOps-Roles", max_length=128)] = None,
) -> Actor:
    try:
        parsed = [Role(r.strip()) for r in roles.split(",")] if roles else list(Role)
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Unknown role in X-AegisOps-Roles") from None
    request.state.actor = user or "local-dev"
    return Actor(id=user or "local-dev", kind="user", roles=parsed)


def require(role: Role):  # type: ignore[no-untyped-def]
    """Dependency factory: the actor must hold `role` (admins hold every role)."""

    def check(who: Annotated[Actor, Depends(actor)]) -> Actor:
        if not who.has(role):
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"The {role} role is required")
        return who

    return check
