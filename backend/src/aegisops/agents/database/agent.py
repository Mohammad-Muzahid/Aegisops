"""Database Agent: connections, waiting clients, slow queries, locks, database errors in logs.

Read-only: it never writes to a database. Does not: decide the root cause on its own.
"""

from aegisops.a2a.messages import AgentMessage, MessageType
from aegisops.agents import signals
from aegisops.agents.base import AgentContext, AgentResult
from aegisops.agents.common import Collector, interpret, signal_findings
from aegisops.orchestration.state import IncidentState


class DatabaseAgent:
    name = "database"

    async def run(self, state: IncidentState, ctx: AgentContext) -> AgentResult:
        col = Collector(self.name, ctx)
        stats = await col.get("db_stats", {}, "database", "database statistics")
        if stats:
            col.add(
                "database",
                "db_stats",
                f"connections {stats.get('connections')}/{stats.get('max_connections')}, "
                f"held open in transactions {stats.get('idle_in_transaction')}, "
                f"application pools {stats.get('app_pools')}, "
                f"slow queries {len(stats.get('slow_queries') or [])}, lock waits {stats.get('locks_waiting')}",
                stats,
                signals.from_db(stats),
            )
        logs = await col.get(
            "logs_search", {"service": "postgres", "level": "warning", "window": "15m", "limit": 100}, "logs", "db logs"
        )
        if logs:
            counts = signals.from_logs(logs.get("lines", []))
            col.add("logs", "logs_search", f"database log patterns {counts}", {"patterns": counts}, sorted(counts))
        findings = signal_findings(self.name, col.evidence)
        extra, gap = await interpret(self.name, "database reliability engineer", state, col.evidence, ctx)
        msg = ctx.bus.send(
            AgentMessage(
                sender=self.name,
                recipient="supervisor",
                message_type=MessageType.FINDING,
                payload={"note": gap},
                evidence=[e.id for e in col.evidence],
            )
        )
        return AgentResult(evidence=col.evidence, findings=findings + extra, messages=[msg], tool_calls=col.calls)
