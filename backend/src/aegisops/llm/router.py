"""Model router: picks the provider and model for each task, retries transient failures, trips a circuit
breaker on a failing provider, falls back to the default model, and records usage and cost.

Cost control: simple tasks (classification, summaries, specialist interpretation) use AEGISOPS_LLM_DEFAULT
(a local model by default); reasoning tasks (root cause, remediation, code reasoning) use
AEGISOPS_LLM_REASONING. If the reasoning provider is not configured, the default model is used and the usage
record says so.
"""

import asyncio
import logging
import random
import time
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from pydantic import BaseModel

from aegisops.llm.base import (
    LLMError,
    LLMInvalidOutput,
    LLMProvider,
    LLMRequest,
    LLMResponse,
    LLMUnavailable,
    Usage,
)
from aegisops.observability import agent_trace, metrics

log = logging.getLogger("aegisops.llm")


class Task(StrEnum):
    CLASSIFY = "classify"
    SPECIALIST = "specialist"
    SUMMARY = "summary"
    RCA = "rca"
    REMEDIATION = "remediation"
    CODE = "code"
    REPORT = "report"


REASONING = {Task.RCA, Task.REMEDIATION, Task.CODE}
EFFORT = {Task.RCA: "high", Task.REMEDIATION: "high", Task.CODE: "high"}


@dataclass
class UsageRecord:
    agent: str
    task: str
    usage: Usage
    fallback: bool = False
    error: str | None = None


@dataclass
class _Breaker:
    failures: int = 0
    open_until: float = 0.0


@dataclass
class ModelRouter:
    providers: dict[str, LLMProvider]
    default: str  # "provider:model"
    reasoning: str
    max_retries: int = 2
    breaker_threshold: int = 3
    breaker_cooldown_s: float = 60
    records: list[UsageRecord] = field(default_factory=list)
    _breakers: dict[str, _Breaker] = field(default_factory=dict)

    @staticmethod
    def split(spec: str) -> tuple[str, str]:
        provider, _, model = spec.partition(":")
        if not model:
            raise ValueError(f"Model spec must be provider:model, got {spec!r}")
        return provider, model

    def choose(self, task: Task) -> tuple[str, bool]:
        """(spec, is_fallback) for a task."""
        wanted = self.reasoning if task in REASONING else self.default
        provider = self.providers.get(self.split(wanted)[0])
        if provider is None or not provider.available() or self._open(self.split(wanted)[0]):
            return self.default, wanted != self.default
        return wanted, False

    def _open(self, provider: str) -> bool:
        b = self._breakers.get(provider)
        return bool(b and b.open_until > time.monotonic())

    def _fail(self, provider: str) -> None:
        b = self._breakers.setdefault(provider, _Breaker())
        b.failures += 1
        if b.failures >= self.breaker_threshold:
            b.open_until = time.monotonic() + self.breaker_cooldown_s
            log.warning("circuit open", extra={"provider": provider, "seconds": self.breaker_cooldown_s})

    def _ok(self, provider: str) -> None:
        self._breakers[provider] = _Breaker()

    async def complete[T: BaseModel](self, agent: str, task: Task, request: LLMRequest[T]) -> LLMResponse[T]:
        spec, fallback = self.choose(task)
        request.effort = EFFORT.get(task, request.effort)
        name, model = self.split(spec)
        provider = self.providers.get(name)
        if provider is None:
            raise LLMUnavailable(f"Unknown provider {name}")
        last: Exception | None = None
        for attempt in range(self.max_retries + 1):
            if self._open(name):
                raise LLMUnavailable(f"{name} is failing repeatedly; paused for {self.breaker_cooldown_s:.0f}s")
            try:
                with agent_trace.observe(f"{agent}.{task.value}", as_type="generation", model=spec,
                                         input={"system": request.system[:4000], "messages": request.messages},
                                         model_parameters={"effort": request.effort}) as gen:  # fmt: skip
                    response = await provider.complete(model, request)
                    u = response.usage
                    usage = {"input": u.tokens_in, "output": u.tokens_out}
                    costs = {"cost_details": {"total": u.cost_usd}} if u.cost_usd is not None else {}
                    gen.update(output=response.output.model_dump(mode="json"), usage_details=usage, **costs)
            except (LLMError, LLMInvalidOutput) as exc:  # invalid output: one more try often fixes it
                last = exc
                self._fail(name)
                metrics.LLM_CALLS.labels(spec, task.value, "error").inc()
                if attempt < self.max_retries:
                    await asyncio.sleep(min(8.0, 0.5 * 2**attempt) + random.uniform(0, 0.25))  # noqa: S311
                continue
            self._ok(name)
            self.records.append(UsageRecord(agent, task.value, response.usage, fallback))
            u = response.usage
            metrics.LLM_CALLS.labels(u.model, task.value, "ok").inc()
            metrics.LLM_TOKENS.labels(u.model, "in").inc(u.tokens_in)
            metrics.LLM_TOKENS.labels(u.model, "out").inc(u.tokens_out)
            metrics.LLM_SECONDS.labels(u.model).observe(u.latency_ms / 1000)
            if u.cost_usd:
                metrics.LLM_COST.labels(u.model).inc(u.cost_usd)
            return response
        self.records.append(UsageRecord(agent, task.value, Usage(model=spec), fallback, error=str(last)))
        raise last or LLMError("model call failed")

    def totals(self) -> dict[str, Any]:
        costs = [r.usage.cost_usd for r in self.records if r.usage.cost_usd is not None]
        return {
            "calls": len(self.records),
            "errors": sum(1 for r in self.records if r.error),
            "tokens_in": sum(r.usage.tokens_in for r in self.records),
            "tokens_out": sum(r.usage.tokens_out for r in self.records),
            "cost_usd": round(sum(costs), 6),
            "cost_complete": len(costs) == len(self.records),
            "models": sorted({r.usage.model for r in self.records}),
        }


def build_router(settings: Any, extra: dict[str, LLMProvider] | None = None) -> ModelRouter:
    from aegisops.llm.providers.anthropic import AnthropicProvider  # noqa: PLC0415
    from aegisops.llm.providers.gemini import GeminiProvider  # noqa: PLC0415
    from aegisops.llm.providers.ollama import OllamaProvider  # noqa: PLC0415
    from aegisops.llm.providers.openai import OpenAIProvider  # noqa: PLC0415
    from aegisops.llm.providers.rules import RulesProvider  # noqa: PLC0415
    from aegisops.llm.providers.subscription import Bridge, SubscriptionProvider  # noqa: PLC0415

    bridge = Bridge(settings.bridge_url, settings.bridge_token_file)

    providers: dict[str, LLMProvider] = {
        "ollama": OllamaProvider(settings.ollama_url),
        "anthropic": AnthropicProvider(),
        "openai": OpenAIProvider(),
        "gemini": GeminiProvider(),
        "claude_subscription": SubscriptionProvider("claude_subscription", "claude", bridge),
        "codex_subscription": SubscriptionProvider("codex_subscription", "codex", bridge),
        "rules": RulesProvider(),
        # deterministic stand-in (load tests, demos without a model): agrees with the signal ranking
        "fake": _fake(),
        **(extra or {}),
    }
    return ModelRouter(providers, settings.llm_default, settings.llm_reasoning)


def _fake() -> LLMProvider:
    from aegisops.evaluation.runner import agrees_with_signals  # noqa: PLC0415
    from aegisops.llm.providers.fake import FakeProvider  # noqa: PLC0415

    return FakeProvider(agrees_with_signals)
