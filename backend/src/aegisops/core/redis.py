"""Redis client factory. Redis holds caches, queues and rate-limit counters only; PostgreSQL stays the system
of record, so losing Redis loses nothing that matters."""

from redis.asyncio import Redis


def make_redis(url: str) -> "Redis":
    return Redis.from_url(url, decode_responses=True, socket_timeout=5, health_check_interval=30)
