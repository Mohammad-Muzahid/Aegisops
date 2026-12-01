"""JSON cache on Redis with a time-to-live. Used for expensive read-only lookups (dashboard summary, tool
results that do not change within seconds). A Redis failure falls back to computing the value."""

import contextlib
import json
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from redis.asyncio import Redis
from redis.exceptions import RedisError

log = logging.getLogger("aegisops.cache")


class Cache:
    def __init__(self, redis: "Redis | None", prefix: str = "aegisops:cache:") -> None:
        self._redis = redis
        self._prefix = prefix

    async def get_or_set(self, key: str, ttl_s: int, compute: Callable[[], Awaitable[Any]]) -> Any:
        if self._redis is None:
            return await compute()
        full = self._prefix + key
        try:
            hit = await self._redis.get(full)
            if hit is not None:
                return json.loads(hit)
        except RedisError as exc:
            log.warning("cache read failed", extra={"error": str(exc)})
            return await compute()
        value = await compute()
        try:
            await self._redis.set(full, json.dumps(value, default=str), ex=ttl_s)
        except RedisError as exc:
            log.warning("cache write failed", extra={"error": str(exc)})
        return value

    async def invalidate(self, key: str) -> None:
        if self._redis is not None:
            with contextlib.suppress(RedisError):
                await self._redis.delete(self._prefix + key)
