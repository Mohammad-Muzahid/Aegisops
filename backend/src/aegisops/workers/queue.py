"""Durable job queue on Redis Streams with a consumer group.

Each job is acknowledged only after it finishes, so a crashed worker's jobs are picked up again
(`claim_stale`). Jobs carry an idempotency id; the job handler must be safe to run twice.
"""

import json
from typing import Any

from redis.asyncio import Redis
from redis.exceptions import ResponseError


class JobQueue:
    def __init__(self, redis: "Redis", stream: str = "aegisops:jobs", group: str = "workers") -> None:
        self._redis, self.stream, self.group = redis, stream, group

    async def setup(self) -> None:
        try:
            await self._redis.xgroup_create(self.stream, self.group, id="0", mkstream=True)
        except ResponseError as exc:
            if "BUSYGROUP" not in str(exc):
                raise

    async def enqueue(self, kind: str, payload: dict[str, Any]) -> str:
        return str(await self._redis.xadd(self.stream, {"kind": kind, "payload": json.dumps(payload)}, maxlen=10_000))

    async def take(self, consumer: str, count: int = 1, block_ms: int = 1000) -> list[tuple[str, str, dict[str, Any]]]:
        rows: Any = await self._redis.xreadgroup(self.group, consumer, {self.stream: ">"}, count=count, block=block_ms)
        return [(jid, f["kind"], json.loads(f["payload"])) for _, items in rows or [] for jid, f in items]

    async def ack(self, job_id: str) -> None:
        await self._redis.xack(self.stream, self.group, job_id)

    async def claim_stale(self, consumer: str, idle_ms: int = 60_000) -> list[tuple[str, str, dict[str, Any]]]:
        """Jobs another worker took but did not finish within `idle_ms`."""
        claimed: Any = await self._redis.xautoclaim(self.stream, self.group, consumer, idle_ms, "0-0", count=10)
        return [(jid, f["kind"], json.loads(f["payload"])) for jid, f in claimed[1]]

    async def depth(self) -> int:
        """Jobs waiting or in progress (for monitoring)."""
        info: Any = await self._redis.xpending(self.stream, self.group)
        lag: Any = await self._redis.xinfo_groups(self.stream)
        waiting = next((int(g.get("lag") or 0) for g in lag if g["name"] == self.group), 0)
        return int(info["pending"]) + waiting
