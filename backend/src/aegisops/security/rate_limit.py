"""Fixed-window rate limiter on Redis (INCR + EXPIRE). Without Redis it allows everything and says so in the
log once; a deployment must configure Redis."""

import logging
import time

from redis.asyncio import Redis
from redis.exceptions import RedisError

log = logging.getLogger("aegisops.ratelimit")


class RateLimiter:
    def __init__(self, redis: "Redis | None", limit: int, window_s: int = 60) -> None:
        self._redis, self.limit, self.window_s = redis, limit, window_s
        self._warned = False

    async def hit(self, key: str) -> tuple[bool, int]:
        """Counts one request for `key`. Returns (allowed, remaining)."""
        if self._redis is None:
            if not self._warned:
                log.warning("rate limiting disabled: no Redis configured")
                self._warned = True
            return True, self.limit
        window = int(time.time() // self.window_s)
        full = f"aegisops:rl:{key}:{window}"
        try:
            async with self._redis.pipeline(transaction=True) as pipe:
                pipe.incr(full)
                pipe.expire(full, self.window_s + 1)
                count, _ = await pipe.execute()
        except RedisError as exc:
            log.warning("rate limiter unavailable, allowing request", extra={"error": str(exc)})
            return True, self.limit
        return int(count) <= self.limit, max(0, self.limit - int(count))
