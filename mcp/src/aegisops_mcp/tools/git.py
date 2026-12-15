"""Git tools (read-only)."""

import asyncio
from typing import Any

from mcp.server.mcpserver import MCPServer

from aegisops_mcp.core.config import get_settings
from aegisops_mcp.core.permissions import Permission, annotations
from aegisops_mcp.core.sandbox import resolve_file, resolve_repo
from aegisops_mcp.services import git_intel


def register(mcp: MCPServer) -> None:
    def _git_recent_commits_sync(limit: int = 20, path: str | None = None, repo: str = ".") -> list[dict[str, Any]]:
        """Newest commits with author, date, subject and lines changed; optionally only those touching `path`."""
        s = get_settings()
        root = resolve_repo(repo, s)
        rel = str(resolve_file(root, path).relative_to(root)) if path else None
        return git_intel.recent_commits(root, s.command_timeout_s, limit, rel)

    @mcp.tool(annotations=annotations("git_recent_commits", Permission.READ_ONLY, "Recent commits"))
    async def git_recent_commits(limit: int = 20, path: str | None = None, repo: str = ".") -> list[dict[str, Any]]:
        """Newest commits with author, date, subject and lines changed; optionally only those touching `path`."""
        return await asyncio.to_thread(_git_recent_commits_sync, repo=repo, limit=limit, path=path)

    def _git_changed_files_sync(base: str, head: str = "HEAD", repo: str = ".") -> list[dict[str, Any]]:
        """Files changed between two references (branches, tags or commits), with status and line counts."""
        s = get_settings()
        return git_intel.changed_files(resolve_repo(repo, s), s.command_timeout_s, base, head)

    @mcp.tool(annotations=annotations("git_changed_files", Permission.READ_ONLY, "Changed files"))
    async def git_changed_files(base: str, head: str = "HEAD", repo: str = ".") -> list[dict[str, Any]]:
        """Files changed between two references (branches, tags or commits), with status and line counts."""
        return await asyncio.to_thread(_git_changed_files_sync, repo=repo, base=base, head=head)

    def _git_commit_sync(ref: str = "HEAD", include_diff: bool = False, repo: str = ".") -> dict[str, Any]:
        """One commit: author, message, files; with include_diff the patch (truncated to 20,000 characters)."""
        s = get_settings()
        root = resolve_repo(repo, s)
        detail = git_intel.commit_detail(root, s.command_timeout_s, ref)
        if include_diff:
            detail["diff"] = git_intel.diff_text(root, s.command_timeout_s, ref)
        return detail

    @mcp.tool(annotations=annotations("git_commit", Permission.READ_ONLY, "Commit detail"))
    async def git_commit(ref: str = "HEAD", include_diff: bool = False, repo: str = ".") -> dict[str, Any]:
        """One commit: author, message, files; with include_diff the patch (truncated to 20,000 characters)."""
        return await asyncio.to_thread(_git_commit_sync, repo=repo, ref=ref, include_diff=include_diff)
