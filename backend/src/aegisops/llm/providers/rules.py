"""No AI model: every agent then uses its fixed rules and measured signals only. Free, offline, immediate."""

from pydantic import BaseModel

from aegisops.llm.base import LLMRequest, LLMResponse, LLMUnavailable


class RulesProvider:
    name = "rules"

    def available(self) -> bool:
        return True

    async def complete[T: BaseModel](self, model: str, request: LLMRequest[T]) -> LLMResponse[T]:
        raise LLMUnavailable("No AI model is selected (rules only)")
