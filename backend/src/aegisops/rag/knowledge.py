"""Runbook retrieval (RAG) with citations.

Markdown runbooks are split at `##` headings, embedded, and stored in PostgreSQL (pgvector) or memory. A
search returns chunks with their source file and heading, so agents can cite them and the RCA can tell
retrieved knowledge apart from live system evidence.
"""

import asyncio
import math
import re
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from aegisops.database.models import RunbookChunkRow
from aegisops.memory.embeddings import Embedder


@dataclass
class Chunk:
    title: str  # runbook title
    section: str
    source: str  # file name
    text: str
    score: float = 0.0

    @property
    def citation(self) -> str:
        return f"{self.source} § {self.section}"


def split_markdown(path: Path) -> list[Chunk]:
    text = path.read_text()
    title = next((ln[2:].strip() for ln in text.splitlines() if ln.startswith("# ")), path.stem)
    parts = re.split(r"^## ", text, flags=re.M)
    chunks = []
    for part in parts[1:]:
        heading, _, body = part.partition("\n")
        if body.strip():
            chunks.append(
                Chunk(
                    title=title,
                    section=heading.strip(),
                    source=path.name,
                    text=f"{title} — {heading.strip()}\n{body.strip()}",
                )
            )
    return chunks


def load_folder(folder: Path) -> list[Chunk]:
    return [c for p in sorted(folder.glob("*.md")) for c in split_markdown(p)]


def _cos(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


class MemoryKnowledge:
    def __init__(self, embedder: Embedder) -> None:
        self._embedder = embedder
        self._chunks: list[tuple[Chunk, list[float]]] = []

    async def ingest(self, folder: Path) -> int:
        chunks = await asyncio.to_thread(load_folder, folder)
        vectors = await self._embedder.embed([c.text for c in chunks]) if chunks else []
        self._chunks = list(zip(chunks, vectors, strict=True))
        return len(chunks)

    async def search(self, query: str, k: int = 4) -> list[Chunk]:
        [q] = await self._embedder.embed([query])
        scored = sorted(((_cos(q, v), c) for c, v in self._chunks), key=lambda x: -x[0])[:k]
        return [Chunk(c.title, c.section, c.source, c.text, round(s, 3)) for s, c in scored]


class PgKnowledge:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], embedder: Embedder) -> None:
        self._sessions, self._embedder = sessions, embedder

    async def ingest(self, folder: Path) -> int:
        chunks = await asyncio.to_thread(load_folder, folder)
        vectors = await self._embedder.embed([c.text for c in chunks]) if chunks else []
        async with self._sessions.begin() as s:
            await s.execute(delete(RunbookChunkRow))
            for c, v in zip(chunks, vectors, strict=True):
                s.add(
                    RunbookChunkRow(
                        title=c.title, source=c.source, chunk=c.text, embedding=v, meta={"section": c.section}
                    )
                )
        return len(chunks)

    async def search(self, query: str, k: int = 4) -> list[Chunk]:
        [q] = await self._embedder.embed([query])
        async with self._sessions() as s:
            distance = RunbookChunkRow.embedding.cosine_distance(q)
            rows = (await s.execute(select(RunbookChunkRow, distance).order_by(distance).limit(k))).all()
        return [Chunk(r.title, r.meta.get("section", ""), r.source, r.chunk, round(1 - float(d), 3)) for r, d in rows]
