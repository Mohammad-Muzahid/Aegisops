"""Shared fixtures. API tests run twice: against the in-memory store and against PostgreSQL (skipped when the
test database is not reachable: start it with `make start`)."""

import asyncio
import os

os.environ["DEEPEVAL_DISABLE_DOTENV"] = "1"  # deepeval copies .env into the environment when imported

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from aegisops.core.config import Environment, Settings
from aegisops.main import create_app

TEST_DB = os.environ.get(
    "AEGISOPS_TEST_DATABASE_URL", "postgresql+asyncpg://aegisops:aegisops@127.0.0.1:5442/aegisops_test"
)
TEST_REDIS = os.environ.get("AEGISOPS_TEST_REDIS_URL", "redis://127.0.0.1:6391/15")
_TABLES = ", ".join([
    "platform_settings", "incident_memory",
    "incident_events", "approvals", "executions", "findings", "evidence",
    "agent_messages", "agent_runs", "remediation_plans", "investigations", "incidents", "incident_memory",
    "evaluation_results", "evaluations",
])  # fmt: skip


async def db_ready_async() -> bool:
    """Cleans the test database and reports whether it is reachable (for async tests)."""
    import asyncpg

    try:
        conn = await asyncpg.connect(TEST_DB.replace("+asyncpg", ""), timeout=2)
    except (OSError, asyncpg.PostgresError):
        return False
    # audit_logs is append-only by trigger; tests switch the trigger off only while cleaning the test database
    await conn.execute(f"TRUNCATE {_TABLES} RESTART IDENTITY CASCADE")
    await conn.execute("ALTER TABLE audit_logs DISABLE TRIGGER audit_logs_append_only")
    await conn.execute("TRUNCATE audit_logs RESTART IDENTITY")
    await conn.execute("ALTER TABLE audit_logs ENABLE TRIGGER audit_logs_append_only")
    await conn.execute("ALTER SEQUENCE incident_seq RESTART WITH 1")
    await conn.close()
    return True


def _db_ready() -> bool:
    return asyncio.run(db_ready_async())


@pytest.fixture
def settings() -> Settings:
    # everything that could reach a running AegisOps is set here, so a local .env can never point tests at real data
    return Settings(environment=Environment.TEST, embedder="hash", app_repo=None, validation_settle_s=0,
                    database_url=None,
                    redis_url=None, bridge_token_file="/nonexistent", _env_file=None)  # type: ignore[call-arg]  # noqa: S106  # fmt: skip


@pytest.fixture(params=["memory", "postgres"])
def client(request, settings: Settings):
    if request.param == "postgres":
        if not _db_ready():
            pytest.skip("test database not reachable")
        settings = settings.model_copy(update={"database_url": SecretStr(TEST_DB)})
    with TestClient(create_app(settings)) as c:
        yield c
