"""Load-test results produced by `make load-test` (tests/performance/results/latest.json)."""

import json
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends

from aegisops.api import deps
from aegisops.core.config import Settings
from aegisops.domain.enums import Role
from aegisops.domain.models import Actor

router = APIRouter(prefix="/performance", tags=["performance"])
LATEST = Path(__file__).resolve().parents[5] / "tests" / "performance" / "results" / "latest.json"


@router.get("/load-test")
async def load_test(
    _: Annotated[Actor, Depends(deps.require(Role.VIEWER))], cfg: Annotated[Settings, Depends(deps.settings)]
) -> dict[str, Any] | None:
    file = Path(cfg.load_test_file) if cfg.load_test_file else LATEST
    if not file.is_file():
        return None
    data: dict[str, Any] = json.loads(file.read_text())
    return data
