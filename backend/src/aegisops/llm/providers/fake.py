"""Deterministic provider for tests, CI and offline evaluation: answers come from a function you give it."""

from collections.abc import Callable
from typing import Any

from pydantic import BaseModel

from aegisops.llm.base import LLMRequest, LLMResponse, Usage


class FakeProvider:
    name = "fake"

    def __init__(self, answer: Callable[[LLMRequest[Any]], dict[str, Any]]) -> None:
        self._answer = answer
        self.calls: list[LLMRequest[Any]] = []

    def available(self) -> bool:
        return True

    async def complete[T: BaseModel](self, model: str, request: LLMRequest[T]) -> LLMResponse[T]:
        self.calls.append(request)
        output = request.schema.model_validate(self._answer(request))
        words = sum(len(m["content"].split()) for m in request.messages) + len(request.system.split())
        return LLMResponse(output=output, usage=Usage(f"fake:{model}", words, 50, 1.0, 0.0))
