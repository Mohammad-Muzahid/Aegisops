"""Repository tools: structure, search, read a file."""

import asyncio
from typing import Any

from mcp.server.mcpserver import MCPServer

from aegisops_mcp.core.config import get_settings
from aegisops_mcp.core.permissions import Permission, annotations
from aegisops_mcp.core.sandbox import resolve_repo
from aegisops_mcp.services import repository as svc


def register(mcp: MCPServer) -> None:
    def _repo_structure_sync(repo: str = ".") -> dict[str, Any]:
        """File count, languages, top-level folders and key files of a repository."""
        s = get_settings()
        return svc.structure(resolve_repo(repo, s), s)

    @mcp.tool(annotations=annotations("repo_structure", Permission.READ_ONLY, "Repository structure"))
    async def repo_structure(repo: str = ".") -> dict[str, Any]:
        """File count, languages, top-level folders and key files of a repository."""
        return await asyncio.to_thread(_repo_structure_sync, repo=repo)

    def _code_search_sync(
        pattern: str, regex: bool = False, suffix: str | None = None, repo: str = "."
    ) -> dict[str, Any]:
        """Lines matching a text (or regular expression) across source files. suffix: e.g. ".py"."""
        s = get_settings()
        return svc.search(resolve_repo(repo, s), s, pattern, regex, suffix)

    @mcp.tool(annotations=annotations("code_search", Permission.READ_ONLY, "Search code"))
    async def code_search(
        pattern: str, regex: bool = False, suffix: str | None = None, repo: str = "."
    ) -> dict[str, Any]:
        """Lines matching a text (or regular expression) across source files. suffix: e.g. ".py"."""
        return await asyncio.to_thread(_code_search_sync, repo=repo, pattern=pattern, regex=regex, suffix=suffix)

    def _read_file_sync(path: str, start: int = 1, end: int | None = None, repo: str = ".") -> dict[str, Any]:
        """Lines of one file (at most 500 per call). Files that may hold secrets are refused."""
        s = get_settings()
        return svc.read_file(resolve_repo(repo, s), s, path, start, end)

    @mcp.tool(annotations=annotations("read_file", Permission.READ_ONLY, "Read a file"))
    async def read_file(path: str, start: int = 1, end: int | None = None, repo: str = ".") -> dict[str, Any]:
        """Lines of one file (at most 500 per call). Files that may hold secrets are refused."""
        return await asyncio.to_thread(_read_file_sync, repo=repo, path=path, start=start, end=end)
