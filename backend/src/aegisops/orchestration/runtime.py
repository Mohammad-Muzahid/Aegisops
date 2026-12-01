"""Runtime wiring: agents, tool gateway, model router, knowledge, memory and the compiled graph.

Built once at start-up (main.py) and used by the investigation service. Tests build their own with fakes.
"""

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph.state import CompiledStateGraph

from aegisops.agents.base import Agent
from aegisops.agents.database.agent import DatabaseAgent
from aegisops.agents.execute.agent import ExecutionAgent
from aegisops.agents.it_ops.agent import ItOpsAgent
from aegisops.agents.rca.agent import RcaAgent
from aegisops.agents.remediation.agent import RemediationAgent
from aegisops.agents.reporting.agent import ReportingAgent
from aegisops.agents.security.agent import SecurityAgent
from aegisops.agents.software_engineering.agent import SoftwareEngineeringAgent
from aegisops.agents.supervisor.agent import SupervisorAgent
from aegisops.agents.validation.agent import ValidationAgent
from aegisops.core.config import Settings
from aegisops.memory.embeddings import Embedder, HashEmbedder, OllamaEmbedder
from aegisops.orchestration.graph import build_graph
from aegisops.orchestration.guardrails import Limits

AGENT_NAMES = {"supervisor", "it_ops", "software_engineering", "security", "database", "rca", "remediation",
               "execute", "validate", "report"}  # fmt: skip


def limits(settings: Settings) -> Limits:
    return Limits(max_iterations=settings.max_rounds, max_tool_calls=settings.max_tool_calls,
                  timeout_s=settings.investigation_timeout_s, confidence_threshold=settings.confidence_threshold)  # fmt: skip


def embedder(settings: Settings) -> Embedder:
    if settings.embedder.startswith("ollama:"):
        return OllamaEmbedder(settings.ollama_url, settings.embedder.split(":", 1)[1])
    return HashEmbedder()


def agents(settings: Settings, repo_root: Path) -> dict[str, Agent]:
    repo = (
        str((repo_root / settings.app_repo).resolve())
        if settings.app_repo and (repo_root / settings.app_repo).exists()
        else None
    )
    return {
        "supervisor": SupervisorAgent(), "it_ops": ItOpsAgent(), "database": DatabaseAgent(),
        "software_engineering": SoftwareEngineeringAgent(repo), "security": SecurityAgent(repo),
        "rca": RcaAgent(), "remediation": RemediationAgent(), "execute": ExecutionAgent(),
        "validate": ValidationAgent(settings.validation_settle_s, attempts=6 if settings.validation_settle_s else 1, interval_s=15 if settings.validation_settle_s else 0), "report": ReportingAgent(),
    }  # fmt: skip


@dataclass
class Runtime:
    graph: CompiledStateGraph[Any, Any, Any, Any]
    limits: Limits
    knowledge: Any
    memory: Any
    mcp_server: Any
    permissions: dict[str, str]


def mcp_server(repo_root: Path) -> tuple[Any, dict[str, str]]:
    """The AegisOps MCP server, in-process, allowed to read this repository and the simulated app repo."""
    os.environ.setdefault("AEGISOPS_MCP_ROOTS", f'["{repo_root}"]')
    from aegisops_mcp.core.permissions import REGISTRY  # noqa: PLC0415
    from aegisops_mcp.server import mcp  # noqa: PLC0415

    return mcp, {k: v.value for k, v in REGISTRY.items()}


def build_runtime(settings: Settings, repo_root: Path, checkpointer: BaseCheckpointSaver[str] | None,
                  knowledge: Any, memory: Any) -> Runtime:  # fmt: skip
    lim = limits(settings)
    server, permissions = mcp_server(repo_root)
    graph = build_graph(agents(settings, repo_root), lim, checkpointer)
    return Runtime(graph, lim, knowledge, memory, server, permissions)
