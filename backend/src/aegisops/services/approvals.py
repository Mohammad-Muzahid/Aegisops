"""Approval service: risky actions wait here until a person with the approver role decides.

Responsibilities:
    Create approval requests (risk computed deterministically), approve or reject them once, keep the incident
    status in step, audit every decision. The requester can never approve their own request.
    Check every step before it runs: exactly what was approved, once.
Who calls it:
    The API and, from Phase 9, the remediation step of the workflow.
Must not contain:
    Execution of the action (Phase 12 execution agent runs it only after APPROVED).
"""

import secrets
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Any

from aegisops.core.errors import ConflictError, ForbiddenError, NotFoundError
from aegisops.domain.enums import ApprovalStatus, IncidentStatus, Role, ToolPermission
from aegisops.domain.models import Actor, Approval, IncidentEvent, utcnow
from aegisops.domain.rules import action_risk, needs_approval
from aegisops.services.audit import AuditService
from aegisops.services.incidents import IncidentService
from aegisops.services.store import Store

CLOCK = Actor(id="aegisops", kind="system", roles=[Role.OPERATOR])


class ApprovalService:
    def __init__(self, store: Store, incidents: IncidentService, audit: AuditService, ttl_minutes: int = 60) -> None:
        self.ttl_minutes = ttl_minutes
        self._store = store
        self._incidents = incidents
        self._audit = audit
        self.listeners: list[Callable[[Approval], Awaitable[None]]] = []  # e.g. resume a paused investigation

    async def request(
        self,
        incident_id: str,
        actor: Actor,
        *,
        action: str,
        permission: ToolPermission,
        reason: str,
        rollback: str | None = None,
    ) -> Approval:
        if not needs_approval(permission):
            raise ConflictError(f"{permission} actions do not need approval")
        incident = await self._incidents.get(incident_id)
        approval = Approval(
            id=f"APR-{secrets.token_hex(4)}",
            incident_id=incident_id,
            action=action,
            permission=permission,
            risk=action_risk(permission, incident.severity),
            reason=reason,
            rollback=rollback,
            requested_by=actor.id,
        )
        await self._store.save_approval(approval)
        if incident.status is IncidentStatus.INVESTIGATING:
            await self._incidents.transition(
                incident_id, IncidentStatus.AWAITING_APPROVAL, actor, f"approval for {action}"
            )
        await self._store.add_event(
            IncidentEvent(
                id=0, incident_id=incident_id, type="approval_requested", actor=actor.id,
                message=f"Approval requested: {action} (risk {approval.risk})",
                data={"approval_id": approval.id},
            )
        )  # fmt: skip
        await self._audit.record(actor, "approval.request", approval.id, {"action": action, "risk": approval.risk})
        return approval

    async def get(self, approval_id: str) -> Approval:
        approval = await self._store.get_approval(approval_id)
        if not approval:
            raise NotFoundError(f"Approval {approval_id} not found")
        return approval

    async def find(self, status: ApprovalStatus | None = None, incident_id: str | None = None) -> list[Approval]:
        """Requests nobody answered in time are marked as expired here, so a list never offers one that is refused."""
        if status in (None, ApprovalStatus.PENDING):
            for a in await self._store.list_approvals(ApprovalStatus.PENDING, incident_id):
                await self._expire_if_old(a)
        return await self._store.list_approvals(status, incident_id)

    async def _expire_if_old(self, approval: Approval) -> None:
        """An old plan may no longer fit the system: the request closes and the incident can be investigated again."""
        if approval.status is not ApprovalStatus.PENDING or utcnow() - approval.requested_at <= timedelta(
            minutes=self.ttl_minutes
        ):
            return
        approval.status = ApprovalStatus.EXPIRED
        await self._store.save_approval(approval)
        await self._audit.record(CLOCK, "approval.expired", approval.id, {"after_minutes": self.ttl_minutes})
        incident = await self._incidents.get(approval.incident_id)
        if incident.status is IncidentStatus.AWAITING_APPROVAL:
            await self._incidents.transition(
                incident.id, IncidentStatus.INVESTIGATING, CLOCK, "nobody answered in time; nothing was changed"
            )

    async def use_step(self, approval_id: str, incident_id: str, tool: str, args: dict[str, Any]) -> bool:
        """May this exact step run now? True once per approved step, with the target and arguments the person saw.

        The step is marked as used before it runs, so a restart or a repeat can never run it a second time.
        """
        approval = await self._store.get_approval(approval_id)
        if not approval or approval.status is not ApprovalStatus.APPROVED or approval.incident_id != incident_id:
            return False
        used = list(approval.params.get("used", []))
        for n, step in enumerate(approval.params.get("steps", [])):
            if n not in used and step["action"] == tool and step.get("params", {}) == args:
                approval.params = {**approval.params, "used": [*used, n]}
                await self._store.save_approval(approval)
                return True
        return False

    async def decide(self, approval_id: str, actor: Actor, approve: bool, note: str | None = None) -> Approval:
        if not actor.has(Role.APPROVER):
            raise ForbiddenError("Only an approver can decide on risky actions")
        approval = await self.get(approval_id)
        await self._expire_if_old(approval)
        if approval.status is not ApprovalStatus.PENDING:
            raise ConflictError(f"Approval {approval_id} is already {approval.status}")
        if approval.requested_by == actor.id:
            raise ForbiddenError("The requester cannot approve their own action")
        approval.status = ApprovalStatus.APPROVED if approve else ApprovalStatus.REJECTED
        approval.decided_by, approval.decided_at, approval.decision_note = actor.id, utcnow(), note
        await self._store.save_approval(approval)
        incident = await self._incidents.get(approval.incident_id)
        if incident.status is IncidentStatus.AWAITING_APPROVAL:
            next_status = IncidentStatus.EXECUTING if approve else IncidentStatus.INVESTIGATING
            word = "approved" if approve else "rejected"
            await self._incidents.transition(incident.id, next_status, actor, f"{approval.action} {word}")
        await self._store.add_event(
            IncidentEvent(
                id=0, incident_id=approval.incident_id, type="approval_decided", actor=actor.id,
                message=f"{approval.action}: {approval.status}" + (f" ({note})" if note else ""),
                data={"approval_id": approval.id, "status": approval.status},
            )
        )  # fmt: skip
        await self._audit.record(actor, f"approval.{'approve' if approve else 'reject'}", approval.id, {"note": note})
        for listener in self.listeners:
            await listener(approval)
        return approval
