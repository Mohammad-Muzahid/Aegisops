"""Fault and deployment state, pulled from the deployment controller every 2 seconds."""

import asyncio
import logging
import os
from typing import Any

import httpx

CONTROLLER = os.environ.get("CONTROLLER_URL", "http://controller:8000")
SERVICE = os.environ.get("SERVICE_NAME", "unknown")
log = logging.getLogger(SERVICE)


class SimState:
    def __init__(self) -> None:
        self.faults: dict[str, dict[str, Any]] = {}
        self.version = "1.0.0"
        self.config: dict[str, Any] = {}
        self.restart_generation = 0
        self.on_restart: list[Any] = []

    def fault(self, name: str) -> dict[str, Any] | None:
        f = self.faults.get(name)
        return f if f and f.get("service") in (SERVICE, "*") else None

    async def poll(self) -> None:
        async with httpx.AsyncClient(timeout=2) as client:
            while True:
                try:
                    data = (await client.get(f"{CONTROLLER}/state/{SERVICE}")).json()
                    self.faults = data.get("faults", {})
                    self.version, self.config = data.get("version", self.version), data.get("config", {})
                    gen = int(data.get("restart_generation", 0))
                    if gen != self.restart_generation:
                        self.restart_generation = gen
                        log.warning("service restarted by operator action", extra={"version": self.version})
                        for hook in self.on_restart:
                            await hook()
                except (httpx.HTTPError, ValueError):
                    pass
                await asyncio.sleep(2)
