"""Checkpointing: LangGraph saves the state after every step, so an investigation survives a restart and
can pause for human approval and resume later. PostgreSQL when configured, in memory otherwise.

The serializer only revives the AegisOps state types listed here (an allow-list), so a tampered checkpoint
cannot instantiate arbitrary classes.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

from aegisops.domain import enums
from aegisops.orchestration import state

STATE_TYPES: list[type] = [
    state.Evidence, state.Finding, state.RootCauseCandidate, state.RemediationStep, state.RemediationPlan,
    state.AuditItem, state.IncidentState, enums.StatementKind, enums.IncidentStatus, enums.ApprovalStatus,
    enums.RiskLevel, enums.Severity, enums.ToolPermission,
]  # fmt: skip


def serializer() -> JsonPlusSerializer:
    return JsonPlusSerializer(allowed_msgpack_modules=STATE_TYPES)


@asynccontextmanager
async def checkpointer(database_url: str | None) -> AsyncIterator[BaseCheckpointSaver[str]]:
    if not database_url:
        yield InMemorySaver(serde=serializer())
        return
    url = database_url.replace("postgresql+asyncpg://", "postgresql://")
    async with AsyncPostgresSaver.from_conn_string(url, serde=serializer()) as saver:
        await saver.setup()  # creates its own tables once
        yield saver
