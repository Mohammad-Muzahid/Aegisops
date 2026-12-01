"""Evaluation results: runs (model, prompt and agent versions, summary metrics) and per-scenario results.

Runs are produced by `aegisops-eval` (make evaluate). Reading the latest run also refreshes the
`aegisops_eval_score` gauges so Grafana shows the current quality.
"""

from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, HTTPException, Request, status

from aegisops.api import deps
from aegisops.domain.enums import Role
from aegisops.domain.models import Actor
from aegisops.observability import metrics
from aegisops.services.store import Store

router = APIRouter(prefix="/evaluations", tags=["evaluations"])


def _store(request: Request) -> Store:
    return cast(Store, request.app.state.store)


@router.get("")
async def list_runs(
    request: Request, _: Annotated[Actor, Depends(deps.require(Role.VIEWER))], limit: int = 50
) -> list[dict[str, Any]]:
    runs = await _store(request).list_evaluations(max(1, min(limit, 200)))
    if runs:
        for key, value in runs[0]["summary"].items():
            if isinstance(value, int | float):
                metrics.EVAL_SCORE.labels(key).set(value)
    return runs


@router.get("/{run_id}")
async def get_run(
    run_id: str, request: Request, _: Annotated[Actor, Depends(deps.require(Role.VIEWER))]
) -> dict[str, Any]:
    run = await _store(request).get_evaluation(run_id)
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No evaluation {run_id}")
    return run
