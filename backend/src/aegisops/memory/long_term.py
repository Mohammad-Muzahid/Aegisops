"""Long-term memory: resolved incidents with their root cause and resolution, searchable by similarity.

Purpose: when a new incident looks like an old one, agents see what the cause and fix were last time —
labelled as historical knowledge, never as live evidence. Stored in PostgreSQL (pgvector); an in-memory
version serves tests and runs without a database.
"""

import math
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from aegisops.database.models import IncidentMemoryRow
from aegisops.memory.embeddings import Embedder


@dataclass
class PastIncident:
    incident_id: str
    summary: str
    root_cause: str
    resolution: str
    similarity: float


def _cos(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


class MemoryLongTerm:
    def __init__(self, embedder: Embedder) -> None:
        self._embedder = embedder
        self._rows: list[tuple[PastIncident, list[float]]] = []

    async def remember(self, incident_id: str, summary: str, root_cause: str, resolution: str) -> None:
        [vec] = await self._embedder.embed([summary])
        self._rows = [r for r in self._rows if r[0].incident_id != incident_id]
        self._rows.append((PastIncident(incident_id, summary, root_cause, resolution, 1.0), vec))

    async def similar(self, text: str, k: int = 3, min_similarity: float = 0.5) -> list[PastIncident]:
        [q] = await self._embedder.embed([text])
        scored = [(_cos(q, v), p) for p, v in self._rows]
        scored.sort(key=lambda x: -x[0])
        return [PastIncident(p.incident_id, p.summary, p.root_cause, p.resolution, round(s, 3))
                for s, p in scored[:k] if s >= min_similarity]  # fmt: skip


class PgLongTermMemory:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], embedder: Embedder) -> None:
        self._sessions, self._embedder = sessions, embedder

    async def remember(self, incident_id: str, summary: str, root_cause: str, resolution: str) -> None:
        [vec] = await self._embedder.embed([summary])
        async with self._sessions.begin() as s:
            row = await s.get(IncidentMemoryRow, incident_id)
            if row is None:
                s.add(IncidentMemoryRow(incident_id=incident_id, summary=summary, root_cause=root_cause,
                                        resolution=resolution, embedding=vec))  # fmt: skip
            else:
                row.summary, row.root_cause, row.resolution, row.embedding = summary, root_cause, resolution, vec

    async def similar(self, text: str, k: int = 3, min_similarity: float = 0.5) -> list[PastIncident]:
        [q] = await self._embedder.embed([text])
        async with self._sessions() as s:
            distance = IncidentMemoryRow.embedding.cosine_distance(q)
            rows = (await s.execute(select(IncidentMemoryRow, distance).order_by(distance).limit(k))).all()
        return [PastIncident(r.incident_id, r.summary, r.root_cause, r.resolution, round(1 - float(d), 3))
                for r, d in rows if 1 - float(d) >= min_similarity]  # fmt: skip
