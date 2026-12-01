"""IT Operations Agent: service health, metrics, logs and traces of the affected services.

Evidence collection and signal detection are deterministic; the model only interprets the result.
Does not: read code or Git, or change anything.
"""

from aegisops.a2a.messages import AgentMessage, MessageType
from aegisops.agents import signals
from aegisops.agents.base import AgentContext, AgentResult
from aegisops.agents.common import Collector, interpret, signal_findings
from aegisops.orchestration.state import IncidentState


class ItOpsAgent:
    name = "it_ops"

    async def run(self, state: IncidentState, ctx: AgentContext) -> AgentResult:
        col = Collector(self.name, ctx)
        health = await col.get("service_health", {}, "metrics", "service health")
        services = state.affected_services or []
        if health:
            down = [s["name"] for s in health.get("services", []) if not s.get("up")]
            col.add(
                "metrics",
                "service_health",
                f"{len(health.get('services', []))} services checked; down: {down or 'none'}",
                health,
                ["service_down"] if down else [],
            )
            if not services:  # no service named: look at the unhealthy ones, else all
                services = down or [s["name"] for s in health.get("services", [])][:4]
        for service in services[:4]:
            m = await col.get("service_metrics", {"service": service, "window": "15m"}, "metrics", "metrics")
            if m:
                col.add(
                    "metrics",
                    "service_metrics",
                    f"{service}: error rate {m.get('error_rate')}, p95 {m.get('p95_ms')} ms, cpu {m.get('cpu')}, "
                    f"memory {m.get('memory')}, db pool {m.get('db_pool_in_use')}/{m.get('db_pool_max')}",
                    m,
                    signals.from_metrics(m),
                )
            logs = await col.get(
                "logs_search", {"service": service, "level": "warning", "window": "5m", "limit": 200}, "logs", "logs"
            )
            if logs:
                counts = signals.from_logs(logs.get("lines", []))
                sample = [ln["msg"] for ln in logs.get("lines", [])[:5]]
                col.add(
                    "logs",
                    "logs_search",
                    f"{service}: {logs.get('counts', {})} warning/error lines; patterns {counts}",
                    {"counts": logs.get("counts", {}), "patterns": counts, "sample": sample},
                    sorted(counts),
                )
            traces = await col.get(
                "traces_slowest", {"service": service, "window": "15m", "limit": 10}, "traces", "traces"
            )
            if traces and traces.get("traces"):
                sigs, share = signals.from_traces(traces["traces"])
                col.add(
                    "traces", "traces_slowest", f"{service}: slow-trace time by service {share}", {"share": share}, sigs
                )
        findings = signal_findings(self.name, col.evidence)
        extra, gap = await interpret(self.name, "IT operations engineer", state, col.evidence, ctx)
        msg = ctx.bus.send(
            AgentMessage(
                sender=self.name,
                recipient="supervisor",
                message_type=MessageType.FINDING,
                payload={"signals": sorted({s for e in col.evidence for s in e.signals}), "note": gap},
                evidence=[e.id for e in col.evidence],
            )
        )
        return AgentResult(evidence=col.evidence, findings=findings + extra, messages=[msg], tool_calls=col.calls)
