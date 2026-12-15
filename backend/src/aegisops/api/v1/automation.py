"""Automatic investigations and the AI model: read and change both from the dashboard."""

from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, HTTPException, Request, status

from aegisops.api import deps
from aegisops.domain.enums import Role
from aegisops.domain.models import Actor
from aegisops.services.ai_models import AiModelService, ModelChoice
from aegisops.services.automation import AutomationConfig, AutomationService

router = APIRouter()
Viewer = Annotated[Actor, Depends(deps.require(Role.VIEWER))]
Operator = Annotated[Actor, Depends(deps.require(Role.OPERATOR))]
Admin = Annotated[Actor, Depends(deps.require(Role.ADMIN))]


def automation(request: Request) -> AutomationService:
    svc = getattr(request.app.state, "automation", None)
    if svc is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Automatic checks are not available")
    return cast(AutomationService, svc)


def ai_models(request: Request) -> AiModelService:
    return cast(AiModelService, request.app.state.ai_models)


Auto = Annotated[AutomationService, Depends(automation)]
Ai = Annotated[AiModelService, Depends(ai_models)]


@router.get("/automation", tags=["automation"])
async def get_automation(svc: Auto, _: Viewer) -> dict[str, Any]:
    return await svc.view()


@router.put("/automation", tags=["automation"])
async def put_automation(body: AutomationConfig, svc: Auto, who: Operator) -> dict[str, Any]:
    return await svc.save(body, who)


@router.post("/automation/run", tags=["automation"])
async def run_automation(svc: Auto, who: Operator) -> dict[str, Any]:
    return await svc.run_now(who)


@router.get("/ai-model", tags=["ai model"])
async def get_ai_model(svc: Ai, _: Viewer) -> dict[str, Any]:
    return await svc.overview()


@router.put("/ai-model", tags=["ai model"])
async def put_ai_model(body: ModelChoice, svc: Ai, who: Admin) -> dict[str, Any]:
    return await svc.save(body, who)


@router.post("/ai-model/test", tags=["ai model"])
async def test_ai_model(svc: Ai, who: Admin) -> dict[str, Any]:
    return await svc.test(who)


@router.post("/ai-model/{connection}/connect", tags=["ai model"], status_code=status.HTTP_202_ACCEPTED)
async def connect_ai_model(connection: str, svc: Ai, who: Admin) -> dict[str, Any]:
    return await svc.connect(connection, who)
