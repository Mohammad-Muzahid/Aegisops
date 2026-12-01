"""Software Engineering Agent: recent deployments and configuration changes, recent commits, changed files,
tests affected by them, CI results.

Does not: change code or deploy. Uses the MCP code-intelligence tools for impact and test impact.
"""

from datetime import UTC, datetime, timedelta
from typing import Any

from aegisops.a2a.messages import AgentMessage, MessageType
from aegisops.agents.base import AgentContext, AgentResult
from aegisops.agents.common import Collector, interpret, signal_findings
from aegisops.orchestration.state import IncidentState

RECENT = timedelta(hours=2)


def _recent(at: str | None) -> bool:
    if not at:
        return False
    try:
        when = datetime.fromisoformat(at.replace("Z", "+00:00"))
    except ValueError:
        return False
    return datetime.now(UTC) - when <= RECENT


class SoftwareEngineeringAgent:
    name = "software_engineering"

    def __init__(self, repo: str | None = None) -> None:
        self.repo = repo  # the application repository, inside the MCP roots

    async def run(self, state: IncidentState, ctx: AgentContext) -> AgentResult:
        col = Collector(self.name, ctx)
        deps = await col.get("deployments_recent", {"limit": 10}, "deployment", "deployments")
        if deps:
            recent = [d for d in deps.get("deployments", []) if _recent(d.get("at"))]
            sigs = []
            if recent:
                sigs.append("recent_deployment")
            if any(d.get("changes", {}).get("config") for d in recent):
                sigs.append("config_change")
            if any(d.get("status") == "failed" for d in recent):
                sigs.append("deployment_failed")
            col.add(
                "deployment",
                "deployments_recent",
                f"{len(recent)} deployment(s) in the last 2 h: "
                + "; ".join(
                    f"{d['service']} {d.get('version')} ({d.get('status')}) changes={list(d.get('changes', {}))}"
                    for d in recent[:5]
                ),
                {"recent": recent[:5]},
                sigs,
            )
        if self.repo:
            commits = await col.get("git_recent_commits", {"repo": self.repo, "limit": 10}, "git", "commits")
            rows: list[dict[str, Any]] = (commits or {}).get("result", []) if commits else []
            if rows:
                col.add(
                    "git",
                    "git_recent_commits",
                    "latest commits: " + "; ".join(f"{c['short']} {c['subject']}" for c in rows[:5]),
                    {"commits": rows[:10]},
                    [],
                )
                changed = await col.get(
                    "git_changed_files",
                    {"repo": self.repo, "base": f"{rows[-1]['sha']}", "head": "HEAD"},
                    "git",
                    "changed",
                )
                files = [f["file"] for f in (changed or {}).get("result", [])]
                if files:
                    impact = await col.get(
                        "test_impact", {"repo": self.repo, "changed_files": files}, "code", "test impact"
                    )
                    if impact:
                        col.add(
                            "code",
                            "test_impact",
                            f"{len(impact.get('tests', []))} test file(s) cover the changes; "
                            f"untested: {impact.get('untested_changes')}",
                            impact,
                            [],
                        )
                        targets = [t["file"] for t in impact.get("tests", [])][:10]
                        if targets:
                            run = await col.get("run_tests", {"repo": self.repo, "targets": targets}, "code", "tests")
                            if run:
                                col.add(
                                    "code",
                                    "run_tests",
                                    f"affected tests: {run.get('summary')}",
                                    run,
                                    [] if run.get("passed") else ["test_failures"],
                                )
        findings = signal_findings(self.name, col.evidence)
        extra, gap = await interpret(self.name, "software engineer responsible for releases", state, col.evidence, ctx)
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
