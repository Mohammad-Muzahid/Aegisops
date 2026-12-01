"""Client for the simulated company's deployment controller. Only local addresses are accepted, so these
tools cannot be pointed at a real system by configuration mistake."""

from typing import Any
from urllib.parse import urlparse

import httpx

from aegisops_mcp.core.errors import ToolError, UnavailableError

LOCAL = {"127.0.0.1", "localhost", "controller", "host.docker.internal"}


class Controller:
    def __init__(self, base: str, client: httpx.Client | None = None) -> None:
        if urlparse(base).hostname not in LOCAL:
            raise ToolError("The environment controller must be the local simulation")
        self._client = client or httpx.Client(base_url=base, timeout=15)

    def _req(self, method: str, path: str, json: dict[str, Any] | None = None) -> Any:
        try:
            r = self._client.request(method, path, json=json)
        except httpx.HTTPError as exc:
            raise UnavailableError(f"Simulation controller not reachable: {exc}") from None
        if r.status_code >= 400:
            raise ToolError(
                r.json().get("detail", r.text)
                if r.headers.get("content-type", "").startswith("application/json")
                else r.text
            )
        return r.json()

    def get(self, path: str) -> Any:
        return self._req("GET", path)

    def post(self, path: str, body: dict[str, Any] | None = None) -> Any:
        return self._req("POST", path, body or {})

    def delete(self, path: str) -> Any:
        return self._req("DELETE", path)
