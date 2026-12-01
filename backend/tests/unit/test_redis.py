import asyncio

import pytest
from redis.asyncio import Redis

from aegisops.security.rate_limit import RateLimiter
from aegisops.services.cache import Cache
from aegisops.workers.queue import JobQueue
from tests.conftest import TEST_REDIS


@pytest.fixture
async def redis():
    r = Redis.from_url(TEST_REDIS, decode_responses=True)
    try:
        await r.ping()
    except OSError:
        pytest.skip("Redis not reachable")
    await r.flushdb()
    yield r
    await r.flushdb()
    await r.aclose()


async def test_cache_computes_once(redis):
    calls = 0

    async def compute():
        nonlocal calls
        calls += 1
        return {"n": 1}

    cache = Cache(redis)
    assert await cache.get_or_set("k", 30, compute) == {"n": 1}
    assert await cache.get_or_set("k", 30, compute) == {"n": 1}
    assert calls == 1


async def test_cache_without_redis_still_works():
    async def compute():
        return 5

    assert await Cache(None).get_or_set("k", 30, compute) == 5


async def test_rate_limit(redis):
    limiter = RateLimiter(redis, limit=3, window_s=60)
    results = [(await limiter.hit("user:a"))[0] for _ in range(4)]
    assert results == [True, True, True, False]
    assert (await limiter.hit("user:b"))[0] is True


async def test_queue_delivers_acks_and_reclaims(redis):
    q = JobQueue(redis, stream="t:jobs")
    await q.setup()
    await q.setup()  # idempotent
    await q.enqueue("investigate", {"incident_id": "INC-0001"})
    jobs = await q.take("w1", block_ms=100)
    assert jobs[0][1:] == ("investigate", {"incident_id": "INC-0001"})
    assert await q.depth() == 1  # taken but not acknowledged
    await asyncio.sleep(0.05)
    reclaimed = await q.claim_stale("w2", idle_ms=10)  # w1 "crashed": w2 takes the job over
    assert [j[0] for j in reclaimed] == [jobs[0][0]]
    await q.ack(jobs[0][0])
    assert await q.depth() == 0
