"""Provider-neutral request and response types and the provider interface.

Agents build an `LLMRequest` (system prompt, messages, the Pydantic model the answer must fit) and get back an
`LLMResponse` with the validated object plus usage. No agent imports a provider SDK.
"""

from dataclasses import dataclass, field
from typing import Any, Protocol

from pydantic import BaseModel


class LLMError(Exception):
    """A model call failed in a way a retry may fix (network, rate limit, server error)."""


class LLMRefusal(Exception):
    """The model declined the request (safety classifier). Not retried."""


class LLMUnavailable(Exception):
    """The provider is not configured (no key, server not running) or its circuit breaker is open."""


class LLMInvalidOutput(Exception):
    """The answer did not match the required schema."""


@dataclass
class LLMRequest[T: BaseModel]:
    system: str
    messages: list[dict[str, str]]  # [{"role": "user"|"assistant", "content": "..."}]
    schema: type[T]
    effort: str = "medium"  # low, medium, high: providers that support it map this to their own control
    max_tokens: int = 8000


@dataclass
class Usage:
    model: str
    tokens_in: int = 0
    tokens_out: int = 0
    latency_ms: float = 0
    cost_usd: float | None = None  # None when no price is configured for the model


@dataclass
class LLMResponse[T: BaseModel]:
    output: T
    usage: Usage
    raw: dict[str, Any] = field(default_factory=dict)


class LLMProvider(Protocol):
    name: str

    def available(self) -> bool: ...

    async def complete[T: BaseModel](self, model: str, request: LLMRequest[T]) -> LLMResponse[T]: ...
