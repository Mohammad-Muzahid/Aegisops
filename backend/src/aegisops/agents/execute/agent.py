"""Execution Agent: runs approved steps in order; stops at the first failure; never retries."""

from aegisops.agents.base import AgentContext, AgentResult
from aegisops.domain.enums import ApprovalStatus, IncidentStatus, StatementKind
from aegisops.domain.rules import needs_approval
from aegisops.orchestration.state import Finding, IncidentState
from aegisops.tools.gateway import ToolDenied, ToolFailed


class ExecutionAgent:
    name = "execute"

    async def run(self, state: IncidentState, ctx: AgentContext) -> AgentResult:
        plan = state.remediation_plan
        if plan is None:
            return AgentResult(updates={"execution_result": {"ok": False, "reason": "no plan"}})
        risky = any(needs_approval(s.permission) for s in plan.steps)
        if risky and state.approval_status != ApprovalStatus.APPROVED:
            return AgentResult(updates={"execution_result": {"ok": False, "reason": "plan not approved"}})
        done: list[dict[str, object]] = []
        findings: list[Finding] = []
        for step in plan.steps:
            try:
                out = await ctx.tools.call(self.name, step.action, step.params, approval_id=state.approval_id)  # type: ignore[call-arg]
            except (ToolDenied, ToolFailed) as exc:
                findings.append(
                    Finding(
                        agent=self.name,
                        kind=StatementKind.FACT,
                        confidence=1.0,
                        statement=f"Step failed, execution stopped: {step.action} {step.target}: {exc}",
                    )
                )
                return AgentResult(
                    findings=findings,
                    tool_calls=len(done) + 1,
                    updates={"execution_result": {"ok": False, "done": done, "failed": step.action, "error": str(exc)}},
                )
            done.append({"action": step.action, "target": step.target, "result": out})
            findings.append(
                Finding(
                    agent=self.name,
                    kind=StatementKind.FACT,
                    confidence=1.0,
                    statement=f"Executed {step.action} on {step.target}",
                )
            )
        return AgentResult(
            findings=findings,
            tool_calls=len(done),
            updates={"execution_result": {"ok": True, "done": done}, "status": IncidentStatus.EXECUTING},
        )
