"""AI subscriptions (Claude, ChatGPT/Codex) through the local AI bridge (scripts/ai_bridge.py).

The bridge runs on the computer where the owner is signed in. This provider sends it the prompt and the answer
schema; it never sees the sign-in. A call uses the subscription's allowance, so no per-token cost is recorded.
"""

import json
import time
from pathlib import Path
from typing import Any

import httpx
from pydantic import BaseModel, ValidationError

from aegisops.llm.base import LLMError, LLMInvalidOutput, LLMRequest, LLMResponse, LLMUnavailable, Usage


class Bridge:
    def __init__(self, url: str, token_file: str, client: httpx.AsyncClient | None = None) -> None:
        self._url, self._token_file = url.rstrip("/"), Path(token_file)
        self._client = client

    def configured(self) -> bool:
        return self._token_file.is_file()

    async def call(self, method: str, path: str, body: dict[str, Any] | None = None, timeout_s: float = 10) -> Any:
        try:
            token = self._token_file.read_text().strip()
        except OSError:
            raise LLMUnavailable("The AI bridge is not running (start it with: make bridge)") from None
        headers = {"Authorization": f"Bearer {token}"}
        try:
            if self._client is not None:
                r = await self._client.request(method, self._url + path, json=body, headers=headers)
            else:
                async with httpx.AsyncClient(timeout=timeout_s) as client:
                    r = await client.request(method, self._url + path, json=body, headers=headers)
        except httpx.ConnectError:
            raise LLMUnavailable("The AI bridge is not running (start it with: make bridge)") from None
        except httpx.HTTPError as exc:
            raise LLMError(f"AI bridge request failed: {type(exc).__name__}") from exc
        if r.is_success:
            return r.json()
        try:
            message = str(r.json().get("error"))
        except json.JSONDecodeError:
            message = f"AI bridge error {r.status_code}"
        raise LLMError(message) if r.status_code == 502 else LLMUnavailable(message)


class SubscriptionProvider:
    def __init__(self, name: str, engine: str, bridge: Bridge) -> None:
        self.name, self._engine, self._bridge = name, engine, bridge

    def available(self) -> bool:
        return self._bridge.configured()

    async def complete[T: BaseModel](self, model: str, request: LLMRequest[T]) -> LLMResponse[T]:
        start = time.perf_counter()
        data = await self._bridge.call("POST", "/complete", {
            "engine": self._engine, "model": model, "system": request.system,
            "prompt": "\n\n".join(m["content"] for m in request.messages),
            "schema": request.schema.model_json_schema(),
        }, timeout_s=270)  # fmt: skip
        try:
            output = request.schema.model_validate(data["output"])
        except (ValidationError, KeyError) as exc:
            raise LLMInvalidOutput(f"{self._engine} answer did not match {request.schema.__name__}") from exc
        return LLMResponse(output=output, usage=Usage(
            f"{self.name}:{model}", int(data.get("tokens_in", 0)), int(data.get("tokens_out", 0)),
            (time.perf_counter() - start) * 1000, 0.0,
        ))  # fmt: skip
