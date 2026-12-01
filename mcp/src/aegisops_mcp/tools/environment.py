"""Environment tools: observability reads (READ_ONLY) and remediation actions on the simulated company
(MODIFICATION: the AegisOps tool gateway runs them only with an approved approval; Claude Code asks first)."""

import asyncio
from typing import Any

from mcp.server.mcpserver import MCPServer

from aegisops_mcp.core.config import get_settings
from aegisops_mcp.core.permissions import Permission, annotations
from aegisops_mcp.services.environment import Environment, check_service

_FAULTS = {"db_connection_exhaustion", "slow_query", "memory_leak", "redis_failure", "auth_failure",
           "dependency_timeout", "disk_exhaustion", "security_anomaly"}  # fmt: skip


def _env() -> Environment:
    return Environment(get_settings())


def register(mcp: MCPServer) -> None:
    def _service_health_sync() -> dict[str, Any]:
        """Every service: up or down (Prometheus scrape), running version, replicas."""
        return _env().service_health()

    @mcp.tool(annotations=annotations("service_health", Permission.READ_ONLY, "Service health"))
    async def service_health() -> dict[str, Any]:
        """Every service: up or down (Prometheus scrape), running version, replicas."""
        return await asyncio.to_thread(_service_health_sync)

    def _service_metrics_sync(service: str, window: str = "5m") -> dict[str, Any]:
        """Request rate, error rate, p95 latency, CPU, memory and trend, disk, DB pool, Redis for one service."""
        return _env().service_metrics(service, window)

    @mcp.tool(annotations=annotations("service_metrics", Permission.READ_ONLY, "Service metrics"))
    async def service_metrics(service: str, window: str = "5m") -> dict[str, Any]:
        """Request rate, error rate, p95 latency, CPU, memory and trend, disk, DB pool, Redis for one service."""
        return await asyncio.to_thread(_service_metrics_sync, service=service, window=window)

    def _metrics_query_sync(promql: str) -> dict[str, Any]:
        """Instant PromQL query against Prometheus (first 100 series)."""
        return _env().query(promql)

    @mcp.tool(annotations=annotations("metrics_query", Permission.READ_ONLY, "PromQL query"))
    async def metrics_query(promql: str) -> dict[str, Any]:
        """Instant PromQL query against Prometheus (first 100 series)."""
        return await asyncio.to_thread(_metrics_query_sync, promql=promql)

    def _metrics_range_sync(promql: str, window: str = "30m", step_s: int = 30) -> dict[str, Any]:
        """PromQL range query (up to 20 series) for charts."""
        return _env().series(promql, window, step_s)

    @mcp.tool(annotations=annotations("metrics_range", Permission.READ_ONLY, "PromQL over time"))
    async def metrics_range(promql: str, window: str = "30m", step_s: int = 30) -> dict[str, Any]:
        """PromQL range query (up to 20 series) for charts."""
        return await asyncio.to_thread(_metrics_range_sync, promql=promql, window=window, step_s=step_s)

    def _logs_search_sync(service: str, level: str = "warning", window: str = "15m", limit: int = 100,
                    contains: str | None = None) -> dict[str, Any]:  # fmt: skip
        """Log lines of a service from Loki at or above a level, newest first, with counts per level."""
        return _env().logs(service, level, window, limit, contains)

    @mcp.tool(annotations=annotations("logs_search", Permission.READ_ONLY, "Search logs"))
    async def logs_search(service: str, level: str = "warning", window: str = "15m", limit: int = 100,
                    contains: str | None = None) -> dict[str, Any]:  # fmt: skip
        """Log lines of a service from Loki at or above a level, newest first, with counts per level."""
        return await asyncio.to_thread(
            _logs_search_sync, service=service, level=level, window=window, limit=limit, contains=contains
        )

    def _traces_slowest_sync(service: str, window: str = "15m", limit: int = 10) -> dict[str, Any]:
        """Slowest traces through a service from Tempo, with each span's service and duration."""
        return _env().slow_traces(service, window, limit)

    @mcp.tool(annotations=annotations("traces_slowest", Permission.READ_ONLY, "Slow traces"))
    async def traces_slowest(service: str, window: str = "15m", limit: int = 10) -> dict[str, Any]:
        """Slowest traces through a service from Tempo, with each span's service and duration."""
        return await asyncio.to_thread(_traces_slowest_sync, service=service, window=window, limit=limit)

    def _db_stats_sync() -> dict[str, Any]:
        """Connections vs maximum, transactions held open, slow queries, lock waits, application pool usage."""
        return _env().db_stats()

    @mcp.tool(annotations=annotations("db_stats", Permission.READ_ONLY, "Database statistics"))
    async def db_stats() -> dict[str, Any]:
        """Connections vs maximum, transactions held open, slow queries, lock waits, application pool usage."""
        return await asyncio.to_thread(_db_stats_sync)

    def _deployments_recent_sync(limit: int = 10) -> dict[str, Any]:
        """Latest deployments with version, time, status and code/configuration changes."""
        return _env().deployments(limit)

    @mcp.tool(annotations=annotations("deployments_recent", Permission.READ_ONLY, "Recent deployments"))
    async def deployments_recent(limit: int = 10) -> dict[str, Any]:
        """Latest deployments with version, time, status and code/configuration changes."""
        return await asyncio.to_thread(_deployments_recent_sync, limit=limit)

    def _security_events_sync(window: str = "15m") -> dict[str, Any]:
        """Failed authentications and requests per client address."""
        return _env().security_events(window)

    @mcp.tool(annotations=annotations("security_events", Permission.READ_ONLY, "Security events"))
    async def security_events(window: str = "15m") -> dict[str, Any]:
        """Failed authentications and requests per client address."""
        return await asyncio.to_thread(_security_events_sync, window=window)

    def _restart_service_sync(service: str) -> dict[str, Any]:
        """Restart a simulated service (releases held connections, memory, temporary files)."""
        return dict(_env().ctl.post(f"/restart/{check_service(service)}"))

    @mcp.tool(annotations=annotations("restart_service", Permission.MODIFICATION, "Restart a service"))
    async def restart_service(service: str) -> dict[str, Any]:
        """Restart a simulated service (releases held connections, memory, temporary files)."""
        return await asyncio.to_thread(_restart_service_sync, service=service)

    def _rollback_deployment_sync(service: str) -> dict[str, Any]:
        """Roll a simulated service back to the version and configuration before its last deployment."""
        return dict(_env().ctl.post(f"/rollback/{check_service(service)}"))

    @mcp.tool(annotations=annotations("rollback_deployment", Permission.MODIFICATION, "Roll back a deployment"))
    async def rollback_deployment(service: str) -> dict[str, Any]:
        """Roll a simulated service back to the version and configuration before its last deployment."""
        return await asyncio.to_thread(_rollback_deployment_sync, service=service)

    def _scale_service_sync(service: str, replicas: int) -> dict[str, Any]:
        """Change the replica count of a simulated service (1 to 10)."""
        return dict(_env().ctl.post(f"/scale/{check_service(service)}", {"replicas": replicas}))

    @mcp.tool(annotations=annotations("scale_service", Permission.MODIFICATION, "Scale a service"))
    async def scale_service(service: str, replicas: int) -> dict[str, Any]:
        """Change the replica count of a simulated service (1 to 10)."""
        return await asyncio.to_thread(_scale_service_sync, service=service, replicas=replicas)

    def _clear_fault_sync(fault: str) -> dict[str, Any]:
        """Remove the cause of a fault in the simulation (the equivalent of fixing it at the source)."""
        if fault not in _FAULTS:
            raise ValueError(f"Unknown fault {fault}")
        return dict(_env().ctl.delete(f"/faults/{fault}"))

    @mcp.tool(annotations=annotations("clear_fault", Permission.MODIFICATION, "Remove a fault's cause"))
    async def clear_fault(fault: str) -> dict[str, Any]:
        """Remove the cause of a fault in the simulation (the equivalent of fixing it at the source)."""
        return await asyncio.to_thread(_clear_fault_sync, fault=fault)
