"""Tool gateway: the only way agents reach tools.

Responsibilities:
    - Least privilege: each agent may call only the tools on its allow-list.
    - Permission classes: READ_ONLY and ANALYSIS run; MODIFICATION and DESTRUCTIVE run only with an approved
      approval id. The `approved` callback checks the exact action and arguments a person saw, and lets each
      approved step run once.
    - Budget: counts calls and stops at the investigation's maximum.
    - Audit: every call (allowed or refused) is reported to `on_call`.
Tools are served by the AegisOps MCP server (in-process `call_tool`, the same tools Claude Code sees).
"""

import json
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any

from mcp.server.mcpserver import MCPServer

from aegisops.domain.enums import ToolPermission
from aegisops.observability import agent_trace, metrics

log = logging.getLogger("aegisops.tools")


class ToolDenied(Exception):
    pass


class ToolFailed(Exception):
    pass


AuditHook = Callable[[dict[str, Any]], Awaitable[None]]
ApprovalCheck = Callable[[str, str, dict[str, Any]], Awaitable[bool]]  # (approval_id, tool, args) → may run now?


class McpGateway:
    def __init__(
        self,
        server: MCPServer,
        permissions: dict[str, str],
        allow: dict[str, set[str]],
        max_calls: int = 60,
        on_call: AuditHook | None = None,
        approved: ApprovalCheck | None = None,
    ) -> None:
        self._server = server
        self._permissions = {k: ToolPermission(v) for k, v in permissions.items()}
        self._allow = allow
        self.max_calls = max_calls
        self.calls = 0
        self._on_call = on_call
        self._approved = approved
        self.history: list[dict[str, Any]] = []

    async def call(self, agent: str, tool: str, args: dict[str, Any], approval_id: str | None = None) -> dict[str, Any]:
        permission = self._permissions.get(tool)
        record: dict[str, Any] = {"agent": agent, "tool": tool, "args": args, "permission": permission}
        try:
            if permission is None:
                raise ToolDenied(f"Unknown tool {tool}")
            if tool not in self._allow.get(agent, set()):
                raise ToolDenied(f"{agent} is not allowed to use {tool}")
            changes = permission in (ToolPermission.MODIFICATION, ToolPermission.DESTRUCTIVE)
            if changes and not (approval_id and self._approved and await self._approved(approval_id, tool, args)):
                raise ToolDenied(f"{tool} changes a system and needs an approved approval")
            if self.calls >= self.max_calls:
                raise ToolDenied(f"Tool budget of {self.max_calls} calls used up")
            self.calls += 1
            start = time.perf_counter()
            with agent_trace.observe(tool, as_type="tool", input=args) as obs:
                try:
                    result = await self._server.call_tool(tool, args)
                except Exception as exc:  # a broken tool becomes evidence of a gap, never a crashed agent
                    cause = exc.__cause__ or exc
                    raise ToolFailed(f"{type(cause).__name__}: {cause}") from exc
                obs.update(metadata={"agent": agent, "permission": str(permission)})
            record["ms"] = round((time.perf_counter() - start) * 1000, 1)
            metrics.TOOL_SECONDS.labels(tool).observe(record["ms"] / 1000)
            if getattr(result, "is_error", False):
                text = result.content[0].text if result.content else "tool error"  # type: ignore[union-attr]
                raise ToolFailed(text)
            data = _payload(result)
            record["ok"] = True
            return data
        except (ToolDenied, ToolFailed) as exc:
            record["ok"], record["error"] = False, str(exc)
            raise
        finally:
            metrics.TOOL_CALLS.labels(tool, "ok" if record.get("ok") else "refused_or_failed").inc()
            self.history.append(record)
            if self._on_call:
                await self._on_call(record)


def _payload(result: Any) -> dict[str, Any]:
    structured = getattr(result, "structured_content", None)
    if isinstance(structured, dict):
        inner = structured.get("result", structured)
        return inner if isinstance(inner, dict) else {"result": inner}
    text = result.content[0].text if getattr(result, "content", None) else "{}"
    loaded = json.loads(text)
    return loaded if isinstance(loaded, dict) else {"result": loaded}


# least privilege: which tools each agent may use
ALLOW: dict[str, set[str]] = {
    "it_ops": {"service_health", "service_metrics", "logs_search", "traces_slowest", "metrics_query"},
    "database": {"db_stats", "service_metrics", "logs_search"},
    "software_engineering": {
        "deployments_recent", "git_recent_commits", "git_commit", "git_changed_files", "test_impact",
        "impact_analysis", "dependencies", "run_tests", "github_workflow_runs",
    },
    "security": {"security_events", "secret_scan", "semgrep_scan", "dependency_vulnerabilities", "logs_search"},
    "validate": {"service_health", "service_metrics", "logs_search"},
    "automation": {"service_health", "service_metrics"},
    "execute": {"restart_service", "rollback_deployment", "scale_service", "update_config", "clear_fault"},
}  # fmt: skip
