"""Automatic investigations: checks every service on a schedule and investigates what it finds broken.

How a check works:
    Plain measurements against fixed limits (the same as infrastructure/prometheus/alerts.yml). No AI is used, so
    a check is free however often it runs. Only a service over a limit opens an incident and starts the agents.
Guardrails:
    - Off until a person switches it on. Fixes still wait for a person's approval.
    - One open incident per service, and a quiet period after one ends, so a lasting fault does not open
      (and pay for) a new investigation at every check.
    - One check at a time across all processes (Redis lock); the schedule lives in the database.
"""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, model_validator

from aegisops.core.errors import ConflictError
from aegisops.domain.enums import IncidentStatus, Role, Severity
from aegisops.domain.models import Actor, Incident, utcnow
from aegisops.services.audit import AuditService
from aegisops.services.incidents import IncidentService
from aegisops.services.investigations import InvestigationService
from aegisops.services.store import Store
from aegisops.tools.gateway import ALLOW, McpGateway, ToolDenied, ToolFailed

log = logging.getLogger("aegisops.automation")
CONFIG, STATE = "automation", "automation_state"
AUTO = Actor(id="aegisops.auto", kind="system", roles=[Role.OPERATOR])
MIN_S, MAX_S = 10, 30 * 86400
QUIET = timedelta(minutes=30)  # after an incident ends, its service is left alone for this long
STALE = timedelta(hours=24)  # an open incident nobody touched for this long no longer blocks new ones
ENDED = {IncidentStatus.RESOLVED, IncidentStatus.FAILED, IncidentStatus.CANCELLED}
POLL_S = 2.0


class Unit(StrEnum):
    SECONDS = "seconds"
    MINUTES = "minutes"
    HOURS = "hours"
    DAYS = "days"


SECONDS = {Unit.SECONDS: 1, Unit.MINUTES: 60, Unit.HOURS: 3600, Unit.DAYS: 86400}


class AutomationConfig(BaseModel):
    enabled: bool = False
    every: int = Field(default=5, ge=1, le=MAX_S)
    unit: Unit = Unit.MINUTES

    @model_validator(mode="after")
    def _range(self) -> "AutomationConfig":
        if not MIN_S <= self.interval_s <= MAX_S:
            raise ValueError("Choose a time between 10 seconds and 30 days")
        return self

    @property
    def interval_s(self) -> int:
        return self.every * SECONDS[self.unit]


def problems(m: dict[str, Any]) -> list[tuple[Severity, str]]:
    """What is wrong with a service, worst first. Same limits as the Prometheus alert rules."""
    if not m.get("up"):
        return [(Severity.CRITICAL, "service is down")]
    found = []
    if (m.get("error_rate") or 0) > 0.05:
        found.append((Severity.HIGH, f"errors on {m['error_rate']:.0%} of requests (HTTP 5xx)"))
    used, size = m.get("db_pool_in_use"), m.get("db_pool_max")
    if used is not None and size and used / size >= 0.95:
        found.append((Severity.HIGH, f"database connection pool is full ({used:.0f} of {size:.0f})"))
    if (m.get("p95_ms") or 0) >= 1000:
        found.append((Severity.MEDIUM, f"slow responses (p95 {m['p95_ms']:.0f} ms)"))
    return found


class AutomationService:
    def __init__(
        self, store: Store, incidents: IncidentService, investigations: InvestigationService, audit: AuditService,
        server: Any, permissions: dict[str, str], redis: Any = None,
    ) -> None:  # fmt: skip
        self._store, self._incidents, self._investigations, self._audit = store, incidents, investigations, audit
        self._server, self._permissions, self._redis = server, permissions, redis
        self._local = asyncio.Lock()
        self.confirm_s = 20.0  # longer than one Prometheus scrape

    async def config(self) -> AutomationConfig:
        return AutomationConfig.model_validate(await self._store.get_setting(CONFIG) or {})

    async def view(self) -> dict[str, Any]:
        cfg, state = await self.config(), await self._store.get_setting(STATE) or {}
        last = state.get("last_run_at")
        next_at = None
        if cfg.enabled:
            due = datetime.fromisoformat(last) + timedelta(seconds=cfg.interval_s) if last else utcnow()
            next_at = max(due, utcnow()).isoformat()
        return {**cfg.model_dump(mode="json"), "last_run_at": last, "next_run_at": next_at,
                "last_result": state.get("last_result")}  # fmt: skip

    async def save(self, cfg: AutomationConfig, who: Actor) -> dict[str, Any]:
        await self._store.save_setting(CONFIG, cfg.model_dump(mode="json"), who.id)
        await self._audit.record(who, "automation.change", None, cfg.model_dump(mode="json"))
        return await self.view()

    async def run_now(self, who: Actor) -> dict[str, Any]:
        async with self._lock() as mine:
            if not mine:
                raise ConflictError("A check is already running")
            await self._audit.record(who, "automation.run", None)
            await self._check()
        return await self.view()

    async def loop(self) -> None:
        """Runs in the worker (or in the API when it has no queue). A failed check never stops the schedule."""
        while True:
            try:
                await self.tick()
            except Exception:
                log.exception("automatic check failed")
            await asyncio.sleep(POLL_S)

    async def tick(self) -> bool:
        if not await self._due():
            return False
        async with self._lock() as mine:
            if not mine or not await self._due():  # another process took this turn
                return False
            await self._check()
            return True

    async def _due(self) -> bool:
        cfg = await self.config()
        if not cfg.enabled:
            return False
        last = (await self._store.get_setting(STATE) or {}).get("last_run_at")
        return last is None or utcnow() - datetime.fromisoformat(last) >= timedelta(seconds=cfg.interval_s)

    @asynccontextmanager
    async def _lock(self) -> AsyncIterator[bool]:
        if self._redis is None:
            if self._local.locked():
                yield False
                return
            async with self._local:
                yield True
            return
        lock = self._redis.lock("aegisops:automation", timeout=120, blocking=False)
        if not await lock.acquire():
            yield False
            return
        try:
            yield True
        finally:
            if await lock.owned():
                await lock.release()

    async def _check(self) -> None:
        started = datetime.now(UTC).isoformat()
        await self._store.save_setting(
            STATE, {**(await self._store.get_setting(STATE) or {}), "last_run_at": started}, AUTO.id
        )
        result: dict[str, Any] = {"checked": 0, "problems": [], "opened": [], "error": None}
        unmeasured: list[str] = []
        faults: dict[str, list[tuple[Severity, str]]] = {}
        gateway = McpGateway(self._server, self._permissions, ALLOW)  # read-only tools, see ALLOW["automation"]
        try:
            services = (await gateway.call("automation", "service_health", {}))["services"]
            for s in services:
                metrics = await self._measure(gateway, s["name"])
                if not metrics.get("measured"):
                    unmeasured.append(s["name"])
                    continue
                result["checked"] += 1
                if found := problems(metrics):
                    faults[s["name"]] = found
            await self._handle(faults, result)
            if unmeasured:
                result["error"] = f"No measurements for {', '.join(unmeasured)}"
        except (ToolFailed, ToolDenied, KeyError) as exc:
            result["error"] = f"Could not read the measurements: {str(exc)[:300]}"
            log.warning("automatic check incomplete", extra={"error": str(exc)})
        await self._store.save_setting(STATE, {"last_run_at": started, "last_result": result}, AUTO.id)

    async def _measure(self, gateway: McpGateway, service: str) -> dict[str, Any]:
        """A service that looks down is measured again: a restart of a few seconds is not an incident."""
        args = {"service": service, "window": "2m"}
        metrics = await gateway.call("automation", "service_metrics", args)
        if metrics.get("measured") and not metrics.get("up"):
            await asyncio.sleep(self.confirm_s)
            metrics = await gateway.call("automation", "service_metrics", args)
        return metrics

    async def _handle(self, faults: dict[str, list[tuple[Severity, str]]], result: dict[str, Any]) -> None:
        """Opens one incident for all new faults of this check: one broken service often slows down the others."""
        texts = {service: "; ".join(t for _, t in found) for service, found in faults.items()}
        new = []
        for service in faults:
            covering = await self._covering(service)
            if covering is None:
                new.append(service)
                continue
            note = "quiet period" if covering.status in ENDED else "already open"
            result["problems"].append(
                {"service": service, "what": texts[service], "incident_id": covering.id, "note": note}
            )
        if not new:
            return
        order = list(Severity)  # low → critical
        new.sort(key=lambda s: (-order.index(faults[s][0][0]), -len(faults[s])))  # the worst service names it
        also = f" (also affected: {', '.join(new[1:])})" if len(new) > 1 else ""
        incident, _ = await self._incidents.create(
            AUTO, title=f"{new[0]}: {texts[new[0]]}{also}"[:200], severity=faults[new[0]][0][0], affected_services=new,
            description="Found by an automatic check. " + " ".join(f"{s}: {texts[s]}." for s in new),
        )  # fmt: skip
        await self._investigations.start(incident.id, AUTO)
        result["opened"].append(incident.id)
        for service in new:
            result["problems"].append(
                {"service": service, "what": texts[service], "incident_id": incident.id, "note": "opened"}
            )

    async def _covering(self, service: str) -> Incident | None:
        recent, _ = await self._incidents.find(limit=200)
        for i in recent:
            age = utcnow() - i.updated_at
            if service in i.affected_services and age < (QUIET if i.status in ENDED else STALE):
                return i
        return None
