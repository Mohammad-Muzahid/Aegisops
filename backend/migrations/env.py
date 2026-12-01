"""Alembic environment: migrations run against AEGISOPS_DATABASE_URL (or -x url=...)."""

import asyncio

from alembic import context
from sqlalchemy.ext.asyncio import create_async_engine

from aegisops.core.config import get_settings
from aegisops.database.models import Base

target_metadata = Base.metadata


def _url() -> str:
    override = context.get_x_argument(as_dictionary=True).get("url")
    if override:
        return override
    url = get_settings().database_url
    if url is None:
        raise SystemExit("Set AEGISOPS_DATABASE_URL to run migrations")
    return url.get_secret_value()


def run_offline() -> None:
    context.configure(url=_url(), target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def _run(connection) -> None:  # type: ignore[no-untyped-def]
    context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


async def run_online() -> None:
    engine = create_async_engine(_url())
    async with engine.connect() as connection:
        await connection.run_sync(_run)
    await engine.dispose()


if context.is_offline_mode():
    run_offline()
else:
    asyncio.run(run_online())
