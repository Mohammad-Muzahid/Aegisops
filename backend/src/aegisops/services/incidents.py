"""Incident service: create, read, list and move incidents through their life cycle.

Responsibilities:
    Deterministic severity when none is given, allowed status changes only, a timeline event and an
    audit entry for every change, idempotent creation, and "resolved" only after a successful validation.
Who calls it:
    The API (api/v1/incidents.py) and, from Phase 5, the orchestration layer.
Must not contain:
    HTTP objects or LLM calls.
"""

from typing import Any

from aegisops.core.errors import ConflictError, NotFoundError
from aegisops.domain.enums import IncidentStatus, Severity
from aegisops.domain.models import Actor, Incident, IncidentEvent, utcnow
from aegisops.domain.rules import TERMINAL, can_transition, classify_severity
from aegisops.services.audit import AuditService
from aegisops.services.store import Store


class IncidentService:
    def __init__(self, store: Store, audit: AuditService) -> None:
        self._store = store
        self._audit = audit

    async def create(
        self,
        actor: Actor,
        *,
        title: str,
        description: str,
        severity: Severity | None = None,
        affected_services: list[str] | None = None,
        idempotency_key: str | None = None,
    ) -> tuple[Incident, bool]:
        """Returns (incident, created). A repeated idempotency key returns the first incident."""
        if idempotency_key:
            existing = await self._store.find_by_idempotency_key(f"{actor.id}:{idempotency_key}")
            if existing:
                return existing, False
        incident = Incident(
            id=await self._store.next_incident_id(),
            title=title,
            description=description,
            severity=severity or classify_severity(f"{title} {description}"),
            affected_services=sorted(set(affected_services or [])),
            created_by=actor.id,
        )
        await self._store.save_incident(incident)
        if idempotency_key:
            await self._store.remember_idempotency_key(f"{actor.id}:{idempotency_key}", incident.id)
        await self._event(incident.id, "created", f"Incident created: {title}", actor, {"severity": incident.severity})
        await self._audit.record(actor, "incident.create", incident.id, {"severity": incident.severity})
        return incident, True

    async def get(self, incident_id: str) -> Incident:
        incident = await self._store.get_incident(incident_id)
        if not incident:
            raise NotFoundError(f"Incident {incident_id} not found")
        return incident

    async def find(
        self, status: IncidentStatus | None = None, limit: int = 50, offset: int = 0
    ) -> tuple[list[Incident], int]:
        return await self._store.list_incidents(status, limit, offset)

    async def events(self, incident_id: str) -> list[IncidentEvent]:
        await self.get(incident_id)
        return await self._store.list_events(incident_id)

    async def transition(
        self,
        incident_id: str,
        new: IncidentStatus,
        actor: Actor,
        reason: str,
        data: dict[str, Any] | None = None,
    ) -> Incident:
        incident = await self.get(incident_id)
        if new is IncidentStatus.RESOLVED and not (data or {}).get("validation_passed"):
            raise ConflictError("An incident is resolved only after a successful validation")
        if not can_transition(incident.status, new):
            raise ConflictError(f"Cannot change {incident_id} from {incident.status} to {new}")
        old = incident.status
        incident.status = new
        incident.updated_at = utcnow()
        if new is IncidentStatus.RESOLVED:
            incident.resolved_at = incident.updated_at
        await self._store.save_incident(incident)
        await self._event(
            incident_id,
            "status_changed",
            f"{old} → {new}: {reason}",
            actor,
            {"from": old, "to": new, **(data or {})},
        )
        await self._audit.record(actor, "incident.status", incident_id, {"from": old, "to": new, "reason": reason})
        return incident

    async def cancel(self, incident_id: str, actor: Actor, reason: str) -> Incident:
        incident = await self.get(incident_id)
        if incident.status in TERMINAL:
            raise ConflictError(f"Incident {incident_id} is already {incident.status}")
        return await self.transition(incident_id, IncidentStatus.CANCELLED, actor, reason)

    async def add_note(self, incident_id: str, actor: Actor, message: str) -> IncidentEvent:
        await self.get(incident_id)
        return await self._event(incident_id, "note", message, actor, {})

    async def _event(
        self, incident_id: str, type_: str, message: str, actor: Actor, data: dict[str, Any]
    ) -> IncidentEvent:
        return await self._store.add_event(
            IncidentEvent(id=0, incident_id=incident_id, type=type_, message=message, actor=actor.id, data=data)
        )
