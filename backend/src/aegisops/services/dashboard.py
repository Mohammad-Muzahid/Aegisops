"""Dashboard summary: counts the Command Centre shows. Aggregated by the database, cached for 2 seconds.

The cache keeps a busy Command Centre (many open dashboards refreshing every few seconds) from turning into
database load; two seconds is shorter than the dashboard's refresh interval.
"""

from typing import Any

from aegisops.domain.enums import ApprovalStatus
from aegisops.services.approvals import ApprovalService
from aegisops.services.cache import Cache
from aegisops.services.store import Store


class DashboardService:
    def __init__(self, store: Store, approvals: ApprovalService, cache: Cache | None = None) -> None:
        self._store = store
        self._approvals = approvals
        self._cache = cache or Cache(None)

    async def summary(self) -> dict[str, Any]:
        return dict(await self._cache.get_or_set("dashboard:summary", 2, self._compute))

    async def _compute(self) -> dict[str, Any]:
        pending = await self._approvals.find(ApprovalStatus.PENDING)  # first: closes requests that expired
        stats = await self._store.incident_stats()
        recent, _ = await self._store.list_incidents(None, 5, 0)
        active = stats["active_by_severity"]
        return {
            "incidents_total": stats["total"],
            "incidents_active": sum(active.values()),
            "critical_active": active.get("critical", 0),
            "by_status": stats["by_status"],
            "by_severity": active,
            "approvals_pending": len(pending),
            "recent": [i.model_dump(mode="json") for i in recent],
        }
