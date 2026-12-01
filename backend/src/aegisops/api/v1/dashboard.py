"""Command Centre summary endpoint."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends

from aegisops.api import deps
from aegisops.domain.enums import Role
from aegisops.domain.models import Actor
from aegisops.services.dashboard import DashboardService

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/summary")
async def summary(
    service: Annotated[DashboardService, Depends(deps.dashboard)],
    _: Annotated[Actor, Depends(deps.require(Role.VIEWER))],
) -> dict[str, Any]:
    return await service.summary()
