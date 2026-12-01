"""Approval endpoints: list waiting actions, request one, approve or reject it."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from aegisops.api import deps
from aegisops.api.v1.schemas import ApprovalCreate, Decision
from aegisops.domain.enums import ApprovalStatus, Role
from aegisops.domain.models import Actor, Approval
from aegisops.services.approvals import ApprovalService

router = APIRouter(tags=["approvals"])
Service = Annotated[ApprovalService, Depends(deps.approvals)]


@router.get("/approvals")
async def list_approvals(
    service: Service,
    _: Annotated[Actor, Depends(deps.require(Role.VIEWER))],
    status_: Annotated[ApprovalStatus | None, Query(alias="status")] = None,
    incident_id: str | None = None,
) -> list[Approval]:
    return await service.find(status_, incident_id)


@router.post("/incidents/{incident_id}/approvals", status_code=status.HTTP_201_CREATED)
async def request_approval(
    incident_id: str,
    body: ApprovalCreate,
    service: Service,
    who: Annotated[Actor, Depends(deps.require(Role.OPERATOR))],
) -> Approval:
    return await service.request(
        incident_id,
        who,
        action=body.action,
        permission=body.permission,
        reason=body.reason,
        rollback=body.rollback,
    )


@router.post("/approvals/{approval_id}/approve")
async def approve(
    approval_id: str, body: Decision, service: Service, who: Annotated[Actor, Depends(deps.actor)]
) -> Approval:
    return await service.decide(approval_id, who, approve=True, note=body.note)


@router.post("/approvals/{approval_id}/reject")
async def reject(
    approval_id: str, body: Decision, service: Service, who: Annotated[Actor, Depends(deps.actor)]
) -> Approval:
    return await service.decide(approval_id, who, approve=False, note=body.note)
