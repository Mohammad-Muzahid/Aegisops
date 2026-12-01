"""Sign-in and user administration.

POST /auth/login returns a signed access token. GET /auth/me says who you are. GET /auth/mode tells the
dashboard whether the development identity is allowed. User administration needs the admin role.
"""

from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from aegisops.api import deps
from aegisops.core.config import Environment, Settings
from aegisops.domain.enums import Role
from aegisops.domain.models import Actor
from aegisops.security import tokens
from aegisops.security.passwords import MIN_LENGTH, verify_password
from aegisops.services.audit import AuditService

router = APIRouter(prefix="/auth", tags=["auth"])
Cfg = Annotated[Settings, Depends(deps.settings)]
Audit = Annotated[AuditService, Depends(deps.audit)]


class Login(BaseModel):
    username: str = Field(min_length=1, max_length=64, pattern=r"^[\w.@-]+$")
    password: str = Field(min_length=1, max_length=256)


class UserIn(BaseModel):
    username: str = Field(min_length=2, max_length=64, pattern=r"^[\w.@-]+$")
    display_name: str = Field(default="", max_length=120)
    roles: list[Role] = Field(min_length=1)
    password: str | None = Field(default=None, min_length=MIN_LENGTH, max_length=256)
    active: bool = True


def _users(request: Request) -> Any:
    return request.app.state.users


@router.get("/mode")
async def mode(cfg: Cfg) -> dict[str, Any]:
    return {"dev_identity": cfg.allow_dev_identity and cfg.environment is not Environment.PRODUCTION,
            "sign_in": cfg.auth_secret is not None}  # fmt: skip


@router.post("/login")
async def login(body: Login, request: Request, cfg: Cfg, audit: Audit) -> dict[str, Any]:
    if cfg.auth_secret is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Sign-in is not configured (AEGISOPS_AUTH_SECRET)")
    limiter = request.app.state.login_limiter
    ip = request.client.host if request.client else "unknown"
    allowed, _ = await limiter.hit(f"login:{ip}")
    if not allowed:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "Too many sign-in attempts; wait a minute", headers={"Retry-After": "60"}
        )
    user = await _users(request).get(body.username)
    if user is None or not user.is_active or not verify_password(body.password, user.password_hash):
        await audit.record(Actor(id=body.username, kind="user"), "auth.login_failed", None, {"ip": ip})
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong username or password")  # same message either way
    token, expires = tokens.issue(user.username, user.roles, cfg.auth_secret.get_secret_value(), cfg.token_ttl_minutes)
    await audit.record(Actor(id=user.username, kind="user"), "auth.login", None, {"ip": ip})
    return {"access_token": token, "token_type": "bearer", "expires_at": expires.isoformat(),
            "user": {"username": user.username, "display_name": user.display_name, "roles": user.roles}}  # fmt: skip


@router.get("/me")
async def me(who: Annotated[Actor, Depends(deps.actor)]) -> dict[str, Any]:
    return {"username": who.id, "roles": who.roles}


@router.get("/users")
async def list_users(request: Request, _: Annotated[Actor, Depends(deps.require(Role.ADMIN))]) -> list[dict[str, Any]]:
    return [{"username": u.username, "display_name": u.display_name, "roles": u.roles, "active": u.is_active}
            for u in await _users(request).all()]  # fmt: skip


@router.put("/users")
async def upsert_user(
    body: UserIn, request: Request, audit: Audit, who: Annotated[Actor, Depends(deps.require(Role.ADMIN))]
) -> dict[str, Any]:
    if body.username == who.id and Role.ADMIN not in body.roles:
        raise HTTPException(status.HTTP_409_CONFLICT, "You cannot remove your own admin role")
    try:
        user = await _users(request).upsert(body.username, body.display_name, body.roles, body.password, body.active)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from None
    await audit.record(who, "user.upsert", body.username, {"roles": [r.value for r in body.roles], "active": body.active,
                                                          "password_changed": body.password is not None})  # fmt: skip
    return cast(dict[str, Any], {"username": user.username, "roles": user.roles, "active": user.is_active})
