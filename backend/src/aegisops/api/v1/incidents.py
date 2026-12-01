"""Incident endpoints. Thin: validate input, call IncidentService, return the result."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Response, status

from aegisops.api import deps
from aegisops.api.v1.schemas import CancelRequest, IncidentCreate, NoteCreate, Page, StatusChange
from aegisops.domain.enums import IncidentStatus, Role
from aegisops.domain.models import Actor, Incident, IncidentEvent
from aegisops.services.incidents import IncidentService

router = APIRouter(prefix="/incidents", tags=["incidents"])
Service = Annotated[IncidentService, Depends(deps.incidents)]
Operator = Annotated[Actor, Depends(deps.require(Role.OPERATOR))]
Viewer = Annotated[Actor, Depends(deps.require(Role.VIEWER))]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create(
    body: IncidentCreate,
    service: Service,
    who: Operator,
    response: Response,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key", max_length=100)] = None,
) -> Incident:
    incident, created = await service.create(
        who,
        title=body.title,
        description=body.description,
        severity=body.severity,
        affected_services=body.affected_services,
        idempotency_key=idempotency_key,
    )
    if not created:
        response.status_code = status.HTTP_200_OK
    return incident


@router.get("")
async def list_incidents(
    service: Service,
    _: Viewer,
    status_: Annotated[IncidentStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[Incident]:
    items, total = await service.find(status_, limit, offset)
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.get("/{incident_id}")
async def get(incident_id: str, service: Service, _: Viewer) -> Incident:
    return await service.get(incident_id)


@router.get("/{incident_id}/events")
async def events(incident_id: str, service: Service, _: Viewer) -> list[IncidentEvent]:
    return await service.events(incident_id)


@router.post("/{incident_id}/status")
async def change_status(incident_id: str, body: StatusChange, service: Service, who: Operator) -> Incident:
    return await service.transition(
        incident_id, body.status, who, body.reason, {"validation_passed": body.validation_passed}
    )


@router.post("/{incident_id}/cancel")
async def cancel(incident_id: str, body: CancelRequest, service: Service, who: Operator) -> Incident:
    return await service.cancel(incident_id, who, body.reason)


@router.post("/{incident_id}/notes", status_code=status.HTTP_201_CREATED)
async def add_note(incident_id: str, body: NoteCreate, service: Service, who: Operator) -> IncidentEvent:
    return await service.add_note(incident_id, who, body.message)
