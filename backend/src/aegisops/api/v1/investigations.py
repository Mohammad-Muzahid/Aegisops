"""Investigation endpoints: start one, read its progress and report, describe the workflow graph."""

from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, HTTPException, Request, status

from aegisops.api import deps
from aegisops.domain.enums import Role
from aegisops.domain.models import Actor
from aegisops.services.investigations import GRAPH, InvestigationService

router = APIRouter(tags=["investigations"])


def service(request: Request) -> InvestigationService:
    svc = getattr(request.app.state, "investigations", None)
    if svc is None:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Investigations are not available (runtime not started)"
        )
    return cast(InvestigationService, svc)


Service = Annotated[InvestigationService, Depends(service)]


@router.post("/incidents/{incident_id}/investigate", status_code=status.HTTP_202_ACCEPTED)
async def start(
    incident_id: str, svc: Service, who: Annotated[Actor, Depends(deps.require(Role.OPERATOR))]
) -> dict[str, Any]:
    return await svc.start(incident_id, who)


@router.get("/incidents/{incident_id}/investigation")
async def get(
    incident_id: str, svc: Service, _: Annotated[Actor, Depends(deps.require(Role.VIEWER))]
) -> dict[str, Any]:
    snapshot = await svc.get(incident_id)
    if snapshot is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No investigation for {incident_id}")
    return snapshot


@router.get("/investigations/graph")
async def graph(_: Annotated[Actor, Depends(deps.require(Role.VIEWER))]) -> dict[str, Any]:
    return GRAPH
