"""PostgreSQL implementation of the `Store` protocol (services/store.py).

Same behaviour as MemoryStore, so every API test runs against both. Incident ids come from a database
sequence; idempotency keys are a unique column, so two concurrent requests cannot both create an incident.
"""

import secrets
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from aegisops.database.models import (
    AgentMessageRow,
    AgentRunRow,
    ApprovalRow,
    AuditLogRow,
    EvaluationResultRow,
    EvaluationRow,
    EvidenceRow,
    FindingRow,
    IncidentEventRow,
    IncidentRow,
    InvestigationRow,
    RemediationPlanRow,
    SettingRow,
    incident_seq,
)
from aegisops.domain.enums import ApprovalStatus, IncidentStatus
from aegisops.domain.models import Approval, AuditEntry, Incident, IncidentEvent

_INCIDENT_FIELDS = set(Incident.model_fields)
_APPROVAL_FIELDS = set(Approval.model_fields)


class PgStore:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def get_setting(self, key: str) -> dict[str, Any] | None:
        async with self._sessions() as s:
            row = await s.get(SettingRow, key)
            return dict(row.value) if row else None

    async def save_setting(self, key: str, value: dict[str, Any], by: str) -> None:
        new = {"value": value, "updated_by": by, "updated_at": datetime.now(UTC)}
        async with self._sessions.begin() as s:
            q = insert(SettingRow).values(key=key, **new)
            await s.execute(q.on_conflict_do_update(index_elements=[SettingRow.key], set_=new))

    async def next_incident_id(self) -> str:
        async with self._sessions() as s:
            n = await s.scalar(incident_seq.next_value())
            return f"INC-{int(n or 0):04d}"

    async def save_incident(self, incident: Incident) -> None:
        async with self._sessions.begin() as s:
            row = await s.get(IncidentRow, incident.id)
            data = incident.model_dump()
            if row is None:
                s.add(IncidentRow(**data))
            else:
                for k, v in data.items():
                    setattr(row, k, v)

    async def get_incident(self, incident_id: str) -> Incident | None:
        async with self._sessions() as s:
            row = await s.get(IncidentRow, incident_id)
            return _incident(row) if row else None

    async def list_incidents(
        self, status: IncidentStatus | None, limit: int, offset: int
    ) -> tuple[list[Incident], int]:
        async with self._sessions() as s:
            q = select(IncidentRow)
            if status:
                q = q.where(IncidentRow.status == status.value)
            total = await s.scalar(select(func.count()).select_from(q.subquery())) or 0
            rows = (await s.scalars(q.order_by(IncidentRow.created_at.desc()).limit(limit).offset(offset))).all()
            return [_incident(r) for r in rows], total

    async def incident_stats(self) -> dict[str, Any]:
        """Counts by status and active counts by severity, computed by the database (GROUP BY)."""
        async with self._sessions() as s:
            rows = (
                await s.execute(
                    select(IncidentRow.status, IncidentRow.severity, func.count()).group_by(
                        IncidentRow.status, IncidentRow.severity
                    )
                )
            ).all()
        by_status: dict[str, int] = {}
        active: dict[str, int] = {}
        for status, severity, n in rows:
            by_status[status] = by_status.get(status, 0) + n
            if status not in ("resolved", "cancelled", "failed"):
                active[severity] = active.get(severity, 0) + n
        return {"total": sum(by_status.values()), "by_status": by_status, "active_by_severity": active}

    async def find_by_idempotency_key(self, key: str) -> Incident | None:
        async with self._sessions() as s:
            row = await s.scalar(select(IncidentRow).where(IncidentRow.idempotency_key == key))
            return _incident(row) if row else None

    async def remember_idempotency_key(self, key: str, incident_id: str) -> None:
        async with self._sessions.begin() as s:
            row = await s.get(IncidentRow, incident_id)
            if row:
                row.idempotency_key = key

    async def add_event(self, event: IncidentEvent) -> IncidentEvent:
        async with self._sessions.begin() as s:
            row = IncidentEventRow(**event.model_dump(exclude={"id"}))
            s.add(row)
            await s.flush()
            return event.model_copy(update={"id": row.id})

    async def list_events(self, incident_id: str) -> list[IncidentEvent]:
        async with self._sessions() as s:
            q = (
                select(IncidentEventRow)
                .where(IncidentEventRow.incident_id == incident_id)
                .order_by(IncidentEventRow.id)
            )
            return [IncidentEvent.model_validate(r, from_attributes=True) for r in (await s.scalars(q)).all()]

    async def save_approval(self, approval: Approval) -> None:
        async with self._sessions.begin() as s:
            row = await s.get(ApprovalRow, approval.id)
            data = approval.model_dump()
            if row is None:
                s.add(ApprovalRow(**data))
            else:
                for k, v in data.items():
                    setattr(row, k, v)

    async def get_approval(self, approval_id: str) -> Approval | None:
        async with self._sessions() as s:
            row = await s.get(ApprovalRow, approval_id)
            return _approval(row) if row else None

    async def list_approvals(self, status: ApprovalStatus | None, incident_id: str | None) -> list[Approval]:
        async with self._sessions() as s:
            q = select(ApprovalRow).order_by(ApprovalRow.requested_at)
            if status:
                q = q.where(ApprovalRow.status == status.value)
            if incident_id:
                q = q.where(ApprovalRow.incident_id == incident_id)
            return [_approval(r) for r in (await s.scalars(q)).all()]

    async def append_audit(self, entry: AuditEntry) -> AuditEntry:
        async with self._sessions.begin() as s:
            row = AuditLogRow(**entry.model_dump(exclude={"id"}))
            s.add(row)
            await s.flush()
            return entry.model_copy(update={"id": row.id})

    async def list_audit(self, limit: int, offset: int) -> tuple[list[AuditEntry], int]:
        async with self._sessions() as s:
            total = await s.scalar(select(func.count()).select_from(AuditLogRow)) or 0
            q = select(AuditLogRow).order_by(AuditLogRow.id.desc()).limit(limit).offset(offset)
            rows = (await s.scalars(q)).all()
            return [AuditEntry.model_validate(r, from_attributes=True) for r in rows], total

    async def save_investigation(self, incident_id: str, snapshot: dict[str, Any]) -> None:
        """Snapshot plus the normalised rows (evidence, findings, messages, agent runs, plan) for reporting."""
        now = datetime.now(UTC)
        state = snapshot.get("state", {})
        async with self._sessions.begin() as s:
            row = await s.get(InvestigationRow, incident_id)
            fields = {
                "status": snapshot.get("status", "running"),
                "progress": {**snapshot.get("progress", {}), "_thread": snapshot.get("thread")},
                "report": snapshot.get("report"),
                "state": state,
                "usage": {
                    **snapshot.get("usage", {}),
                    "agent_runs": snapshot.get("agent_runs", []),
                    "tool_calls": snapshot.get("tool_calls", []),
                },
                "updated_at": now,
            }
            if row is None:
                s.add(InvestigationRow(incident_id=incident_id, **fields))
            else:
                for k, v in fields.items():
                    setattr(row, k, v)
            if snapshot.get("status") not in ("awaiting_approval", "finished", "error"):
                return  # while running only the snapshot changes; the normalised rows are written at each stop
            for table in (EvidenceRow, FindingRow, AgentMessageRow, AgentRunRow, RemediationPlanRow):
                await s.execute(delete(table).where(table.incident_id == incident_id))
            for e in state.get("evidence", []):
                s.add(
                    EvidenceRow(
                        id=e["id"],
                        incident_id=incident_id,
                        source=e["source"],
                        tool=e["tool"],
                        summary=e["summary"],
                        data={"data": e.get("data", {}), "signals": e.get("signals", []), "live": e.get("live", True)},
                        at=datetime.fromisoformat(e["at"]),
                    )
                )
            for i, f in enumerate(state.get("agent_findings", [])):
                s.add(
                    FindingRow(
                        id=f"F-{incident_id}-{i}",
                        incident_id=incident_id,
                        agent=f["agent"],
                        kind=f["kind"],
                        statement=f["statement"],
                        confidence=f["confidence"],
                        evidence_ids=f.get("evidence_ids", []),
                        at=now,
                    )
                )
            for m in state.get("messages", []):
                s.add(
                    AgentMessageRow(
                        incident_id=incident_id,
                        task_id=m["task_id"],
                        sender=m["sender"],
                        recipient=m["recipient"],
                        message_type=m["message_type"],
                        payload=m.get("payload", {}),
                        evidence=m.get("evidence", []),
                        confidence=m.get("confidence"),
                        at=datetime.fromisoformat(m["timestamp"]),
                    )
                )
            for r in snapshot.get("agent_runs", []):
                s.add(
                    AgentRunRow(
                        id=f"R-{secrets.token_hex(6)}",
                        incident_id=incident_id,
                        agent=r.get("agent", "unknown"),
                        status=r.get("status", "ok"),
                        model=r.get("model"),
                        started_at=now,
                        finished_at=now,
                        tool_calls=r.get("tool_calls", 0),
                        tokens_in=r.get("tokens_in", 0),
                        tokens_out=r.get("tokens_out", 0),
                        cost_usd=r.get("cost_usd") or 0,
                        latency_ms=r.get("latency_ms", 0),
                        error=r.get("error"),
                    )
                )
            if state.get("remediation_plan"):
                plan = state["remediation_plan"]
                s.add(
                    RemediationPlanRow(
                        id=f"P-{incident_id}", incident_id=incident_id, plan=plan, risk=plan.get("risk", "low"), at=now
                    )
                )

    async def get_investigation(self, incident_id: str) -> dict[str, Any] | None:
        async with self._sessions() as s:
            row = await s.get(InvestigationRow, incident_id)
            if row is None:
                return None
            progress = dict(row.progress)
            thread = progress.pop("_thread", None)
            usage = dict(row.usage)
            agent_runs, tool_calls = usage.pop("agent_runs", []), usage.pop("tool_calls", [])
            return {
                "status": row.status,
                "progress": progress,
                "thread": thread,
                "report": row.report,
                "state": row.state,
                "usage": usage,
                "agent_runs": agent_runs,
                "tool_calls": tool_calls,
                "updated_at": row.updated_at.isoformat(),
            }

    async def list_investigations(self, limit: int) -> list[dict[str, Any]]:
        async with self._sessions() as s:
            rows = (
                await s.scalars(select(InvestigationRow).order_by(InvestigationRow.updated_at.desc()).limit(limit))
            ).all()
            return [
                {
                    "incident_id": r.incident_id,
                    "status": r.status,
                    "usage": r.usage,
                    "report": r.report,
                    "agent_runs": r.usage.get("agent_runs", []),
                    "updated_at": r.updated_at.isoformat(),
                }
                for r in rows
            ]

    async def save_evaluation(self, run: dict[str, Any], results: list[dict[str, Any]]) -> None:
        async with self._sessions.begin() as s:
            s.add(
                EvaluationRow(
                    id=run["id"],
                    name=run["name"],
                    model=run["model"],
                    prompt_version=run["prompt_version"],
                    agent_version=run["agent_version"],
                    started_at=datetime.fromisoformat(run["started_at"]),
                    finished_at=datetime.now(UTC),
                    summary={**run["summary"], "_mode": run.get("mode")},
                )
            )
            await s.flush()
            for r in results:
                s.add(
                    EvaluationResultRow(
                        evaluation_id=run["id"],
                        scenario=r["scenario"],
                        expected_root_cause=r["expected_root_cause"],
                        predicted_root_cause=r["predicted_root_cause"],
                        passed=r["passed"],
                        scores={**r["scores"], "_details": r.get("details", {})},
                    )
                )

    async def list_evaluations(self, limit: int) -> list[dict[str, Any]]:
        async with self._sessions() as s:
            rows = (await s.scalars(select(EvaluationRow).order_by(EvaluationRow.started_at.desc()).limit(limit))).all()
            return [_evaluation(r) for r in rows]

    async def get_evaluation(self, run_id: str) -> dict[str, Any] | None:
        async with self._sessions() as s:
            row = await s.get(EvaluationRow, run_id)
            if row is None:
                return None
            results = (
                await s.scalars(
                    select(EvaluationResultRow)
                    .where(EvaluationResultRow.evaluation_id == run_id)
                    .order_by(EvaluationResultRow.id)
                )
            ).all()
            return {
                **_evaluation(row),
                "results": [
                    {
                        "scenario": r.scenario,
                        "expected_root_cause": r.expected_root_cause,
                        "predicted_root_cause": r.predicted_root_cause,
                        "passed": r.passed,
                        "scores": {k: v for k, v in r.scores.items() if not k.startswith("_")},
                    }
                    for r in results
                ],
            }


def _evaluation(r: EvaluationRow) -> dict[str, Any]:
    summary = dict(r.summary)
    mode = summary.pop("_mode", None)
    return {
        "id": r.id,
        "name": r.name,
        "model": r.model,
        "prompt_version": r.prompt_version,
        "agent_version": r.agent_version,
        "mode": mode,
        "started_at": r.started_at.isoformat(),
        "summary": summary,
    }


def _incident(row: IncidentRow) -> Incident:
    return Incident.model_validate({k: getattr(row, k) for k in _INCIDENT_FIELDS})


def _approval(row: ApprovalRow) -> Approval:
    return Approval.model_validate({k: getattr(row, k) for k in _APPROVAL_FIELDS})
