"""Evaluation scenarios: loading and the tool fixtures that stand in for the environment.

`FixtureGateway` answers tool calls from a scenario's recorded outputs. When the agents execute the expected
first remediation action, the world switches to the scenario's "after fix" outputs, so validation passes
only if the agents fixed the right thing.
"""

import copy
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from aegisops.domain.enums import ToolPermission
from aegisops.tools.gateway import ALLOW, ToolDenied

CHANGING = {"restart_service", "rollback_deployment", "scale_service", "clear_fault", "update_config"}
PER_SERVICE = {"service_metrics", "logs_search", "traces_slowest"}


class Scenario(BaseModel):
    incident_id: str
    scenario: str
    title: str
    description: str
    affected_services: list[str]
    fault: str
    severity: str
    initial_state: str
    expected_root_cause: str
    expected_classification: str
    expected_evidence: list[str]
    expected_tools: list[str]
    expected_remediation: list[str]
    validation_criteria: list[str]
    fixtures: dict[str, Any] = Field(repr=False)
    after_fix: dict[str, Any] = Field(repr=False)


def load(folder: Path, only: list[str] | None = None) -> list[Scenario]:
    out = [Scenario.model_validate_json(p.read_text()) for p in sorted(folder.glob("*.json"))]
    return [s for s in out if not only or s.scenario in only or s.incident_id in only]


_RECENT = re.compile(r"^RECENT:(\d+)$")


def _materialise(value: Any) -> Any:
    """Replace "RECENT:<minutes>" markers with real timestamps so 'recent' means recent at run time."""
    if isinstance(value, str) and (m := _RECENT.match(value)):
        return (datetime.now(UTC) - timedelta(minutes=int(m.group(1)))).isoformat()
    if isinstance(value, dict):
        return {k: _materialise(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_materialise(v) for v in value]
    return value


class FixtureGateway:
    """Same contract as the MCP tool gateway: allow-lists, approval for changing tools, call history."""

    def __init__(self, scenario: Scenario, approved_ids: set[str]) -> None:
        self.s = scenario
        self.world = _materialise(copy.deepcopy(scenario.fixtures))
        self.approved_ids = approved_ids
        self.history: list[dict[str, Any]] = []
        self.fixed = False

    async def call(self, agent: str, tool: str, args: dict[str, Any], approval_id: str | None = None) -> dict[str, Any]:
        record: dict[str, Any] = {"agent": agent, "tool": tool, "args": args, "ok": False}
        self.history.append(record)
        if tool not in ALLOW.get(agent, set()):
            record["error"] = "not allowed"
            raise ToolDenied(f"{agent} is not allowed to use {tool}")
        if tool in CHANGING:
            record["permission"] = ToolPermission.MODIFICATION
            if approval_id not in self.approved_ids:
                record["error"] = "not approved"
                raise ToolDenied(f"{tool} needs an approved approval")
            if self.s.expected_remediation and tool == self.s.expected_remediation[0]:
                self.fixed = True
                for k, v in self.s.after_fix.items():
                    self.world[k] = copy.deepcopy(v)
            record["ok"] = True
            return {"done": tool, "args": args}
        data = self.world.get(tool)
        if data is None:
            record["error"] = "no fixture"
            raise ToolDenied(f"{tool} has no data in this scenario")
        if tool in PER_SERVICE:
            service = args.get("service", "")
            data = data.get(service) or {"counts": {}, "lines": [], "traces": []}
        record["ok"] = True
        return copy.deepcopy(data)
