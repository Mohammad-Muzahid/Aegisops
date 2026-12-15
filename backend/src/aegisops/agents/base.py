"""The contract every agent implements, and the context it receives.

An agent reads `IncidentState`, uses tools only through `ctx.tools` (permission-checked, audited) and models
only through `ctx.llm` (provider-neutral, costed), and returns an `AgentResult`. It never writes to the
database, calls a provider SDK, or changes a system directly.
"""

from dataclasses import dataclass, field
from typing import Any, Protocol

from aegisops.a2a.messages import AgentMessage, MessageBus
from aegisops.llm.router import ModelRouter
from aegisops.orchestration.guardrails import Limits
from aegisops.orchestration.state import Evidence, Finding, IncidentState


class ToolGateway(Protocol):
    async def call(self, agent: str, tool: str, args: dict[str, Any]) -> dict[str, Any]: ...


@dataclass
class AgentContext:
    tools: ToolGateway
    llm: ModelRouter
    bus: MessageBus
    limits: Limits
    knowledge: Any = None  # rag retriever (Phase 9)
    memory: Any = None  # long-term incident memory
    prior_runs: list[dict[str, Any]] = field(default_factory=list)  # work per agent in those earlier parts
    prior_calls: list[dict[str, Any]] = field(default_factory=list)  # and their tool calls
    prior_usage: dict[str, Any] = field(default_factory=dict)  # usage of earlier parts of a resumed investigation


@dataclass
class AgentResult:
    evidence: list[Evidence] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    messages: list[AgentMessage] = field(default_factory=list)
    tool_calls: int = 0
    updates: dict[str, Any] = field(default_factory=dict)  # other state fields this agent sets


class Agent(Protocol):
    name: str

    async def run(self, state: IncidentState, ctx: AgentContext) -> AgentResult: ...
