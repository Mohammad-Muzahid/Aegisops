"""Limits every investigation respects: iterations, tool calls, wall-clock time, minimum confidence.

The graph checks these between steps; a breach stops the investigation with a recorded reason instead of
letting agents loop or spend without bound.
"""

from dataclasses import dataclass
from datetime import UTC, datetime

from aegisops.orchestration.state import IncidentState


@dataclass(frozen=True)
class Limits:
    max_iterations: int = 3  # investigate → validate rounds
    max_tool_calls: int = 60
    timeout_s: float = 600
    confidence_threshold: float = 0.7
    agent_timeout_s: float = 180  # one agent step; a slow agent is stopped and recorded, the rest continue


def breach(state: IncidentState, limits: Limits) -> str | None:
    """Why the investigation must stop now, or None."""
    if state.iterations >= limits.max_iterations:
        return f"maximum of {limits.max_iterations} investigation rounds reached"
    if state.tool_calls >= limits.max_tool_calls:
        return f"maximum of {limits.max_tool_calls} tool calls reached"
    elapsed = (datetime.now(UTC) - state.started_at).total_seconds()
    if elapsed > limits.timeout_s:
        return f"investigation took longer than {limits.timeout_s:.0f}s"
    return None
