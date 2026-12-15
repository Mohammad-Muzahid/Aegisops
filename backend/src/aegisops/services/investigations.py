"""Investigation service: runs the LangGraph workflow for an incident and keeps everything in step.

Responsibilities:
    - start an investigation (incident → investigating) and run it in the background, at most N at a time,
      through the Redis job queue when configured (survives restarts) or in-process tasks otherwise;
    - stream progress per graph step and save a snapshot after each step;
    - when the graph pauses for approval, create the approval request (with the exact steps and tools) and
      resume the graph only when a person decides;
    - sync the incident: root cause, confidence, status (resolved only after validation);
    - audit every tool call as the agent that made it; record usage (tokens, cost) per agent;
    - remember resolved incidents in long-term memory.
Must not contain: agent reasoning (agents/) or HTTP code (api/).
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

import httpx
from langgraph.types import Command

from aegisops.a2a.messages import MessageBus
from aegisops.agents.base import AgentContext
from aegisops.core.errors import ConflictError
from aegisops.domain.enums import ApprovalStatus, IncidentStatus, Role, ToolPermission
from aegisops.domain.models import Actor, Approval, Incident
from aegisops.llm.router import ModelRouter
from aegisops.observability import agent_trace, metrics
from aegisops.orchestration.runtime import AGENT_NAMES, Runtime
from aegisops.orchestration.state import IncidentState
from aegisops.services.approvals import ApprovalService
from aegisops.services.audit import AuditService
from aegisops.services.incidents import IncidentService
from aegisops.services.store import Store
from aegisops.tools.gateway import ALLOW, McpGateway
from aegisops.workers.queue import JobQueue

log = logging.getLogger("aegisops.investigations")
SYSTEM = Actor(id="aegisops", kind="system", roles=[Role.ADMIN])
REMEDIATION = Actor(id="agent.remediation", kind="agent", roles=[Role.OPERATOR])
GRAPH = {
    "nodes": ["supervisor", "it_ops", "software_engineering", "security", "database", "rca", "remediation",
              "approval", "execute", "validate", "report"],
    "edges": [["supervisor", a] for a in ("it_ops", "software_engineering", "security", "database")]
    + [[a, "rca"] for a in ("it_ops", "software_engineering", "security", "database")]
    + [["rca", "remediation"], ["remediation", "approval"], ["remediation", "execute"], ["remediation", "report"],
       ["approval", "execute"], ["approval", "report"], ["execute", "validate"], ["validate", "report"],
       ["validate", "supervisor"]],
}  # fmt: skip


class InvestigationService:
    def __init__(
        self,
        store: Store,
        incidents: IncidentService,
        approvals: ApprovalService,
        audit: AuditService,
        runtime: Runtime,
        router_factory: Callable[[], Awaitable[ModelRouter]],
        max_concurrent: int = 4,
        queue: JobQueue | None = None,
    ) -> None:
        self._store, self._incidents, self._approvals, self._audit = store, incidents, approvals, audit
        self._rt, self._router_factory, self._queue = runtime, router_factory, queue
        self._slots = asyncio.Semaphore(max_concurrent)
        self._tasks: set[asyncio.Task[None]] = set()
        approvals.listeners.append(self._on_decision)

    # ------------------------------------------------------------------ public
    async def start(self, incident_id: str, actor: Actor) -> dict[str, Any]:
        incident = await self._incidents.get(incident_id)
        if incident.status in (IncidentStatus.RESOLVED, IncidentStatus.CANCELLED):
            raise ConflictError(f"{incident_id} is {incident.status}")
        current = await self._store.get_investigation(incident_id)
        if current and current["status"] in ("queued", "running"):
            raise ConflictError(f"{incident_id} is already being investigated")
        if incident.status in (IncidentStatus.OPEN, IncidentStatus.FAILED):
            await self._incidents.transition(incident_id, IncidentStatus.INVESTIGATING, actor, "investigation started")
        # one workflow thread per investigation: a re-investigation starts clean instead of adding to old state
        thread = f"{incident_id}:{datetime.now(UTC).strftime('%Y%m%d%H%M%S%f')}"
        await self._store.save_investigation(
            incident_id, {"status": "queued", "progress": {}, "report": None, "state": {}, "thread": thread}
        )
        await self._audit.record(actor, "investigation.start", incident_id)
        await self._submit({"incident_id": incident_id, "resume": None})
        return {"incident_id": incident_id, "status": "queued"}

    async def get(self, incident_id: str) -> dict[str, Any] | None:
        await self._incidents.get(incident_id)
        return await self._store.get_investigation(incident_id)

    async def recent(self, limit: int) -> list[dict[str, Any]]:
        rows = await self._store.list_investigations(limit)
        waiting = {a.incident_id for a in await self._store.list_approvals(ApprovalStatus.PENDING, None)}
        for r in rows:
            if r["status"] == "awaiting_approval" and r["incident_id"] not in waiting:
                r["status"] = "expired"  # nobody answered in time; nothing was changed
        keep = ("incident_id", "status", "usage", "agent_runs", "updated_at")
        return [{k: r.get(k) for k in keep} | {"outcome": (r.get("report") or {}).get("outcome")} for r in rows]

    async def wait_idle(self) -> None:
        """Waits for in-process investigations to finish (tests, shutdown)."""
        while self._tasks:
            await asyncio.gather(*list(self._tasks), return_exceptions=True)

    async def consume(self, consumer: str = "api") -> None:
        """Worker loop over the Redis job queue (started by the app when Redis is configured)."""
        if self._queue is None:
            raise RuntimeError("consume() needs the Redis job queue")
        await self._queue.setup()
        while True:
            jobs = await self._queue.claim_stale(consumer, idle_ms=15 * 60_000) + await self._queue.take(
                consumer, count=1, block_ms=2000
            )
            metrics.QUEUE_DEPTH.set(await self._queue.depth())
            for job_id, kind, payload in jobs:
                if kind == "investigation":
                    self._spawn(payload, job_id)

    # ------------------------------------------------------------------ running
    async def _submit(self, payload: dict[str, Any]) -> None:
        if self._queue is not None:
            await self._queue.enqueue("investigation", payload)
        else:
            self._spawn(payload, None)

    def _spawn(self, payload: dict[str, Any], job_id: str | None) -> None:
        task = asyncio.create_task(self._guarded(payload, job_id))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _guarded(self, payload: dict[str, Any], job_id: str | None) -> None:
        async with self._slots:
            try:
                await self._run(payload["incident_id"], payload.get("resume"))
            except Exception as exc:
                log.exception("investigation crashed", extra={"incident": payload["incident_id"]})
                await self._store.save_investigation(payload["incident_id"], {
                    "status": "error", "progress": {}, "report": None, "state": {}, "error": f"{type(exc).__name__}: {exc}"})  # fmt: skip
                metrics.INVESTIGATIONS.labels("error").inc()
            finally:
                if job_id and self._queue is not None:
                    await self._queue.ack(job_id)

    def _context(self, router: ModelRouter, incident_id: str) -> AgentContext:
        async def on_call(record: dict[str, Any]) -> None:
            await self._audit.record(Actor(id=f"agent.{record['agent']}", kind="agent"), "tool.call", incident_id,
                                     {"tool": record["tool"], "ok": record.get("ok"), "permission": str(record.get("permission")),
                                      "error": record.get("error"), "ms": record.get("ms")})  # fmt: skip

        async def approved(approval_id: str, tool: str, args: dict[str, Any]) -> bool:
            return await self._approvals.use_step(approval_id, incident_id, tool, args)

        gateway = McpGateway(
            self._rt.mcp_server, self._rt.permissions, ALLOW, self._rt.limits.max_tool_calls, on_call, approved
        )
        return AgentContext(tools=gateway, llm=router, bus=MessageBus(AGENT_NAMES), limits=self._rt.limits,
                            knowledge=self._rt.knowledge, memory=self._rt.memory)  # fmt: skip

    async def _run(self, incident_id: str, resume: dict[str, Any] | None) -> None:
        incident = await self._incidents.get(incident_id)
        router = await self._router_factory()
        ctx = self._context(router, incident_id)
        snapshot = await self._store.get_investigation(incident_id) or {}
        thread = snapshot.get("thread") or incident_id
        config: Any = {"configurable": {"thread_id": thread, "ctx": ctx}}
        progress: dict[str, Any] = dict(snapshot.get("progress") or {})
        ctx.prior_usage = dict(snapshot.get("usage") or {})  # a resumed run adds to the first part
        ctx.prior_runs = list(snapshot.get("agent_runs") or [])
        ctx.prior_calls = list(snapshot.get("tool_calls") or [])
        start: Any = Command(resume=resume) if resume else IncidentState(
            incident_id=incident_id, description=f"{incident.title}. {incident.description}",
            severity=incident.severity, affected_services=incident.affected_services)  # fmt: skip
        await self._save(incident_id, "running", progress, ctx, router, thread=thread)
        with agent_trace.observe(
            "investigation", as_type="chain", input={"incident": incident_id, "resume": resume}
        ) as trace:
            async for chunk in self._rt.graph.astream(start, config, stream_mode="updates"):
                for node in chunk:
                    if node != "__interrupt__":
                        progress[node] = {"status": "done", "at": datetime.now(UTC).isoformat()}
                await self._save(incident_id, "running", progress, ctx, router, config, thread)
            state = await self._rt.graph.aget_state(config)
            trace.update(output={"next": list(state.next)})
        if "approval" in state.next:
            progress["approval"] = {"status": "waiting", "at": datetime.now(UTC).isoformat()}
            approval = await self._request_approval(incident, state.values)
            await self._rt.graph.aupdate_state(config, {"approval_id": approval.id})
            await self._save(incident_id, "awaiting_approval", progress, ctx, router, config, thread)
            return
        await self._finish(incident, state.values)
        await self._save(incident_id, "finished", progress, ctx, router, config, thread)

    async def _request_approval(self, incident: Incident, values: dict[str, Any]) -> Approval:
        plan = values["remediation_plan"]
        steps = plan.steps
        if incident.status is not IncidentStatus.INVESTIGATING:
            await self._incidents.transition(incident.id, IncidentStatus.INVESTIGATING, SYSTEM, "investigation round")
        approval = await self._approvals.request(
            incident.id, REMEDIATION,
            action="; ".join(f"{s.action} {s.target}" for s in steps),
            permission=ToolPermission.MODIFICATION,
            reason=plan.rationale, rollback=plan.rollback,
        )  # fmt: skip
        approval.params = {
            "steps": [s.model_dump(mode="json") for s in steps],
            "tools": sorted({s.action for s in steps}),
        }
        await self._store.save_approval(approval)
        return approval

    async def _on_decision(self, approval: Approval) -> None:
        snapshot = await self._store.get_investigation(approval.incident_id)
        if not snapshot or snapshot["status"] != "awaiting_approval":
            return
        if snapshot.get("state", {}).get("approval_id") != approval.id:
            return
        await self._submit({"incident_id": approval.incident_id, "resume": {
            "approved": approval.status is ApprovalStatus.APPROVED, "by": approval.decided_by, "note": approval.decision_note}})  # fmt: skip

    async def _finish(self, incident: Incident, values: dict[str, Any]) -> None:
        report = values.get("report") or {}
        top = (values.get("root_cause_candidates") or [None])[0]
        current = await self._incidents.get(incident.id)
        if top is not None:
            current.root_cause, current.confidence = top.cause, top.confidence
            await self._store.save_incident(current)
        target = IncidentStatus(report.get("status", IncidentStatus.INVESTIGATING))
        passed = bool((values.get("validation_result") or {}).get("passed"))
        path = {
            IncidentStatus.RESOLVED: [IncidentStatus.EXECUTING, IncidentStatus.VALIDATING, IncidentStatus.RESOLVED],
            IncidentStatus.FAILED: [IncidentStatus.VALIDATING, IncidentStatus.FAILED],
        }.get(target, [])
        for step in path:
            now = await self._incidents.get(incident.id)
            if now.status is step:
                continue
            try:
                await self._incidents.transition(incident.id, step, SYSTEM, report.get("outcome", "investigation finished"),
                                                 {"validation_passed": passed})  # fmt: skip
            except ConflictError:
                continue
        await self._audit.record(SYSTEM, "investigation.finish", incident.id,
                                 {"outcome": report.get("outcome"), "root_cause": top.cause if top else None})  # fmt: skip
        metrics.INVESTIGATIONS.labels(str(target)).inc()
        if passed and top is not None and self._rt.memory is not None:
            plan = values.get("remediation_plan")
            try:
                await self._rt.memory.remember(incident.id, f"{incident.title}. {incident.description}", top.cause,
                                               plan.rationale if plan else "")  # fmt: skip
            except httpx.HTTPError as exc:  # no embedding model: the incident is resolved, just not remembered
                log.warning("incident not remembered", extra={"error": type(exc).__name__})

    async def _save(self, incident_id: str, status: str, progress: dict[str, Any], ctx: AgentContext,
                    router: ModelRouter, config: Any = None, thread: str | None = None) -> None:  # fmt: skip
        state: dict[str, Any] = {}
        if config is not None:
            snap = await self._rt.graph.aget_state(config)
            state = IncidentState.model_validate(snap.values).model_dump(mode="json") if snap.values else {}
        per_agent: dict[str, dict[str, Any]] = {}
        for r in router.records:
            a = per_agent.setdefault(r.agent, {"agent": r.agent, "status": "ok", "tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0,
                                               "latency_ms": 0.0, "model": r.usage.model, "tool_calls": 0})  # fmt: skip
            a["tokens_in"] += r.usage.tokens_in
            a["tokens_out"] += r.usage.tokens_out
            a["cost_usd"] += r.usage.cost_usd or 0
            a["latency_ms"] += r.usage.latency_ms
            if r.error:
                a["status"], a["error"] = "error", r.error
        gateway: Any = ctx.tools
        for call in getattr(gateway, "history", []):
            per_agent.setdefault(call["agent"], {"agent": call["agent"], "status": "ok", "tool_calls": 0})
            per_agent[call["agent"]]["tool_calls"] = per_agent[call["agent"]].get("tool_calls", 0) + 1
        await self._store.save_investigation(incident_id, {
            "status": status, "progress": progress, "report": state.get("report"), "state": state, "thread": thread,
            "usage": _add_usage(ctx.prior_usage, router.totals()), "agent_runs": _add_runs(ctx.prior_runs, per_agent),
            "tool_calls": ctx.prior_calls + [{k: v for k, v in c.items() if k != "args"} | {"args": c.get("args")} for c in getattr(gateway, "history", [])],
        })  # fmt: skip


def _add_runs(before: list[dict[str, Any]], now: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Work per agent over the whole investigation, also when it was paused for approval and resumed."""
    out = {r["agent"]: dict(r) for r in before}
    for name, run in now.items():
        old = out.get(name, {})
        merged = {**old, **run}
        for k in ("tokens_in", "tokens_out", "cost_usd", "latency_ms", "tool_calls"):
            if k in old or k in run:
                merged[k] = (old.get(k) or 0) + (run.get(k) or 0)
        if "error" in (old.get("status"), run.get("status")):
            merged["status"] = "error"
        out[name] = merged
    return list(out.values())


def _add_usage(before: dict[str, Any], now: dict[str, Any]) -> dict[str, Any]:
    if not before:
        return now
    out = dict(now)
    for k in ("calls", "errors", "tokens_in", "tokens_out"):
        out[k] = int(before.get(k, 0)) + int(now.get(k, 0))
    out["cost_usd"] = round(float(before.get("cost_usd", 0)) + float(now.get("cost_usd", 0)), 6)
    out["cost_complete"] = bool(before.get("cost_complete", True)) and bool(now.get("cost_complete", True))
    out["models"] = sorted(set(before.get("models", [])) | set(now.get("models", [])))
    return out
