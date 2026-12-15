"""AI connection: which model the agents use, chosen in the dashboard and stored in the database.

Responsibilities:
    List the possible connections and whether each is ready, save the choice, apply it to the model router of
    every new investigation, start a subscription sign-in, and test a connection with one small question.
Must not contain:
    Keys or sign-in data. Keys come from the environment; subscriptions stay with the vendor's own tool.
"""

import os
import time
from collections.abc import Callable
from typing import Any

import httpx
from pydantic import BaseModel, Field

from aegisops.core.errors import ConflictError
from aegisops.domain.models import Actor
from aegisops.llm.base import LLMError, LLMInvalidOutput, LLMRefusal, LLMRequest, LLMUnavailable
from aegisops.llm.providers.subscription import Bridge
from aegisops.llm.router import ModelRouter, Task
from aegisops.services.audit import AuditService
from aegisops.services.store import Store

KEY = "ai_model"
CLAUDE = ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"]
CODEX = ["default", "gpt-6.3-astra", "gpt-6.2-sol", "gpt-6.1-terra", "gpt-6-luna"]
# id, name, kind, models; the id is also the provider name in llm/router.py
CONNECTIONS: list[tuple[str, str, str, list[str]]] = [
    ("rules", "No AI (rules only)", "free", ["signals"]),
    ("ollama", "Local model (Ollama)", "free", []),
    ("claude_subscription", "Claude subscription", "subscription", CLAUDE),
    ("codex_subscription", "ChatGPT subscription (Codex)", "subscription", CODEX),
    ("anthropic", "Claude API key", "key", CLAUDE),
    ("openai", "OpenAI API key", "key", []),
    ("gemini", "Google Gemini API key", "key", []),
]
ENGINES = {"claude_subscription": "claude", "codex_subscription": "codex"}
KEYS = {"anthropic": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY", "gemini": "GOOGLE_API_KEY"}
TOOLS = {"claude": "Claude Code", "codex": "Codex"}


class ModelChoice(BaseModel):
    connection: str = Field(pattern="^(" + "|".join(c[0] for c in CONNECTIONS) + ")$")
    model: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/\-]*$")


class _Probe(BaseModel):
    cause: str = Field(max_length=300)


class AiModelService:
    def __init__(
        self, store: Store, audit: AuditService, router_factory: Callable[[], ModelRouter], bridge: Bridge,
        ollama_url: str,
    ) -> None:  # fmt: skip
        self._store, self._audit, self._router_factory = store, audit, router_factory
        self._bridge, self._ollama = bridge, ollama_url.rstrip("/")

    async def choice(self) -> ModelChoice | None:
        saved = await self._store.get_setting(KEY)
        return ModelChoice.model_validate(saved) if saved else None

    async def router(self) -> ModelRouter:
        """A model router that uses the saved choice for every task; the configured defaults when none is saved."""
        router = self._router_factory()
        choice = await self.choice()
        if choice:
            router.default = router.reasoning = f"{choice.connection}:{choice.model}"
        return router

    async def overview(self) -> dict[str, Any]:
        choice = await self.choice()
        router = self._router_factory()
        default = dict(zip(("connection", "model"), ModelRouter.split(router.default), strict=True))
        local, local_note = await self._local_models()
        engines, bridge_note = await self._engines()
        rows = []
        for id_, name, kind, offered in CONNECTIONS:
            models = offered
            ready, detail = True, "Faults are found and explained by fixed rules. Free and works offline."
            if id_ == "ollama":
                models, ready, detail = local, bool(local), local_note
            elif id_ in ENGINES:
                ready, detail = self._engine_state(ENGINES[id_], engines, bridge_note)
            elif id_ in KEYS:
                ready = bool(os.environ.get(KEYS[id_]))
                detail = "Key found. Calls are billed per use." if ready else f"Add {KEYS[id_]} to .env, then restart."
            can_connect = (
                id_ in ENGINES and not ready and bool(engines) and engines.get(ENGINES[id_], {}).get("installed")
            )
            rows.append({"id": id_, "name": name, "kind": kind, "models": models, "ready": ready, "detail": detail,
                         "can_connect": bool(can_connect)})  # fmt: skip
        return {"current": choice.model_dump() if choice else default, "saved": choice is not None, "connections": rows}

    @staticmethod
    def _engine_state(engine: str, engines: dict[str, Any], note: str) -> tuple[bool, str]:
        state = engines.get(engine)
        if state is None:
            return False, note
        if not state.get("installed"):
            return False, f"{TOOLS[engine]} is not installed on this computer."
        if not state.get("signed_in"):
            return False, "Not signed in yet. Connect opens the official sign-in page."
        plan = f" ({state['plan']} plan)" if state.get("plan") else ""
        return True, f"Signed in{plan}. Uses your subscription's allowance."

    async def _engines(self) -> tuple[dict[str, Any], str]:
        try:
            return await self._bridge.call("GET", "/status", timeout_s=45), ""
        except (LLMUnavailable, LLMError) as exc:
            return {}, str(exc)

    async def _local_models(self) -> tuple[list[str], str]:
        try:
            async with httpx.AsyncClient(timeout=3) as client:
                r = await client.get(f"{self._ollama}/api/tags")
                r.raise_for_status()
            names = sorted(m["name"] for m in r.json().get("models", []) if "embed" not in m["name"])
        except (httpx.HTTPError, ValueError, KeyError):
            return [], "Ollama is not running. Start it with: ollama serve"
        return names, "Runs on this computer. Free; data stays here." if names else "No model is downloaded in Ollama."

    async def save(self, choice: ModelChoice, who: Actor) -> dict[str, Any]:
        view = await self.overview()
        row = next(c for c in view["connections"] if c["id"] == choice.connection)
        if not row["ready"]:
            raise ConflictError(f"{row['name']} is not ready: {row['detail']}")
        if row["models"] and choice.model not in row["models"]:
            raise ConflictError(f"{choice.model} is not available on {row['name']}")
        await self._store.save_setting(KEY, choice.model_dump(), who.id)
        await self._audit.record(who, "ai_model.change", choice.connection, choice.model_dump())
        return {**view, "current": choice.model_dump(), "saved": True}

    async def connect(self, connection: str, who: Actor) -> dict[str, Any]:
        engine = ENGINES.get(connection)
        if engine is None:
            raise ConflictError("Only subscriptions have a sign-in")
        try:
            await self._bridge.call("POST", "/connect", {"engine": engine})
        except (LLMUnavailable, LLMError) as exc:
            raise ConflictError(str(exc)) from None
        await self._audit.record(who, "ai_model.connect", connection)
        return {"started": True}

    async def test(self, who: Actor) -> dict[str, Any]:
        router = await self.router()
        router.max_retries = 0
        spec = router.default
        if spec.startswith("rules:"):
            return {"ok": True, "model": spec, "ms": 0, "answer": "Rules only: there is no model to test."}
        request = LLMRequest(
            system="You diagnose IT faults. Answer in one short sentence.",
            messages=[{"role": "user", "content": "A service uses 20 of 20 database connections. Most likely cause?"}],
            schema=_Probe, max_tokens=1000, effort="low",
        )  # fmt: skip
        start = time.perf_counter()
        ok, answer = True, ""
        try:
            answer = (await router.complete("connection_test", Task.SUMMARY, request)).output.cause
        except (LLMError, LLMUnavailable, LLMInvalidOutput, LLMRefusal, httpx.HTTPError) as exc:
            ok, answer = False, str(exc)
        await self._audit.record(who, "ai_model.test", spec, {"ok": ok})
        return {"ok": ok, "model": spec, "ms": round((time.perf_counter() - start) * 1000), "answer": answer}
