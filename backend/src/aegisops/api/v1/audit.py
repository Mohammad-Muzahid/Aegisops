"""Audit log endpoint (read-only; the log itself is append-only)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from aegisops.api import deps
from aegisops.api.v1.schemas import Page
from aegisops.domain.enums import Role
from aegisops.domain.models import Actor, AuditEntry
from aegisops.services.audit import AuditService

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("")
async def list_audit(
    service: Annotated[AuditService, Depends(deps.audit)],
    _: Annotated[Actor, Depends(deps.require(Role.VIEWER))],
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[AuditEntry]:
    items, total = await service.find(limit, offset)
    return Page(items=items, total=total, limit=limit, offset=offset)
