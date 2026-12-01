"""OpenAI Chat Completions with JSON-schema structured output (raw HTTPS; key from OPENAI_API_KEY)."""

import json
import os
import time

import httpx
from pydantic import BaseModel, ValidationError

from aegisops.llm.base import LLMError, LLMInvalidOutput, LLMRequest, LLMResponse, LLMUnavailable, Usage
from aegisops.llm.pricing import cost


class OpenAIProvider:
    name = "openai"

    def __init__(self, client: httpx.AsyncClient | None = None, base_url: str = "https://api.openai.com/v1") -> None:
        self._client = client or httpx.AsyncClient(timeout=300)
        self._base = base_url

    def available(self) -> bool:
        return bool(os.environ.get("OPENAI_API_KEY"))

    async def complete[T: BaseModel](self, model: str, request: LLMRequest[T]) -> LLMResponse[T]:
        key = os.environ.get("OPENAI_API_KEY")
        if not key:
            raise LLMUnavailable("No OpenAI key (set OPENAI_API_KEY)")
        body = {
            "model": model,
            "messages": [{"role": "system", "content": request.system}, *request.messages],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": request.schema.__name__, "schema": request.schema.model_json_schema()},
            },
            "max_completion_tokens": request.max_tokens,
        }
        start = time.perf_counter()
        try:
            r = await self._client.post(
                f"{self._base}/chat/completions", json=body, headers={"Authorization": f"Bearer {key}"}
            )
        except httpx.HTTPError as exc:
            raise LLMError(f"OpenAI request failed: {exc}") from exc
        if r.status_code in (401, 403):
            raise LLMUnavailable("OpenAI rejected the key")
        if r.status_code == 429 or r.status_code >= 500:
            raise LLMError(f"OpenAI error {r.status_code}")
        r.raise_for_status()
        data = r.json()
        try:
            output = request.schema.model_validate(json.loads(data["choices"][0]["message"]["content"]))
        except (ValidationError, json.JSONDecodeError, KeyError) as exc:
            raise LLMInvalidOutput(f"OpenAI answer did not match {request.schema.__name__}") from exc
        u = data.get("usage", {})
        t_in, t_out = int(u.get("prompt_tokens", 0)), int(u.get("completion_tokens", 0))
        return LLMResponse(
            output=output,
            usage=Usage(
                f"openai:{model}", t_in, t_out, (time.perf_counter() - start) * 1000, cost("openai", model, t_in, t_out)
            ),
        )
