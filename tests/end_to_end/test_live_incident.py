"""End-to-end test against the real running stack: simulated company, fault injection, AegisOps API and worker.

Breaks the payment database pool for real, then drives the whole flow through the public API the way a person
would: report the incident, investigate, approve the fix, and check the incident is resolved with the right cause.

Needs the stack running (`make start`, the API and a worker) and is skipped otherwise:
    AEGISOPS_E2E_API=http://127.0.0.1:8100 uv run pytest tests/end_to_end -v
Takes 3-15 minutes depending on the model (the simulation needs time to show the symptoms, validation waits for
recovery). With the local qwen3:14b each model call takes about 15 s.
"""

import os
import sys
import time
from pathlib import Path
from typing import Any

import httpx
import pytest

API = os.environ.get("AEGISOPS_E2E_API")
SETTLE_S = float(os.environ.get("AEGISOPS_E2E_SETTLE_S", "75"))
TIMEOUT_S = float(os.environ.get("AEGISOPS_E2E_TIMEOUT_S", "900"))  # a local 14B model needs ~15 s per call
OPERATOR = {"X-AegisOps-User": "e2e.operator", "X-AegisOps-Roles": "operator"}
APPROVER = {"X-AegisOps-User": "e2e.approver", "X-AegisOps-Roles": "approver"}  # this test approves its own fault's fix

pytestmark = pytest.mark.skipif(not API, reason="set AEGISOPS_E2E_API to run against a running stack")

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "simulated-environment" / "fault-injection"))


def _wait(client: httpx.Client, incident: str, done: tuple[str, ...], timeout_s: float = TIMEOUT_S) -> dict[str, Any]:
    end = time.monotonic() + timeout_s
    while time.monotonic() < end:
        response = client.get(f"/api/v1/incidents/{incident}/investigation", headers=OPERATOR)
        assert response.status_code == 200, (
            f"{response.status_code}: {response.text}"
        )  # fail fast, never wait on an error
        body: dict[str, Any] = response.json()
        if body.get("status") in done:
            return body
        time.sleep(5)
    pytest.fail(f"investigation of {incident} did not reach {done} within {timeout_s:.0f} s")


def test_database_pool_exhaustion_is_found_fixed_and_validated() -> None:
    import inject  # type: ignore[import-not-found]

    assert API
    with httpx.Client(base_url=API, timeout=30) as client:
        assert client.get("/health").json()["status"] == "ok"
        inject.clear("all")
        inject.INJECT["db_connection_exhaustion"]()
        try:
            time.sleep(SETTLE_S)  # let errors reach the metrics and logs the agents read
            created = client.post(
                "/api/v1/incidents",
                headers=OPERATOR,
                json={
                    "title": "Investigate why the payment API is failing",
                    "description": "Customers report checkout errors (end-to-end test)",
                    "affected_services": [],
                },
            )
            assert created.status_code == 201, created.text
            incident = created.json()["id"]
            assert client.post(f"/api/v1/incidents/{incident}/investigate", headers=OPERATOR).status_code == 202

            paused = _wait(client, incident, ("awaiting_approval", "finished", "error"))
            assert paused["status"] == "awaiting_approval", paused.get("state", {}).get("stop_reason")
            top = paused["state"]["root_cause_candidates"][0]
            assert top["cause"] == "database_connection_exhaustion"
            assert top["confidence"] >= 0.7

            # the operator who opened it cannot approve it; an approver can
            pending = client.get(
                "/api/v1/approvals", params={"status": "pending", "incident_id": incident}, headers=APPROVER
            ).json()
            assert pending, "no pending approval"
            refused = client.post(
                f"/api/v1/approvals/{pending[0]['id']}/approve", headers=OPERATOR, json={"note": "not my role"}
            )
            assert refused.status_code == 403
            approved = client.post(
                f"/api/v1/approvals/{pending[0]['id']}/approve", headers=APPROVER, json={"note": "end-to-end test"}
            )
            assert approved.status_code == 200, approved.text

            finished = _wait(client, incident, ("finished", "error"))
            assert finished["status"] == "finished"
            assert finished["state"]["execution_result"]["ok"] is True
            assert finished["state"]["validation_result"]["passed"] is True

            record = client.get(f"/api/v1/incidents/{incident}", headers=OPERATOR).json()
            assert record["status"] == "resolved"
            assert record["root_cause"] == "database_connection_exhaustion"
            actions = {
                e["action"]
                for e in client.get("/api/v1/audit", params={"limit": 500}, headers=APPROVER).json()["items"]
            }
            assert {"incident.create", "approval.approve"} <= actions
        finally:
            inject.clear("all")
