"""GitHub tools (read-only REST)."""

import asyncio
from typing import Any

from mcp.server.mcpserver import MCPServer

from aegisops_mcp.adapters.github import GitHub
from aegisops_mcp.core.config import get_settings
from aegisops_mcp.core.permissions import Permission, annotations


def register(mcp: MCPServer) -> None:
    def _github_pull_requests_sync(repository: str, state: str = "open", limit: int = 20) -> list[dict[str, Any]]:
        """Pull requests of owner/name on GitHub."""
        return GitHub(get_settings().github_api).pull_requests(repository, state, limit)

    @mcp.tool(annotations=annotations("github_pull_requests", Permission.READ_ONLY, "Pull requests"))
    async def github_pull_requests(repository: str, state: str = "open", limit: int = 20) -> list[dict[str, Any]]:
        """Pull requests of owner/name on GitHub."""
        return await asyncio.to_thread(_github_pull_requests_sync, repository=repository, state=state, limit=limit)

    def _github_commits_sync(repository: str, limit: int = 20) -> list[dict[str, Any]]:
        """Newest commits of owner/name on GitHub's default branch."""
        return GitHub(get_settings().github_api).commits(repository, limit)

    @mcp.tool(annotations=annotations("github_commits", Permission.READ_ONLY, "GitHub commits"))
    async def github_commits(repository: str, limit: int = 20) -> list[dict[str, Any]]:
        """Newest commits of owner/name on GitHub's default branch."""
        return await asyncio.to_thread(_github_commits_sync, repository=repository, limit=limit)

    def _github_workflow_runs_sync(repository: str, limit: int = 10) -> list[dict[str, Any]]:
        """Recent GitHub Actions runs (CI/CD) of owner/name with their result."""
        return GitHub(get_settings().github_api).workflow_runs(repository, limit)

    @mcp.tool(annotations=annotations("github_workflow_runs", Permission.READ_ONLY, "CI runs"))
    async def github_workflow_runs(repository: str, limit: int = 10) -> list[dict[str, Any]]:
        """Recent GitHub Actions runs (CI/CD) of owner/name with their result."""
        return await asyncio.to_thread(_github_workflow_runs_sync, repository=repository, limit=limit)
