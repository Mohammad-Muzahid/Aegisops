"""Local models through Ollama (`/api/chat`), with the answer constrained to the JSON schema (`format`)."""

import time

import httpx
from pydantic import BaseModel, ValidationError

from aegisops.llm.base import LLMError, LLMInvalidOutput, LLMRequest, LLMResponse, LLMUnavailable, Usage


class OllamaProvider:
    name = "ollama"

    def __init__(self, url: str, client: httpx.AsyncClient | None = None, timeout_s: float = 300) -> None:
        self._url = url.rstrip("/")
        self._client = client or httpx.AsyncClient(timeout=timeout_s)

    def available(self) -> bool:
        return True  # checked on first call; a stopped server raises LLMUnavailable

    async def complete[T: BaseModel](self, model: str, request: LLMRequest[T]) -> LLMResponse[T]:
        body = {
            "model": model,
            "messages": [{"role": "system", "content": request.system}, *request.messages],
            "format": request.schema.model_json_schema(),
            "stream": False,
            "think": False,  # qwen3 and similar: answer directly; the schema carries the reasoning fields
            "options": {"temperature": 0, "num_predict": request.max_tokens},
        }
        start = time.perf_counter()
        try:
            r = await self._client.post(f"{self._url}/api/chat", json=body)
        except httpx.ConnectError as exc:
            raise LLMUnavailable(f"Ollama is not running at {self._url}") from exc
        except httpx.HTTPError as exc:
            raise LLMError(f"Ollama request failed: {exc}") from exc
        if r.status_code == 404:
            raise LLMUnavailable(f"Model {model} is not pulled in Ollama (ollama pull {model})")
        if r.status_code >= 500:
            raise LLMError(f"Ollama error {r.status_code}")
        r.raise_for_status()
        data = r.json()
        text = data.get("message", {}).get("content", "")
        try:
            output = request.schema.model_validate_json(text)
        except ValidationError as exc:
            raise LLMInvalidOutput(
                f"Ollama answer did not match {request.schema.__name__}: {exc.errors()[:2]}"
            ) from exc
        usage = Usage(
            model=f"ollama:{model}",
            tokens_in=int(data.get("prompt_eval_count", 0)),
            tokens_out=int(data.get("eval_count", 0)),
            latency_ms=(time.perf_counter() - start) * 1000,
            cost_usd=0.0,
        )
        return LLMResponse(output=output, usage=usage)
