import json
import os
import sys

from mcp.client.stdio import StdioServerParameters, stdio_client

from aegisops_mcp.core.permissions import REGISTRY, Permission
from aegisops_mcp.server import mcp, server_info
from mcp import ClientSession
from tests.conftest import FIXTURES

CHANGING = {"restart_service", "rollback_deployment", "scale_service", "clear_fault"}


def test_every_tool_has_a_permission_class_and_only_simulation_actions_change_things():
    assert server_info()["name"] == "aegisops-mcp"
    changing = {name for name, p in REGISTRY.items() if p not in (Permission.READ_ONLY, Permission.ANALYSIS)}
    assert changing == CHANGING
    assert all(REGISTRY[n] is Permission.MODIFICATION for n in CHANGING)  # nothing DESTRUCTIVE ships
    assert len(REGISTRY) >= 30


async def test_tools_are_registered_with_hints():
    tools = {t.name: t for t in await mcp.list_tools()}
    assert set(REGISTRY) == set(tools)
    assert tools["impact_analysis"].annotations.read_only_hint is True
    assert tools["restart_service"].annotations.read_only_hint is False


async def test_a_real_mcp_client_can_call_impact_analysis_over_stdio():
    env = {**os.environ, "AEGISOPS_MCP_ROOTS": json.dumps([str(FIXTURES)])}
    params = StdioServerParameters(command=sys.executable, args=["-m", "aegisops_mcp.server"], env=env)
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        result = await session.call_tool("impact_analysis", {"repo": "shop", "symbol": "authenticate_user"})
        data = json.loads(result.content[0].text)
        assert {e["route"] for e in data["affected_endpoints"]} == {"POST /login", "GET /orders"}
        refused = await session.call_tool("read_file", {"repo": "shop", "path": "../../conftest.py"})
        assert refused.is_error
