"""Claude through the official Anthropic SDK.

Structured output: `beta.messages.parse(output_format=Schema)` returns a validated Pydantic object.
Adaptive thinking is on by default on current Claude models; `effort` sets its depth. Server-side refusal
fallbacks are enabled (`fallbacks="default"`), so a request a safety classifier declines is retried on a
suitable model inside the same call; a refusal of the whole chain raises LLMRefusal.
"""

import os
import time

import anthropic
from pydantic import BaseModel

from aegisops.llm.base import LLMError, LLMInvalidOutput, LLMRefusal, LLMRequest, LLMResponse, LLMUnavailable, Usage
from aegisops.llm.pricing import cost

_FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, client: anthropic.AsyncAnthropic | None = None) -> None:
        self._client = client

    def available(self) -> bool:
        return self._client is not None or bool(
            os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")
        )

    def _get(self) -> anthropic.AsyncAnthropic:
        if self._client is None:
            if not self.available():
                raise LLMUnavailable("No Anthropic credentials (set ANTHROPIC_API_KEY)")
            self._client = anthropic.AsyncAnthropic(max_retries=0)  # retries are done by the router
        return self._client

    async def complete[T: BaseModel](self, model: str, request: LLMRequest[T]) -> LLMResponse[T]:
        start = time.perf_counter()
        try:
            response = await self._get().beta.messages.parse(
                model=model,
                max_tokens=request.max_tokens,
                system=request.system,
                messages=request.messages,  # type: ignore[arg-type]
                output_format=request.schema,
                output_config={"effort": request.effort},  # type: ignore[arg-type]
                betas=[_FALLBACK_BETA],
                fallbacks="default",
            )
        except anthropic.AuthenticationError as exc:
            raise LLMUnavailable("Anthropic rejected the credentials") from exc
        except anthropic.BadRequestError as exc:
            raise LLMInvalidOutput(f"Anthropic refused the request shape: {exc.message}") from exc
        except (anthropic.RateLimitError, anthropic.InternalServerError, anthropic.APIConnectionError) as exc:
            raise LLMError(f"Anthropic temporarily unavailable: {exc}") from exc
        except anthropic.APIStatusError as exc:
            raise LLMError(f"Anthropic error {exc.status_code}") from exc
        if response.stop_reason == "refusal":
            raise LLMRefusal("Claude declined this request")
        if response.parsed_output is None:
            raise LLMInvalidOutput(f"Claude stopped with {response.stop_reason} before a complete answer")
        served = response.model
        t_in, t_out = response.usage.input_tokens, response.usage.output_tokens
        usage = Usage(
            model=f"anthropic:{served}",
            tokens_in=t_in,
            tokens_out=t_out,
            latency_ms=(time.perf_counter() - start) * 1000,
            cost_usd=cost("anthropic", served, t_in, t_out),
        )
        return LLMResponse(output=response.parsed_output, usage=usage)
