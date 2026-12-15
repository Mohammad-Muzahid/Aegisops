"""`aegisops-worker`: runs investigations from the Redis job queue in its own process.

Start one or more next to the API (with AEGISOPS_RUN_WORKER_IN_API=false on the API) so agent work never
competes with API requests for the same CPU. Jobs survive restarts: a job a crashed worker held is picked up
again by another worker after 15 minutes.
"""

import asyncio
import contextlib
import logging
import os
import secrets

from prometheus_client import start_http_server

from aegisops.core.config import get_settings
from aegisops.main import create_app

log = logging.getLogger("aegisops.worker")


async def run() -> None:
    settings = get_settings()
    if not settings.redis_url:
        raise SystemExit("A worker needs Redis (AEGISOPS_REDIS_URL): the job queue lives there")
    if settings.worker_metrics_port:
        start_http_server(settings.worker_metrics_port)
    app = create_app(settings)
    app.state.is_worker = True
    async with app.router.lifespan_context(app):
        log.info("worker started", extra={"worker": os.environ.get("HOSTNAME", secrets.token_hex(3))})
        await asyncio.Event().wait()  # the queue consumer runs until the process is stopped


def main() -> None:
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(run())


if __name__ == "__main__":
    main()
