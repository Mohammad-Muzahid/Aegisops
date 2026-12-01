"""Read-only GitHub client (REST). Uses GITHUB_TOKEN from the environment when present; public repositories
work without one (with GitHub's lower rate limit). The token is never logged or returned."""

import os
import re
from typing import Any

import httpx

from aegisops_mcp.core.errors import ToolError, UnavailableError

_REPO = re.compile(r"^[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}$")


class GitHub:
    def __init__(self, api: str, client: httpx.Client | None = None) -> None:
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "aegisops-mcp"}
        if token := os.environ.get("GITHUB_TOKEN"):
            headers["Authorization"] = f"Bearer {token}"
        self._client = client or httpx.Client(base_url=api, headers=headers, timeout=20)

    def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        try:
            r = self._client.get(path, params=params)
        except httpx.HTTPError as exc:
            raise UnavailableError(f"GitHub could not be reached: {exc}") from None
        if r.status_code == 404:
            raise ToolError("Repository not found (or private without a token)")
        if r.status_code in (401, 403):
            raise UnavailableError(f"GitHub refused the request ({r.status_code}): token missing or rate limit")
        r.raise_for_status()
        return r.json()

    @staticmethod
    def check(repo: str) -> str:
        if not _REPO.match(repo):
            raise ToolError("Give the repository as owner/name")
        return repo

    def pull_requests(self, repo: str, state: str = "open", limit: int = 20) -> list[dict[str, Any]]:
        if state not in ("open", "closed", "all"):
            raise ToolError("state must be open, closed or all")
        rows = self._get(f"/repos/{self.check(repo)}/pulls", {"state": state, "per_page": min(limit, 100)})
        return [
            {"number": p["number"], "title": p["title"], "author": p["user"]["login"], "state": p["state"],
             "created": p["created_at"], "merged": p.get("merged_at"), "url": p["html_url"]}
            for p in rows
        ]  # fmt: skip

    def commits(self, repo: str, limit: int = 20) -> list[dict[str, Any]]:
        rows = self._get(f"/repos/{self.check(repo)}/commits", {"per_page": min(limit, 100)})
        return [
            {"sha": c["sha"][:7], "message": c["commit"]["message"].splitlines()[0],
             "author": c["commit"]["author"]["name"], "date": c["commit"]["author"]["date"]}
            for c in rows
        ]  # fmt: skip

    def workflow_runs(self, repo: str, limit: int = 10) -> list[dict[str, Any]]:
        data = self._get(f"/repos/{self.check(repo)}/actions/runs", {"per_page": min(limit, 100)})
        return [
            {"id": r["id"], "workflow": r["name"], "branch": r["head_branch"], "commit": r["head_sha"][:7],
             "status": r["status"], "conclusion": r["conclusion"], "created": r["created_at"]}
            for r in data.get("workflow_runs", [])
        ]  # fmt: skip
