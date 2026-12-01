"""Text embeddings for long-term memory and runbook search.

Ollama `nomic-embed-text` (768 dimensions) locally; a deterministic hashing embedder for tests and CI.
"""

import hashlib
import math
from typing import Protocol

import httpx

DIM = 768


class Embedder(Protocol):
    async def embed(self, texts: list[str]) -> list[list[float]]: ...


class OllamaEmbedder:
    def __init__(self, url: str, model: str = "nomic-embed-text", client: httpx.AsyncClient | None = None) -> None:
        self._url, self._model = url.rstrip("/"), model
        self._client = client or httpx.AsyncClient(timeout=120)

    async def embed(self, texts: list[str]) -> list[list[float]]:
        r = await self._client.post(f"{self._url}/api/embed", json={"model": self._model, "input": texts})
        r.raise_for_status()
        vectors: list[list[float]] = r.json()["embeddings"]
        return vectors


class HashEmbedder:
    """Bag-of-words hashed into 768 buckets, L2-normalised. Similar wording → similar vectors; no model needed."""

    async def embed(self, texts: list[str]) -> list[list[float]]:
        out = []
        for text in texts:
            v = [0.0] * DIM
            for word in text.lower().split():
                h = int(hashlib.blake2b(word.strip(".,:;()").encode(), digest_size=8).hexdigest(), 16)
                v[h % DIM] += 1.0
            norm = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / norm for x in v])
        return out
