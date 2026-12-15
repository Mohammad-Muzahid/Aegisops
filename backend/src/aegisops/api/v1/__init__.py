"""Version 1 of the HTTP API, mounted at /api/v1."""

from fastapi import APIRouter

from aegisops.api.v1 import (
    approvals,
    audit,
    automation,
    dashboard,
    evaluations,
    incidents,
    investigations,
    performance,
    tools,
)

router = APIRouter(prefix="/api/v1")
for module in (
    incidents,
    approvals,
    audit,
    dashboard,
    investigations,
    tools,
    evaluations,
    performance,
    automation,
):
    router.include_router(module.router)
