"""Validation Agent: checks whether the system actually recovered after execution.

Deterministic: waits for the settle time, then re-reads health and metrics of the affected services and
applies fixed thresholds. The incident is resolved only when every check passes. Does not: change anything.
"""

import asyncio

from aegisops.agents import signals
from aegisops.agents.base import AgentContext, AgentResult
from aegisops.agents.common import Collector
from aegisops.domain.enums import IncidentStatus, StatementKind
from aegisops.orchestration.state import Finding, IncidentState

PROBLEM = {
    "service_down",
    "error_rate_high",
    "latency_high",
    "db_pool_exhausted",
    "redis_down",
    "disk_full",
    "memory_high",
}


class ValidationAgent:
    name = "validate"

    def __init__(self, settle_s: float = 30, attempts: int = 6, interval_s: float = 15) -> None:
        self.settle_s, self.attempts, self.interval_s = settle_s, attempts, interval_s

    async def run(self, state: IncidentState, ctx: AgentContext) -> AgentResult:
        if not (state.execution_result or {}).get("ok"):
            return AgentResult(updates={"validation_result": {"passed": False, "reason": "execution did not complete"}})
        await asyncio.sleep(self.settle_s)
        col = Collector(self.name, ctx)
        services = (
            sorted({str(e.data["service"]) for e in state.evidence if e.live and e.data.get("service")})
            or state.affected_services
        )
        remaining: dict[str, list[str]] = {"pending": ["not checked"]}
        # recovery takes a moment: re-check over a short recent window until healthy or out of attempts
        for attempt in range(max(1, self.attempts)):
            if attempt:
                await asyncio.sleep(self.interval_s)
            remaining = {}
            for service in services[:4]:
                m = await col.get("service_metrics", {"service": service, "window": "30s"}, "metrics", "after")
                if m is None:
                    remaining[service] = ["metrics unavailable"]
                    continue
                bad = sorted(set(signals.from_metrics(m)) & PROBLEM)
                col.add(
                    "metrics",
                    "service_metrics",
                    f"check {attempt + 1} after remediation, {service}: error rate {m.get('error_rate')}, "
                    f"p95 {m.get('p95_ms')} ms; problems: {bad or 'none'}",
                    m,
                    bad,
                )
                if bad:
                    remaining[service] = bad
            if not remaining:
                break
        passed = not remaining and bool(services)
        finding = Finding(
            agent=self.name,
            kind=StatementKind.FACT if passed else StatementKind.OBSERVATION,
            confidence=1.0,
            statement="Validation passed: all checked services within thresholds"
            if passed
            else f"Validation failed: {remaining}",
            evidence_ids=[e.id for e in col.evidence],
        )
        return AgentResult(
            evidence=col.evidence,
            findings=[finding],
            tool_calls=col.calls,
            updates={
                "validation_result": {"passed": passed, "remaining": remaining, "checked": services},
                "status": IncidentStatus.VALIDATING,
            },
        )
