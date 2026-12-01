"""Load-test results produced by `make load-test` (tests/performance/results/latest.json)."""

import json
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends

from aegisops.api import deps
from aegisops.domain.enums import Role
from aegisops.domain.models import Actor

router = APIRouter(prefix="/performance", tags=["performance"])
LATEST = Path(__file__).resolve().parents[5] / "tests" / "performance" / "results" / "latest.json"


@router.get("/load-test")
async def load_test(_: Annotated[Actor, Depends(deps.require(Role.VIEWER))]) -> dict[str, Any] | None:
    if not LATEST.is_file():
        return None
    data: dict[str, Any] = json.loads(LATEST.read_text())
    return data
