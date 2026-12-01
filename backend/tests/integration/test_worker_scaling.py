"""Phase 13: with `run_worker_in_api=False`, an API process never runs investigations itself; a separate
`aegisops-worker` process (here, a second `create_app()` with `app.state.is_worker = True`), sharing the same
store and Redis job queue, does."""

import time

import pytest
from fastapi.testclient import TestClient
from redis.asyncio import Redis

from aegisops.llm.providers.fake import FakeProvider
from aegisops.llm.router import ModelRouter
from aegisops.main import create_app
from aegisops.memory.embeddings import HashEmbedder
from aegisops.memory.long_term import MemoryLongTerm
from aegisops.orchestration import runtime as rt
from aegisops.orchestration.graph import build_graph
from aegisops.rag.knowledge import MemoryKnowledge
from aegisops.services.store import MemoryStore
from tests.conftest import TEST_REDIS
from tests.integration.test_investigation_flow import OPERATOR, PERMS, World, answer, wait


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


def _app(settings, store, world):
    async def runtime_factory(saver):
        lim = rt.limits(settings)
        agents = rt.agents(settings, rt.Path("/nonexistent"))
        knowledge = MemoryKnowledge(HashEmbedder())
        return rt.Runtime(
            build_graph(agents, lim, saver), lim, knowledge, MemoryLongTerm(HashEmbedder()), world.server(), PERMS
        )

    def router_factory():
        return ModelRouter({"fake": FakeProvider(answer)}, "fake:small", "fake:strong")

    return create_app(settings, store=store, runtime_factory=runtime_factory, router_factory=router_factory)


def test_investigation_runs_in_a_separate_worker_process(settings, redis):
    settings = settings.model_copy(update={"redis_url": TEST_REDIS, "run_worker_in_api": False})
    store, world = MemoryStore(), World()
    api, worker = _app(settings, store, world), _app(settings, store, world)
    worker.state.is_worker = True

    with TestClient(api) as c:
        inc = c.post(
            "/api/v1/incidents", json={"title": "Payment API failing", "description": "HTTP 500"}, headers=OPERATOR
        ).json()
        assert c.post(f"/api/v1/incidents/{inc['id']}/investigate", headers=OPERATOR).status_code == 202

        time.sleep(0.3)
        assert c.get(f"/api/v1/incidents/{inc['id']}/investigation").json()["status"] == "queued"  # no worker yet

        with TestClient(worker):
            snap = wait(c, inc["id"], {"awaiting_approval"})

        assert snap["state"]["root_cause_candidates"][0]["cause"] == "database_connection_exhaustion"
        assert world.actions == []  # the worker paused for approval; nothing executed yet
