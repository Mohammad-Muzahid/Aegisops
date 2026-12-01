"""FastAPI dependencies: the services held on app.state and the acting user.

Callers authenticate with a signed bearer token (POST /api/v1/auth/login). For local development only, the
`X-AegisOps-User` and `X-AegisOps-Roles` headers name the caller instead (switch off with
AEGISOPS_ALLOW_DEV_IDENTITY=false); in production they are always refused.
"""

from typing import Annotated, cast

from fastapi import Depends, Header, HTTPException, Request, status

from aegisops.core.config import Environment, Settings
from aegisops.domain.enums import Role
from aegisops.domain.models import Actor
from aegisops.security import tokens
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
    cfg: Annotated[Settings, Depends(settings)],
    user: Annotated[str | None, Header(alias="X-AegisOps-User", max_length=64, pattern=r"^[\w.@-]+$")] = None,
    roles: Annotated[str | None, Header(alias="X-AegisOps-Roles", max_length=128)] = None,
) -> Actor:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        if cfg.auth_secret is None:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign-in is not configured")
        try:
            who = tokens.verify(auth[7:].strip(), cfg.auth_secret.get_secret_value())
        except tokens.TokenError as exc:
            raise HTTPException(
                status.HTTP_401_UNAUTHORIZED, str(exc), headers={"WWW-Authenticate": "Bearer"}
            ) from None
        request.state.actor = who.id
        return who
    if cfg.environment is Environment.PRODUCTION or not cfg.allow_dev_identity:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "Authentication is required", headers={"WWW-Authenticate": "Bearer"}
        )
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
