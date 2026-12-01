"""Security Agent: suspicious traffic and authentication failures, secrets in code, static analysis and
vulnerable dependencies of the application repository.

Never shows a secret: secret findings carry only type, file, line and a masked preview.
"""

from aegisops.a2a.messages import AgentMessage, MessageType
from aegisops.agents import signals
from aegisops.agents.base import AgentContext, AgentResult
from aegisops.agents.common import Collector, interpret, signal_findings
from aegisops.orchestration.state import IncidentState


class SecurityAgent:
    name = "security"

    def __init__(self, repo: str | None = None) -> None:
        self.repo = repo

    async def run(self, state: IncidentState, ctx: AgentContext) -> AgentResult:
        col = Collector(self.name, ctx)
        events = await col.get("security_events", {"window": "15m"}, "security", "security events")
        if events:
            top = sorted((events.get("auth_failures_by_ip") or {}).items(), key=lambda x: -x[1])[:3]
            col.add(
                "security",
                "security_events",
                f"auth failures by IP (top): {top}; requests from {len(events.get('requests_by_ip') or {})} IPs",
                events,
                signals.from_security(events),
            )
        if self.repo:
            secrets_ = await col.get("secret_scan", {"repo": self.repo}, "security", "secrets")
            if secrets_ is not None:
                col.add(
                    "security",
                    "secret_scan",
                    f"{secrets_.get('count', 0)} possible secret(s) in code",
                    secrets_,
                    ["secret_in_code"] if secrets_.get("count") else [],
                )
            vulns = await col.get("dependency_vulnerabilities", {"repo": self.repo}, "security", "vulnerabilities")
            if vulns is not None:
                bad = vulns.get("vulnerable", [])
                col.add(
                    "security",
                    "dependency_vulnerabilities",
                    f"{len(bad)} vulnerable pinned dependency(ies): "
                    + ", ".join(f"{d['name']}=={d['version']}" for d in bad[:5]),
                    vulns,
                    ["vulnerable_dependency"] if bad else [],
                )
        findings = signal_findings(self.name, col.evidence)
        extra, gap = await interpret(self.name, "security engineer", state, col.evidence, ctx)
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
