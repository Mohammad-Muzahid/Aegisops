import json
import os
import sys

from mcp.client.stdio import StdioServerParameters, stdio_client

from aegisops_mcp.core.config import McpSettings
from aegisops_mcp.core.permissions import REGISTRY, Permission
from aegisops_mcp.server import _DEMO, mcp, project_server
from mcp import ClientSession
from tests.conftest import FIXTURES

CHANGING = {"restart_service", "rollback_deployment", "scale_service", "clear_fault"}


def test_every_tool_has_a_permission_class_and_only_simulation_actions_change_things():
    changing = {name for name, p in REGISTRY.items() if p not in (Permission.READ_ONLY, Permission.ANALYSIS)}
    assert changing == CHANGING
    assert all(REGISTRY[n] is Permission.MODIFICATION for n in CHANGING)  # nothing DESTRUCTIVE ships
    assert len(REGISTRY) >= 30


async def test_tools_are_registered_with_hints():
    tools = {t.name: t for t in await mcp.list_tools()}
    assert set(REGISTRY) == set(tools)
    assert tools["impact_analysis"].annotations.read_only_hint is True
    assert tools["restart_service"].annotations.read_only_hint is False


async def test_a_project_gets_only_tools_that_cannot_change_anything(settings):
    async def names(s, demo=False):
        return {t.name for t in await project_server(s, demo).list_tools()}

    plain = await names(settings)
    assert {"impact_analysis", "secret_scan", "git_recent_commits", "server_info"} <= plain
    assert not plain & (CHANGING | _DEMO | {"metrics_query", "logs_search", "traces_slowest", "run_tests"})
    configured = McpSettings(roots=settings.roots, prometheus_url="http://prometheus:9090", _env_file=None)
    assert await names(configured) - plain == {"metrics_query", "metrics_range"}
    demo = await names(settings, demo=True)
    assert demo >= _DEMO and not demo & CHANGING


async def test_a_real_mcp_client_can_call_impact_analysis_over_stdio():
    env = {**os.environ, "AEGISOPS_MCP_ROOTS": json.dumps([str(FIXTURES)])}
    params = StdioServerParameters(command=sys.executable, args=["-m", "aegisops_mcp.cli"], env=env)
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        result = await session.call_tool("impact_analysis", {"repo": "shop", "symbol": "authenticate_user"})
        data = json.loads(result.content[0].text)
        assert {e["route"] for e in data["affected_endpoints"]} == {"POST /login", "GET /orders"}
        refused = await session.call_tool("read_file", {"repo": "shop", "path": "../../conftest.py"})
        assert refused.is_error


async def test_server_reads_only_the_project_and_ignores_its_env_file(tmp_path):
    (tmp_path / "app.py").write_text("def hello():\n    return 1\n")
    (tmp_path / ".env").write_text('AEGISOPS_MCP_ROOTS=["/"]\nAEGISOPS_MCP_ALLOW_TEST_RUN=true\n')
    env = {k: v for k, v in os.environ.items() if not k.startswith("AEGISOPS_MCP_")}
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "aegisops_mcp.cli", "serve", "--repo", str(tmp_path)], env=env
    )
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        found = await session.call_tool("symbol_search", {"name": "hello"})  # no `repo` needed
        assert json.loads(found.content[0].text)["python"][0]["file"] == "app.py"
        assert (await session.call_tool("repo_structure", {"repo": "/etc"})).is_error
        assert "run_tests" not in {t.name for t in (await session.list_tools()).tools}
