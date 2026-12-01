import pytest

from aegisops.a2a.messages import AgentMessage, BusLimitError, MessageBus, MessageType
from aegisops.memory.embeddings import HashEmbedder
from aegisops.memory.long_term import MemoryLongTerm, PgLongTermMemory


def msg(s="supervisor", r="it_ops", t=MessageType.TASK):
    return AgentMessage(sender=s, recipient=r, message_type=t, payload={"q": "check cpu"})


def test_bus_keeps_messages_and_blocks_unknown_agents():
    bus = MessageBus({"supervisor", "it_ops"})
    bus.send(msg())
    assert bus.log[0].task_id.startswith("T-")
    with pytest.raises(BusLimitError):
        bus.send(msg(r="intruder"))


def test_bus_stops_loops_and_caps_volume():
    bus = MessageBus({"supervisor", "it_ops"}, max_repeats=3)
    for _ in range(3):
        bus.send(msg())
    with pytest.raises(BusLimitError, match="Loop"):
        bus.send(msg())
    small = MessageBus({"supervisor", "it_ops"}, max_messages=2)
    small.send(msg())
    small.send(msg(t=MessageType.FINDING, s="it_ops", r="supervisor"))
    with pytest.raises(BusLimitError):
        small.send(msg())


def test_cancel_stops_further_messages():
    bus = MessageBus({"supervisor", "it_ops"})
    bus.send(msg(t=MessageType.CANCEL))
    with pytest.raises(BusLimitError, match="cancelled"):
        bus.send(msg())


async def test_long_term_memory_finds_similar_incidents():
    mem = MemoryLongTerm(HashEmbedder())
    await mem.remember(
        "INC-1",
        "payment api 500 errors db connection pool exhausted",
        "database_connection_exhaustion",
        "raised pool size",
    )
    await mem.remember("INC-2", "redis cache unavailable session errors", "redis_failure", "restarted redis")
    hits = await mem.similar("payment api errors connection pool exhausted", min_similarity=0.3)
    assert hits[0].incident_id == "INC-1"
    assert all(h.incident_id != "INC-2" or h.similarity < hits[0].similarity for h in hits)


async def test_long_term_memory_in_postgres():
    from aegisops.database.session import make_engine, make_sessions
    from tests.conftest import TEST_DB, db_ready_async

    if not await db_ready_async():
        pytest.skip("test database not reachable")
    engine = make_engine(TEST_DB)
    try:
        mem = PgLongTermMemory(make_sessions(engine), HashEmbedder())
        await mem.remember("INC-7", "disk full on api node logs stopped", "disk_exhaustion", "cleaned logs")
        await mem.remember("INC-8", "auth service rejects valid tokens", "authentication_failure", "rotated key")
        hits = await mem.similar("api node disk full", min_similarity=0.2)
        assert hits[0].root_cause == "disk_exhaustion"
    finally:
        await engine.dispose()
