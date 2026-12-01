"""Contract tests: the public surface other systems depend on must not change by accident.

Two contracts are pinned as snapshots next to this file:
- api_contract.json: every API route (method + path) with the fields of its request and response bodies,
  taken from the OpenAPI schema the dashboard and clients are built against.
- mcp_contract.json: every MCP tool with its permission class (read_only, analysis, modification). A tool that
  silently moves to a stronger class would bypass the approval rules, so this is a safety contract too.

An intended change: regenerate with `AEGISOPS_UPDATE_CONTRACTS=1 uv run pytest tests/contract` and review the diff.
"""

import asyncio
import json
import os
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from aegisops.core.config import Settings
from aegisops.main import create_app

HERE = Path(__file__).parent
UPDATE = os.environ.get("AEGISOPS_UPDATE_CONTRACTS") == "1"


def _fields(spec: dict[str, Any], schema: dict[str, Any] | None) -> list[str]:
    """Top-level field names of a schema, following $ref, list items and generic Page[...] wrappers."""
    if not schema:
        return []
    if "$ref" in schema:
        schema = spec["components"]["schemas"][schema["$ref"].rsplit("/", 1)[1]]
    if schema.get("type") == "array":
        return [f"[]{f}" for f in _fields(spec, schema.get("items"))]
    return sorted(schema.get("properties", {}))


def _api_contract(settings: Settings) -> dict[str, Any]:
    with TestClient(create_app(settings)) as c:
        spec = c.get("/openapi.json").json()
    out: dict[str, Any] = {}
    for path, ops in sorted(spec["paths"].items()):
        for method, op in sorted(ops.items()):
            body = op.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema")
            ok = next((r for code, r in op.get("responses", {}).items() if code.startswith("2")), {})
            response = ok.get("content", {}).get("application/json", {}).get("schema")
            out[f"{method.upper()} {path}"] = {"request": _fields(spec, body), "response": _fields(spec, response)}
    return out


def _mcp_contract() -> dict[str, str]:
    from aegisops_mcp.core.permissions import REGISTRY
    from aegisops_mcp.server import mcp

    tools = asyncio.run(mcp.list_tools())
    return {t.name: str(getattr(REGISTRY.get(t.name), "value", REGISTRY.get(t.name))) for t in tools}


def _check(name: str, actual: dict[str, Any]) -> None:
    path = HERE / name
    if UPDATE or not path.exists():
        path.write_text(json.dumps(actual, indent=1, sort_keys=True) + "\n")
    expected = json.loads(path.read_text())
    added, removed = sorted(set(actual) - set(expected)), sorted(set(expected) - set(actual))
    changed = sorted(k for k in set(actual) & set(expected) if actual[k] != expected[k])
    assert not (added or removed or changed), f"{name} changed: added={added} removed={removed} changed={changed}"


def test_api_contract(settings: Settings) -> None:
    _check("api_contract.json", _api_contract(settings))


def test_mcp_tool_contract() -> None:
    contract = _mcp_contract()
    assert all(v in {"read_only", "analysis", "modification"} for v in contract.values()), contract
    _check("mcp_contract.json", contract)
