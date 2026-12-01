"""Version 1 of the HTTP API, mounted at /api/v1."""

from fastapi import APIRouter

from aegisops.api.v1 import (
    approvals,
    audit,
    auth,
    dashboard,
    evaluations,
    incidents,
    investigations,
    performance,
    tools,
)

router = APIRouter(prefix="/api/v1")
for module in (auth, incidents, approvals, audit, dashboard, investigations, tools, evaluations, performance):
    router.include_router(module.router)
