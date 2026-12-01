"""Load test of the AegisOps API (Locust).

Profiles (choose the user classes on the command line):
  api              DashboardUser (Command Centre, incidents, investigation, audit), OperatorUser (creates
                   incidents with idempotency keys), ToolUser (read-only MCP tools: health, metrics)
  investigations   InvestigatorUser: reports incidents and starts investigations (agent work in the workers)
Run with `make load-test` (headless, results in tests/performance/results/). Start the API with
AEGISOPS_LLM_DEFAULT=fake:load and AEGISOPS_LLM_REASONING=fake:load to measure the platform, not the model,
and with a high AEGISOPS_RATE_LIMIT_PER_MINUTE (the limiter would otherwise, correctly, slow the test down).
"""

import random
import uuid

from locust import HttpUser, between, task

H = {"X-AegisOps-User": "loadtest", "X-AegisOps-Roles": "operator,viewer"}


class DashboardUser(HttpUser):
    weight = 6
    wait_time = between(0.2, 1.0)

    def on_start(self) -> None:
        r = self.client.get("/api/v1/incidents?limit=20", headers=H, name="GET /incidents")
        self.ids = [i["id"] for i in r.json().get("items", [])] if r.ok else []

    @task(4)
    def summary(self) -> None:
        self.client.get("/api/v1/dashboard/summary", headers=H, name="GET /dashboard/summary")

    @task(3)
    def incidents(self) -> None:
        self.client.get("/api/v1/incidents?limit=50", headers=H, name="GET /incidents")

    @task(2)
    def investigation(self) -> None:
        if self.ids:
            with self.client.get(
                f"/api/v1/incidents/{random.choice(self.ids)}/investigation",
                headers=H,
                name="GET /incidents/{id}/investigation",
                catch_response=True,
            ) as r:
                if r.status_code == 404:  # an incident without an investigation is a valid answer
                    r.success()

    @task(1)
    def audit(self) -> None:
        self.client.get("/api/v1/audit?limit=50", headers=H, name="GET /audit")


class OperatorUser(HttpUser):
    """Profile "api": people reporting incidents (idempotent creation)."""

    weight = 2
    wait_time = between(1, 3)

    @task
    def create(self) -> None:
        body = {
            "title": "Load test: payment API failing",
            "description": "synthetic incident created by the load test",
            "affected_services": ["payment-service"],
        }
        self.client.post(
            "/api/v1/incidents", json=body, headers={**H, "Idempotency-Key": uuid.uuid4().hex}, name="POST /incidents"
        )


class InvestigatorUser(HttpUser):
    """Profile "investigations": each user reports an incident and starts an investigation, then waits for it."""

    wait_time = between(2, 4)

    @task
    def investigate(self) -> None:
        r = self.client.post(
            "/api/v1/incidents",
            json={"title": "Load test: checkout slow", "description": "p95 above 2 seconds"},
            headers=H,
            name="POST /incidents (investigation)",
        )
        if r.ok:
            self.client.post(
                f"/api/v1/incidents/{r.json()['id']}/investigate", headers=H, name="POST /incidents/{id}/investigate"
            )


class ToolUser(HttpUser):
    weight = 2
    wait_time = between(0.5, 2)

    @task(2)
    def health(self) -> None:
        self.client.post("/api/v1/tools/service_health", json={}, headers=H, name="POST /tools/service_health")

    @task(1)
    def metrics(self) -> None:
        svc = random.choice(["api-gateway", "payment-service", "user-service", "notification-service"])
        self.client.post(
            "/api/v1/tools/service_metrics",
            json={"service": svc, "window": "5m"},
            headers=H,
            name="POST /tools/service_metrics",
        )
