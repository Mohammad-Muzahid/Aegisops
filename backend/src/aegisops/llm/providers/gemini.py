"""Google Gemini `generateContent` with a JSON response schema (raw HTTPS; key from GOOGLE_API_KEY)."""

import os
import time

import httpx
from pydantic import BaseModel, ValidationError

from aegisops.llm.base import LLMError, LLMInvalidOutput, LLMRequest, LLMResponse, LLMUnavailable, Usage
from aegisops.llm.pricing import cost

_API = "https://generativelanguage.googleapis.com/v1beta/models"


class GeminiProvider:
    name = "gemini"

    def __init__(self, client: httpx.AsyncClient | None = None) -> None:
        self._client = client or httpx.AsyncClient(timeout=300)

    def available(self) -> bool:
        return bool(os.environ.get("GOOGLE_API_KEY"))

    async def complete[T: BaseModel](self, model: str, request: LLMRequest[T]) -> LLMResponse[T]:
        key = os.environ.get("GOOGLE_API_KEY")
        if not key:
            raise LLMUnavailable("No Gemini key (set GOOGLE_API_KEY)")
        contents = [
            {"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
            for m in request.messages
        ]
        body = {
            "systemInstruction": {"parts": [{"text": request.system}]},
            "contents": contents,
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseJsonSchema": request.schema.model_json_schema(),
                "maxOutputTokens": request.max_tokens,
            },
        }
        start = time.perf_counter()
        try:
            r = await self._client.post(f"{_API}/{model}:generateContent", json=body, headers={"x-goog-api-key": key})
        except httpx.HTTPError as exc:
            raise LLMError(f"Gemini request failed: {exc}") from exc
        if r.status_code in (401, 403):
            raise LLMUnavailable("Gemini rejected the key")
        if r.status_code == 429 or r.status_code >= 500:
            raise LLMError(f"Gemini error {r.status_code}")
        r.raise_for_status()
        data = r.json()
        try:
            text = data["candidates"][0]["content"]["parts"][0]["text"]
            output = request.schema.model_validate_json(text)
        except (ValidationError, KeyError, IndexError) as exc:
            raise LLMInvalidOutput(f"Gemini answer did not match {request.schema.__name__}") from exc
        u = data.get("usageMetadata", {})
        t_in, t_out = int(u.get("promptTokenCount", 0)), int(u.get("candidatesTokenCount", 0))
        return LLMResponse(
            output=output,
            usage=Usage(
                f"gemini:{model}", t_in, t_out, (time.perf_counter() - start) * 1000, cost("gemini", model, t_in, t_out)
            ),
        )
