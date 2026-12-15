"""Testing tools: discover tests, tests affected by a change, run selected tests (off by default)."""

import asyncio
from typing import Any

from mcp.server.mcpserver import MCPServer

from aegisops_mcp.core.config import get_settings
from aegisops_mcp.core.permissions import Permission, annotations
from aegisops_mcp.core.sandbox import resolve_repo
from aegisops_mcp.services import testing as svc
from aegisops_mcp.services.cache import analysis


def register(mcp: MCPServer) -> None:
    def _test_discovery_sync(repo: str = ".") -> dict[str, Any]:
        """Number of tests and tests per file."""
        s = get_settings()
        return svc.discover(analysis(resolve_repo(repo, s), s).index)

    @mcp.tool(annotations=annotations("test_discovery", Permission.READ_ONLY, "Find tests"))
    async def test_discovery(repo: str = ".") -> dict[str, Any]:
        """Number of tests and tests per file."""
        return await asyncio.to_thread(_test_discovery_sync, repo=repo)

    def _test_impact_sync(changed_files: list[str], repo: str = ".") -> dict[str, Any]:
        """Tests that call or import code in the changed files, and changed files no test covers."""
        s = get_settings()
        a = analysis(resolve_repo(repo, s), s)
        return svc.impacted_tests(a.index, a.graphs, changed_files)

    @mcp.tool(annotations=annotations("test_impact", Permission.ANALYSIS, "Tests affected by a change"))
    async def test_impact(changed_files: list[str], repo: str = ".") -> dict[str, Any]:
        """Tests that call or import code in the changed files, and changed files no test covers."""
        return await asyncio.to_thread(_test_impact_sync, repo=repo, changed_files=changed_files)

    def _run_tests_sync(targets: list[str], repo: str = ".") -> dict[str, Any]:
        """Runs the given pytest targets with a timeout. Refused unless AEGISOPS_MCP_ALLOW_TEST_RUN=true."""
        s = get_settings()
        return svc.run_tests(resolve_repo(repo, s), s, targets)

    @mcp.tool(annotations=annotations("run_tests", Permission.ANALYSIS, "Run tests"))
    async def run_tests(targets: list[str], repo: str = ".") -> dict[str, Any]:
        """Runs the given pytest targets with a timeout. Refused unless AEGISOPS_MCP_ALLOW_TEST_RUN=true."""
        return await asyncio.to_thread(_run_tests_sync, repo=repo, targets=targets)
