"""The AI bridge must never give the model tools, never leak keys, and never answer without the token."""

import importlib.util
import json
import subprocess
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest
from pydantic import BaseModel

from aegisops.llm.base import LLMError, LLMInvalidOutput, LLMRequest, LLMUnavailable
from aegisops.llm.providers.subscription import Bridge, SubscriptionProvider

spec = importlib.util.spec_from_file_location("ai_bridge", Path(__file__).parents[3] / "scripts" / "ai_bridge.py")
assert spec and spec.loader
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)


class Cause(BaseModel):
    cause: str
    note: str = ""


def test_models_run_without_tools_or_keys(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "must-not-pass")
    assert not [k for k in bridge.environment() if "KEY" in k or "AEGISOPS" in k]
    cmd = bridge.claude_command("claude", "claude-opus-5-5", "sys", {})
    assert cmd[cmd.index("--tools") + 1] == "" and "--strict-mcp-config" in cmd
    codex = bridge.codex_command("codex", "default", "work")
    assert "shell_tool" in codex and codex[codex.index("--sandbox") + 1] == "read-only" and "--model" not in codex


def test_strict_schema_closes_nested_objects():
    out = bridge.strict(Cause.model_json_schema())
    assert out["required"] == ["cause", "note"] and out["additionalProperties"] is False
    assert "default" not in out["properties"]["note"]


@pytest.mark.parametrize("body", [{"engine": "sh", "model": "x"}, {"engine": "claude", "model": "--tools=Bash"}])
def test_unknown_engine_or_option_like_model_is_refused(body):
    with pytest.raises(bridge.BridgeError):
        bridge.complete({**body, "system": "s", "prompt": "p", "schema": {}})


def test_claude_error_is_reported():
    done = subprocess.CompletedProcess([], 1, json.dumps({"is_error": True, "result": "usage limit"}), "")
    with pytest.raises(bridge.BridgeError, match="usage limit"):
        bridge.claude_answer(done)


def test_server_needs_the_token():
    bridge.Handler.secret = "right"  # noqa: S105
    server = ThreadingHTTPServer(("127.0.0.1", 0), bridge.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with pytest.raises(urllib.error.HTTPError) as err:
            urllib.request.urlopen(f"http://127.0.0.1:{server.server_port}/status", timeout=5)
        assert err.value.code == 401
    finally:
        server.shutdown()
        server.server_close()


def _provider(tmp_path, code, body):
    (tmp_path / "token").write_text("t")
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(code, json=body)))
    return SubscriptionProvider("claude_subscription", "claude", Bridge("http://b", str(tmp_path / "token"), client))


async def test_provider_maps_answers_and_errors(tmp_path):
    req = LLMRequest(system="s", messages=[{"role": "user", "content": "q"}], schema=Cause)
    ok = await _provider(tmp_path, 200, {"output": {"cause": "x"}, "tokens_in": 5, "tokens_out": 2}).complete("m", req)
    assert ok.output.cause == "x" and ok.usage.cost_usd == 0 and ok.usage.tokens_in == 5
    for code, body, error in [(502, {"error": "busy"}, LLMError), (503, {"error": "signed out"}, LLMUnavailable),
                              (200, {"output": {}}, LLMInvalidOutput)]:  # fmt: skip
        with pytest.raises(error):
            await _provider(tmp_path, code, body).complete("m", req)
