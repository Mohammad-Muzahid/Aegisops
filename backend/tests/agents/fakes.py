"""A scripted tool gateway: canned tool answers for a "payment database connection exhaustion" incident."""

from datetime import UTC, datetime, timedelta
from typing import Any

from aegisops.tools.gateway import ToolDenied

NOW = datetime.now(UTC)

DB_EXHAUSTION: dict[str, Any] = {
    "service_health": {"services": [{"name": "payment-service", "up": True}, {"name": "user-service", "up": True}]},
    "service_metrics": {
        "service": "payment-service",
        "cpu": 0.35,
        "memory": 0.5,
        "error_rate": 0.31,
        "p95_ms": 4200,
        "up": 1,
        "db_pool_in_use": 20,
        "db_pool_max": 20,
        "redis_up": 1,
        "disk_used": 0.4,
    },
    "logs_search": {
        "counts": {"error": 140, "warning": 12},
        "lines": [
            {"level": "error", "msg": "QueuePool limit of size 20 overflow 0 reached, connection timed out"},
            {"level": "error", "msg": "payment failed: connection pool exhausted"},
            {"level": "info", "msg": "pool exhausted (info lines are ignored)"},
        ],
    },
    "traces_slowest": {
        "traces": [
            {
                "spans": [
                    {"service": "payment-service", "duration_ms": 200},
                    {"service": "postgres", "duration_ms": 3900, "error": False},
                ]
            }
        ]
    },
    "db_stats": {"connections": 98, "max_connections": 100, "waiting": 14, "slow_queries": [], "locks_waiting": 0},
    "deployments_recent": {
        "deployments": [
            {
                "service": "user-service",
                "version": "1.4.0",
                "at": (NOW - timedelta(days=3)).isoformat(),
                "status": "ok",
                "changes": {},
            }
        ]
    },
    "security_events": {"auth_failures_by_ip": {"10.0.0.5": 2}, "requests_by_ip": {"10.0.0.5": 40, "10.0.0.6": 60}},
}


class FakeGateway:
    def __init__(self, answers: dict[str, Any], deny: set[str] | None = None) -> None:
        self.answers, self.deny, self.calls = answers, deny or set(), []

    async def call(self, agent: str, tool: str, args: dict[str, Any], approval_id: str | None = None) -> dict[str, Any]:
        self.calls.append((agent, tool, args))
        if tool in self.deny or tool not in self.answers:
            raise ToolDenied(f"{tool} not available")
        return self.answers[tool]
