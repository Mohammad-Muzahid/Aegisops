"""FastAPI application factory.

Purpose:
    Build the app: settings, logging, services, middleware, error handlers and routers.
    Run with `make api` (uvicorn aegisops.main:app).
Must not contain:
    Endpoints with logic (api/), agent reasoning (agents/), SQL (database/).
How to modify:
    New service: construct it here and expose it through api/deps.py.
    New router: add it in api/v1/__init__.py.
"""

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Response
from langgraph.checkpoint.base import BaseCheckpointSaver

from aegisops import __version__
from aegisops.api import errors, middleware
from aegisops.api.v1 import router as v1
from aegisops.core.config import Settings, get_settings
from aegisops.core.logging import setup_logging
from aegisops.core.redis import make_redis
from aegisops.database.session import make_engine, make_sessions
from aegisops.database.store import PgStore
from aegisops.llm.router import ModelRouter, build_router
from aegisops.memory.long_term import MemoryLongTerm, PgLongTermMemory
from aegisops.observability import agent_trace, tracing
from aegisops.observability import metrics as obs_metrics
from aegisops.orchestration.checkpoints import checkpointer
from aegisops.orchestration.runtime import Runtime, build_runtime, embedder
from aegisops.rag.knowledge import MemoryKnowledge, PgKnowledge
from aegisops.security.rate_limit import RateLimiter
from aegisops.security.users import MemoryUsers, PgUsers
from aegisops.services.approvals import ApprovalService
from aegisops.services.audit import AuditService
from aegisops.services.cache import Cache
from aegisops.services.dashboard import DashboardService
from aegisops.services.incidents import IncidentService
from aegisops.services.investigations import InvestigationService
from aegisops.services.store import MemoryStore, Store
from aegisops.workers.queue import JobQueue

REPO_ROOT = Path(__file__).resolve().parents[3]


class _MemoryLimiter:
    """Per-process sign-in limiter used when Redis is not configured (single process only)."""

    def __init__(self, limit: int, window_s: int = 60) -> None:
        self.limit, self.window_s = limit, window_s
        self._hits: dict[str, list[float]] = {}

    async def hit(self, key: str) -> tuple[bool, int]:
        import time  # noqa: PLC0415

        now = time.monotonic()
        recent = [t for t in self._hits.get(key, []) if now - t < self.window_s] + [now]
        self._hits[key] = recent
        return len(recent) <= self.limit, max(0, self.limit - len(recent))


def _runtime_factory(
    settings: Settings, engine: Any
) -> Callable[[BaseCheckpointSaver[str] | None], Awaitable[Runtime]]:
    """Builds the agent runtime at start-up: embeddings, runbook knowledge, long-term memory, graph."""

    async def default_runtime(saver: BaseCheckpointSaver[str] | None) -> Runtime:
        emb = embedder(settings)
        sessions = make_sessions(engine) if engine is not None else None
        knowledge: Any = PgKnowledge(sessions, emb) if sessions else MemoryKnowledge(emb)
        memory: Any = PgLongTermMemory(sessions, emb) if sessions else MemoryLongTerm(emb)
        folder = REPO_ROOT / settings.runbooks_dir
        try:
            log.info("runbooks indexed", extra={"chunks": await knowledge.ingest(folder)})
        except Exception as exc:  # the platform still runs without runbooks (e.g. embedding model not pulled)
            log.warning("runbook indexing failed", extra={"error": str(exc)})
        return build_runtime(settings, REPO_ROOT, saver, knowledge, memory)

    return default_runtime


def create_app(
    settings: Settings | None = None,
    store: Store | None = None,
    runtime_factory: Callable[[BaseCheckpointSaver[str] | None], Awaitable[Runtime]] | None = None,
    router_factory: Callable[[], ModelRouter] | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    setup_logging(settings.log_level, settings.log_json)
    url = settings.database_url.get_secret_value() if settings.database_url else None

    engine = make_engine(url) if url and not store else None
    redis = make_redis(settings.redis_url) if settings.redis_url else None
    default_runtime = _runtime_factory(settings, engine)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with AsyncExitStack() as stack:
            saver = await stack.enter_async_context(checkpointer(url if engine is not None else None))
            runtime = await (runtime_factory or default_runtime)(saver)
            queue = JobQueue(redis) if redis is not None else None
            app.state.investigations = InvestigationService(
                app.state.store, app.state.incidents, app.state.approvals, app.state.audit, runtime,
                router_factory or (lambda: build_router(settings)), settings.max_concurrent_investigations, queue,
            )  # fmt: skip
            run_here = queue is not None and (settings.run_worker_in_api or getattr(app.state, "is_worker", False))
            consumer = asyncio.create_task(app.state.investigations.consume()) if run_here else None
            yield
            if consumer is not None:
                consumer.cancel()
            await app.state.investigations.wait_idle()
        agent_trace.flush()
        if engine is not None:
            await engine.dispose()
        if redis is not None:
            await redis.aclose()

    app = FastAPI(title="AegisOps AI", version=__version__, lifespan=lifespan)
    app.state.settings = settings
    app.state.redis = redis

    # PostgreSQL when AEGISOPS_DATABASE_URL is set; otherwise an in-memory store (tests, quick demos)
    store = store or (PgStore(make_sessions(engine)) if engine is not None else MemoryStore())
    app.state.store = store
    app.state.audit = AuditService(store)
    app.state.incidents = IncidentService(store, app.state.audit)
    app.state.approvals = ApprovalService(store, app.state.incidents, app.state.audit, settings.approval_ttl_minutes)
    app.state.users = PgUsers(make_sessions(engine)) if engine is not None else MemoryUsers()
    app.state.rate_limiter = RateLimiter(redis, settings.rate_limit_per_minute) if redis is not None else None
    app.state.login_limiter = (
        RateLimiter(redis, settings.login_rate_limit_per_minute)
        if redis is not None
        else _MemoryLimiter(settings.login_rate_limit_per_minute)
    )
    app.state.dashboard = DashboardService(store, Cache(redis))

    middleware.install(app)
    tracing.setup(app)

    @app.get("/metrics", include_in_schema=False)
    def prometheus_metrics() -> Response:
        if engine is not None:
            pool: Any = engine.pool
            obs_metrics.DB_POOL.labels("checked_out").set(pool.checkedout())
            obs_metrics.DB_POOL.labels("idle").set(pool.checkedin())
            obs_metrics.DB_POOL.labels("overflow").set(max(0, pool.overflow()))
        body, content_type = obs_metrics.render()
        return Response(body, media_type=content_type)

    errors.install(app)
    app.include_router(v1)

    @app.get("/health", tags=["system"])
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__, "environment": settings.environment.value}

    return app


log = logging.getLogger("aegisops")
app = create_app()
