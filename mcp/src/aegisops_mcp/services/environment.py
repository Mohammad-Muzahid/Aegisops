"""Environment intelligence: service health, service metrics, logs, slow traces, database statistics,
deployments and security events, built from Prometheus, Loki, Tempo and the deployment controller.

Deterministic: fixed PromQL and LogQL queries. The window is validated (1m to 24h).
"""

import re
from typing import Any

from aegisops_mcp.adapters.controller import Controller
from aegisops_mcp.adapters.observability import Loki, Prometheus, Tempo
from aegisops_mcp.core.config import McpSettings
from aegisops_mcp.core.errors import ToolError

_SERVICE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
_WINDOW = re.compile(r"^(\d{1,4})([smh])$")


def check_service(name: str) -> str:
    if not _SERVICE.match(name):
        raise ToolError("Invalid service name")
    return name


def seconds(window: str) -> int:
    m = _WINDOW.match(window)
    if not m:
        raise ToolError("window must look like 30s, 15m or 2h")
    value = int(m.group(1)) * {"s": 1, "m": 60, "h": 3600}[m.group(2)]
    if not 20 <= value <= 86400:
        raise ToolError("window must be between 20s and 24h")
    return value


def minutes(window: str) -> int:
    return max(1, seconds(window) // 60)


class Environment:
    def __init__(self, settings: McpSettings) -> None:
        self.s = settings
        self.prom = Prometheus(settings.prometheus_url)
        self.loki = Loki(settings.loki_url)
        self.tempo = Tempo(settings.tempo_url)
        self.ctl = Controller(settings.controller_url)

    def service_health(self) -> dict[str, Any]:
        up = self.prom.by_label('up{job="sim"}', "service")
        services = self.ctl.get("/services")
        return {"services": [{"name": s["name"], "up": up.get(s["name"], 0) == 1, "version": s["version"],
                              "replicas": s.get("replicas")} for s in services]}  # fmt: skip

    def service_metrics(self, service: str, window: str = "5m") -> dict[str, Any]:
        s, w = check_service(service), f"{min(seconds(window), 3600)}s"
        sel = f'service="{s}"'
        rps = self.prom.scalar(f"sum(rate(http_requests_total{{{sel}}}[{w}]))")
        errors = self.prom.scalar(f'sum(rate(http_requests_total{{{sel},status=~"5.."}}[{w}]))') or 0.0
        p95 = self.prom.scalar(
            f"histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket{{{sel}}}[{w}])))"
        )
        rss = self.prom.scalar(f'process_resident_memory_bytes{{job="sim",{sel}}}')
        trend = self.prom.scalar(f'deriv(process_resident_memory_bytes{{job="sim",{sel}}}[10m])')
        limit = self.s.memory_limit_bytes
        up = self.prom.scalar(f'up{{job="sim",{sel}}}')

        def r(v: float | None, n: int = 3) -> float | None:
            return None if v is None else round(v, n)

        return {
            "service": s, "window": w, "rps": r(rps, 2),
            "error_rate": r(errors / rps if rps else 0.0), "p95_ms": r(p95 * 1000 if p95 is not None else None, 0),
            "cpu": r(self.prom.scalar(f'rate(process_cpu_seconds_total{{job="sim",{sel}}}[{w}])')),
            "memory": r(rss / limit if rss is not None else None), "memory_mb": r(rss / 2**20 if rss else None, 0),
            "memory_trend": r(trend * 60 / limit if trend is not None else None, 4),
            "up": int(up or 0), "measured": up is not None,  # no sample is not the same as down
            "disk_used": r(self.prom.scalar(f"sim_disk_used_ratio{{{sel}}}")),
            "db_pool_in_use": self.prom.scalar(f"sim_db_pool_in_use{{{sel}}}"),
            "db_pool_max": self.prom.scalar(f"sim_db_pool_max{{{sel}}}"),
            "db_pool_waiting": self.prom.scalar(f"sim_db_pool_waiting{{{sel}}}"),
            "redis_up": self.prom.scalar(f"sim_redis_up{{{sel}}}"),
        }  # fmt: skip

    def logs(
        self, service: str, level: str = "warning", window: str = "15m", limit: int = 100, contains: str | None = None
    ) -> dict[str, Any]:
        s = check_service(service)
        levels = {"error": "error|critical|fatal", "warning": "warn|warning|error|critical|fatal", "info": ".+"}
        if level not in levels:
            raise ToolError("level must be error, warning or info")
        logql = f'{{service_name="{s}"}} | detected_level=~"{levels[level]}"'
        if contains:
            if len(contains) > 100 or '"' in contains or "`" in contains:
                raise ToolError("contains must be plain text under 100 characters")
            logql += f' |= "{contains}"'
        lines = self.loki.query_range(logql, minutes(window), max(1, min(limit, 500)))
        counts: dict[str, int] = {}
        for ln in lines:
            counts[ln["level"]] = counts.get(ln["level"], 0) + 1
        return {"service": s, "window": window, "counts": counts, "lines": lines}

    def slow_traces(self, service: str, window: str = "15m", limit: int = 10) -> dict[str, Any]:
        s = check_service(service)
        found = self.tempo.search(s, minutes(window), max(1, min(limit, 20)), min_ms=200)
        traces = [{"trace_id": t["traceID"], "root": t.get("rootTraceName"), "duration_ms": t.get("durationMs"),
                   "spans": self.tempo.spans(t["traceID"])} for t in found[: max(1, min(limit, 10))]]  # fmt: skip
        return {"service": s, "window": window, "traces": traces}

    def db_stats(self) -> dict[str, Any]:
        stats: dict[str, Any] = self.ctl.get("/db_stats")
        stats["app_pools"] = {
            svc: {"in_use": v, "max": self.prom.by_label("sim_db_pool_max", "service").get(svc),
                  "waiting": self.prom.by_label("sim_db_pool_waiting", "service").get(svc)}
            for svc, v in self.prom.by_label("sim_db_pool_in_use", "service").items()
        }  # fmt: skip
        return stats

    def deployments(self, limit: int = 10) -> dict[str, Any]:
        return {"deployments": self.ctl.get(f"/deployments?limit={max(1, min(limit, 50))}")}

    def security_events(self, window: str = "15m") -> dict[str, Any]:
        w = f"{minutes(window)}m"
        fails = self.prom.by_label(f"sum by (client_ip) (increase(sim_auth_failures_total[{w}]))", "client_ip")
        # requests at the edge only: internal service-to-service calls would make the gateway look like one huge client
        reqs = self.prom.by_label(
            f'sum by (client_ip) (increase(sim_client_requests_total{{service="api-gateway"}}[{w}]))', "client_ip"
        )

        def top(d: dict[str, float]) -> dict[str, int]:
            return dict(sorted(((k, round(v)) for k, v in d.items() if v >= 1), key=lambda x: -x[1])[:20])

        return {"window": w, "auth_failures_by_ip": top(fails), "requests_by_ip": top(reqs)}

    def series(self, promql: str, window: str = "30m", step_s: int = 30) -> dict[str, Any]:
        if len(promql) > 500:
            raise ToolError("query too long")
        rows = self.prom.query_range(promql, minutes(window), max(5, min(step_s, 600)))
        return {
            "series": [
                {"labels": r["metric"], "points": [[int(t), float(v)] for t, v in r["values"]]} for r in rows[:20]
            ]
        }

    def query(self, promql: str) -> dict[str, Any]:
        if len(promql) > 500:
            raise ToolError("query too long")
        return {"result": [{"metric": r["metric"], "value": r["value"][1]} for r in self.prom.query(promql)[:100]]}
