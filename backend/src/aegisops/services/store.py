"""Storage interface used by the services, and an in-memory implementation.

Purpose:
    Services depend on the `Store` protocol, not on a database. Phase 4 adds a PostgreSQL implementation
    with the same methods; tests and the first phases use `MemoryStore`.
Must not contain:
    Business rules (they live in the services and domain/rules.py).
"""

import asyncio
from typing import Any, Protocol

from aegisops.domain.enums import ApprovalStatus, IncidentStatus
from aegisops.domain.models import Approval, AuditEntry, Incident, IncidentEvent


class Store(Protocol):
    async def get_setting(self, key: str) -> dict[str, Any] | None: ...
    async def save_setting(self, key: str, value: dict[str, Any], by: str) -> None: ...
    async def next_incident_id(self) -> str: ...
    async def save_incident(self, incident: Incident) -> None: ...
    async def get_incident(self, incident_id: str) -> Incident | None: ...
    async def list_incidents(
        self, status: IncidentStatus | None, limit: int, offset: int
    ) -> tuple[list[Incident], int]: ...
    async def find_by_idempotency_key(self, key: str) -> Incident | None: ...
    async def remember_idempotency_key(self, key: str, incident_id: str) -> None: ...
    async def add_event(self, event: IncidentEvent) -> IncidentEvent: ...
    async def list_events(self, incident_id: str) -> list[IncidentEvent]: ...
    async def save_approval(self, approval: Approval) -> None: ...
    async def get_approval(self, approval_id: str) -> Approval | None: ...
    async def list_approvals(self, status: ApprovalStatus | None, incident_id: str | None) -> list[Approval]: ...
    async def append_audit(self, entry: AuditEntry) -> AuditEntry: ...
    async def incident_stats(self) -> dict[str, Any]: ...
    async def save_investigation(self, incident_id: str, snapshot: dict[str, Any]) -> None: ...
    async def get_investigation(self, incident_id: str) -> dict[str, Any] | None: ...
    async def list_investigations(self, limit: int) -> list[dict[str, Any]]: ...
    async def save_evaluation(self, run: dict[str, Any], results: list[dict[str, Any]]) -> None: ...
    async def list_evaluations(self, limit: int) -> list[dict[str, Any]]: ...
    async def get_evaluation(self, run_id: str) -> dict[str, Any] | None: ...
    async def list_audit(self, limit: int, offset: int) -> tuple[list[AuditEntry], int]: ...


class MemoryStore:
    """Process-local store for tests and early phases. Lost when the process stops."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._incidents: dict[str, Incident] = {}
        self._events: list[IncidentEvent] = []
        self._approvals: dict[str, Approval] = {}
        self._audit: list[AuditEntry] = []
        self._idem: dict[str, str] = {}
        self._seq = 0
        self._investigations: dict[str, dict[str, Any]] = {}
        self._evaluations: dict[str, dict[str, Any]] = {}
        self._settings: dict[str, dict[str, Any]] = {}

    async def get_setting(self, key: str) -> dict[str, Any] | None:
        return dict(self._settings[key]) if key in self._settings else None

    async def save_setting(self, key: str, value: dict[str, Any], by: str) -> None:
        self._settings[key] = dict(value)

    async def next_incident_id(self) -> str:
        async with self._lock:
            self._seq += 1
            return f"INC-{self._seq:04d}"

    async def save_incident(self, incident: Incident) -> None:
        self._incidents[incident.id] = incident.model_copy(deep=True)

    async def get_incident(self, incident_id: str) -> Incident | None:
        found = self._incidents.get(incident_id)
        return found.model_copy(deep=True) if found else None

    async def list_incidents(
        self, status: IncidentStatus | None, limit: int, offset: int
    ) -> tuple[list[Incident], int]:
        rows = [i for i in self._incidents.values() if status is None or i.status == status]
        rows.sort(key=lambda i: i.created_at, reverse=True)
        return [i.model_copy(deep=True) for i in rows[offset : offset + limit]], len(rows)

    async def find_by_idempotency_key(self, key: str) -> Incident | None:
        incident_id = self._idem.get(key)
        return await self.get_incident(incident_id) if incident_id else None

    async def remember_idempotency_key(self, key: str, incident_id: str) -> None:
        self._idem[key] = incident_id

    async def add_event(self, event: IncidentEvent) -> IncidentEvent:
        async with self._lock:
            stored = event.model_copy(update={"id": len(self._events) + 1})
            self._events.append(stored)
            return stored

    async def list_events(self, incident_id: str) -> list[IncidentEvent]:
        return [e for e in self._events if e.incident_id == incident_id]

    async def save_approval(self, approval: Approval) -> None:
        self._approvals[approval.id] = approval.model_copy(deep=True)

    async def get_approval(self, approval_id: str) -> Approval | None:
        found = self._approvals.get(approval_id)
        return found.model_copy(deep=True) if found else None

    async def list_approvals(self, status: ApprovalStatus | None, incident_id: str | None) -> list[Approval]:
        return [
            a.model_copy(deep=True)
            for a in self._approvals.values()
            if (status is None or a.status == status) and (incident_id is None or a.incident_id == incident_id)
        ]

    async def append_audit(self, entry: AuditEntry) -> AuditEntry:
        async with self._lock:
            stored = entry.model_copy(update={"id": len(self._audit) + 1})
            self._audit.append(stored)
            return stored

    async def list_audit(self, limit: int, offset: int) -> tuple[list[AuditEntry], int]:
        rows = list(reversed(self._audit))
        return rows[offset : offset + limit], len(rows)

    async def save_investigation(self, incident_id: str, snapshot: dict[str, Any]) -> None:
        self._investigations[incident_id] = snapshot

    async def get_investigation(self, incident_id: str) -> dict[str, Any] | None:
        return self._investigations.get(incident_id)

    async def list_investigations(self, limit: int) -> list[dict[str, Any]]:
        rows = [{"incident_id": k, **v} for k, v in self._investigations.items()]
        return list(reversed(rows))[:limit]

    async def save_evaluation(self, run: dict[str, Any], results: list[dict[str, Any]]) -> None:
        self._evaluations[run["id"]] = {**run, "results": results}

    async def list_evaluations(self, limit: int) -> list[dict[str, Any]]:
        rows = sorted(self._evaluations.values(), key=lambda r: r["started_at"], reverse=True)
        return [{k: v for k, v in r.items() if k != "results"} for r in rows[:limit]]

    async def get_evaluation(self, run_id: str) -> dict[str, Any] | None:
        return self._evaluations.get(run_id)

    async def incident_stats(self) -> dict[str, Any]:
        rows = list(self._incidents.values())
        by_status: dict[str, int] = {}
        by_sev_active: dict[str, int] = {}
        for i in rows:
            by_status[i.status.value] = by_status.get(i.status.value, 0) + 1
            if i.status.value not in ("resolved", "cancelled", "failed"):
                by_sev_active[i.severity.value] = by_sev_active.get(i.severity.value, 0) + 1
        return {"total": len(rows), "by_status": by_status, "active_by_severity": by_sev_active}
