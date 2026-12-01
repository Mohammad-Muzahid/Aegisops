import json

import httpx
import pytest
from pydantic import BaseModel

from aegisops.llm.base import LLMError, LLMRequest, LLMUnavailable
from aegisops.llm.pricing import cost
from aegisops.llm.providers.fake import FakeProvider
from aegisops.llm.providers.ollama import OllamaProvider
from aegisops.llm.router import ModelRouter, Task


class Verdict(BaseModel):
    cause: str
    confidence: float


def req() -> LLMRequest[Verdict]:
    return LLMRequest(system="You are an SRE.", messages=[{"role": "user", "content": "why?"}], schema=Verdict)


async def test_ollama_sends_schema_and_reads_usage():
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body["format"]["properties"]["cause"]["type"] == "string"
        assert body["messages"][0]["role"] == "system"
        return httpx.Response(
            200,
            json={
                "message": {"content": '{"cause": "db", "confidence": 0.8}'},
                "prompt_eval_count": 120,
                "eval_count": 30,
            },
        )

    p = OllamaProvider("http://x", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    r = await p.complete("qwen3:14b", req())
    assert r.output == Verdict(cause="db", confidence=0.8)
    assert (r.usage.tokens_in, r.usage.tokens_out, r.usage.cost_usd) == (120, 30, 0.0)


async def test_ollama_missing_model_is_unavailable():
    p = OllamaProvider("http://x", httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(404))))
    with pytest.raises(LLMUnavailable):
        await p.complete("nope", req())


def test_claude_cost_uses_published_prices_and_unknown_stays_unknown():
    assert cost("anthropic", "claude-opus-5-5", 1_000_000, 100_000) == 6.0  # $4 in + $2 out
    assert cost("ollama", "qwen3:14b", 10**6, 10**6) == 0.0
    assert cost("openai", "some-model", 10, 10) is None


def test_router_sends_reasoning_tasks_to_the_strong_model_and_falls_back():
    fake = FakeProvider(lambda r: {"cause": "x", "confidence": 1})
    router = ModelRouter({"fake": fake}, default="fake:small", reasoning="anthropic:claude-opus-5-5")
    assert router.choose(Task.SPECIALIST) == ("fake:small", False)
    assert router.choose(Task.RCA) == ("fake:small", True)  # anthropic not registered: fallback, flagged
    router2 = ModelRouter({"fake": fake}, default="fake:small", reasoning="fake:big")
    assert router2.choose(Task.RCA) == ("fake:big", False)


async def test_router_retries_then_opens_the_circuit():
    calls = 0

    class Flaky:
        name = "flaky"

        def available(self):
            return True

        async def complete(self, model, request):
            nonlocal calls
            calls += 1
            raise LLMError("boom")

    router = ModelRouter({"flaky": Flaky()}, "flaky:m", "flaky:m", max_retries=1, breaker_threshold=2)
    router_sleep = pytest.MonkeyPatch()
    router_sleep.setattr("asyncio.sleep", _no_sleep)
    with pytest.raises(LLMError):
        await router.complete("rca", Task.RCA, req())
    assert calls == 2
    with pytest.raises(LLMUnavailable):  # breaker open: no further calls
        await router.complete("rca", Task.RCA, req())
    assert calls == 2
    assert router.totals()["errors"] == 1
    router_sleep.undo()


async def _no_sleep(_):
    return None


async def test_router_records_usage_and_effort():
    fake = FakeProvider(lambda r: {"cause": "x", "confidence": 0.9})
    router = ModelRouter({"fake": fake}, "fake:small", "fake:big")
    out = await router.complete("rca", Task.RCA, req())
    assert out.output.cause == "x"
    assert fake.calls[0].effort == "high"
    t = router.totals()
    assert t["calls"] == 1 and t["cost_complete"] and t["models"] == ["fake:big"]
