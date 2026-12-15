"""Security tools: secrets (masked), Semgrep, dependencies, known vulnerabilities."""

import asyncio
from typing import Any

import httpx
from mcp.server.mcpserver import MCPServer

from aegisops_mcp.core.config import get_settings
from aegisops_mcp.core.permissions import Permission, annotations
from aegisops_mcp.core.sandbox import resolve_repo
from aegisops_mcp.services import security as svc


def register(mcp: MCPServer) -> None:
    def _secret_scan_sync(repo: str = ".") -> dict[str, Any]:
        """Possible secrets in source files: type, file and line, with a masked preview only."""
        s = get_settings()
        return svc.find_secrets(resolve_repo(repo, s), s)

    @mcp.tool(annotations=annotations("secret_scan", Permission.ANALYSIS, "Find secrets"))
    async def secret_scan(repo: str = ".") -> dict[str, Any]:
        """Possible secrets in source files: type, file and line, with a masked preview only."""
        return await asyncio.to_thread(_secret_scan_sync, repo=repo)

    def _semgrep_scan_sync(config: str = "local", repo: str = ".") -> dict[str, Any]:
        """Semgrep findings. config: "local" (bundled offline rules) or a registry ruleset like "p/python"."""
        s = get_settings()
        return svc.semgrep(resolve_repo(repo, s), s, config)

    @mcp.tool(annotations=annotations("semgrep_scan", Permission.ANALYSIS, "Static security analysis"))
    async def semgrep_scan(config: str = "local", repo: str = ".") -> dict[str, Any]:
        """Semgrep findings. config: "local" (bundled offline rules) or a registry ruleset like "p/python"."""
        return await asyncio.to_thread(_semgrep_scan_sync, repo=repo, config=config)

    def _dependencies_sync(repo: str = ".") -> list[dict[str, str]]:
        """Declared dependencies from pyproject.toml, requirements*.txt and package.json."""
        return svc.dependencies(resolve_repo(repo, get_settings()))

    @mcp.tool(annotations=annotations("dependencies", Permission.READ_ONLY, "Dependencies"))
    async def dependencies(repo: str = ".") -> list[dict[str, str]]:
        """Declared dependencies from pyproject.toml, requirements*.txt and package.json."""
        return await asyncio.to_thread(_dependencies_sync, repo=repo)

    def _dependency_vulnerabilities_sync(repo: str = ".") -> dict[str, Any]:
        """Known vulnerabilities (OSV database) for dependencies pinned to an exact version."""
        with httpx.Client() as client:
            return svc.vulnerabilities(svc.dependencies(resolve_repo(repo, get_settings())), client)

    @mcp.tool(annotations=annotations("dependency_vulnerabilities", Permission.ANALYSIS, "Vulnerable packages"))
    async def dependency_vulnerabilities(repo: str = ".") -> dict[str, Any]:
        """Known vulnerabilities (OSV database) for dependencies pinned to an exact version."""
        return await asyncio.to_thread(_dependency_vulnerabilities_sync, repo=repo)
