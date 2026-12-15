"""The project dashboard: `aegisops-dashboard open` shows the current project in its own desktop window.

The page (dashboard.html) is handed to the window as text and calls `Api` directly, inside one process. There is no web
server, port or address, so no other program or website can reach it. Everything here only reads.
"""

import argparse
import os
import subprocess
import sys
import threading
from collections.abc import Callable
from functools import wraps
from importlib.resources import files
from pathlib import Path
from typing import Any

import httpx

from aegisops_mcp.adapters import git
from aegisops_mcp.core import config
from aegisops_mcp.core.config import McpSettings
from aegisops_mcp.core.errors import ToolError
from aegisops_mcp.services import git_intel, graphs, repository, security, test_commands, testing
from aegisops_mcp.services.cache import Analysis, analysis

READY = "aegisops-window-ready"
MAX_ROWS = 40


def _answer(method: Callable[..., Any]) -> Callable[..., dict[str, Any]]:
    """The page gets {"data": …} or {"error": …}; a failure is shown, never swallowed."""

    @wraps(method)
    def call(*args: Any) -> dict[str, Any]:
        try:
            return {"data": method(*args)}
        except ToolError as exc:
            return {"error": str(exc)}
        except Exception as exc:
            return {"error": f"{type(exc).__name__}: {exc}"}

    return call


class Api:
    """What the page may call. Public methods are visible to the page; everything else starts with an underscore."""

    def __init__(self, repo: Path, settings: McpSettings) -> None:
        self._repo, self._settings = repo, settings
        self._lock = threading.Lock()  # the page asks for several things at once; index the project only once

    def _analysis(self) -> Analysis:
        with self._lock:
            return analysis(self._repo, self._settings)

    @_answer
    def overview(self) -> dict[str, Any]:
        found = self._analysis()
        index, calls = found.index, found.graphs.calls
        used = sorted(
            ((sum(not index.symbols[c].is_test for c in calls.predecessors(q)), q) for q in calls
             if index.symbols[q].kind != "module" and not index.symbols[q].is_test),
            key=lambda x: (-x[0], x[1]),
        )  # fmt: skip
        return {
            **repository.structure(self._repo, self._settings),
            "functions": sum(s.kind in ("function", "method") for s in index.symbols.values()),
            "tests": testing.discover(index)["tests"],
            "tested": testing.reached_by_tests(index, found.graphs),
            "architecture": graphs.architecture(index, found.graphs),
            "most_called": [{"name": q, "callers": n, "file": index.symbols[q].file} for n, q in used[:10] if n],
        }

    @_answer
    def packages(self) -> dict[str, Any]:
        found = self._analysis()
        return graphs.package_map(found.index, found.graphs)

    @_answer
    def symbols(self, text: str) -> list[dict[str, Any]]:
        """Functions, methods and classes whose name contains `text`; the closest names first."""
        wanted = str(text).strip().lower()
        if not wanted:
            return []
        hits = [
            s for s in self._analysis().index.symbols.values()
            if s.kind in ("function", "method", "class") and not s.is_test and wanted in s.qualname.lower()
        ]  # fmt: skip

        def rank(qualname: str) -> tuple[int, int, str]:
            last = qualname.rsplit(".", 1)[-1].lower()
            return (0 if last == wanted else 1 if last.startswith(wanted) else 2 if wanted in last else 3,
                    len(last), qualname)  # fmt: skip

        hits.sort(key=lambda s: rank(s.qualname))
        return [{"name": s.qualname, "kind": s.kind, "file": s.file, "line": s.line} for s in hits[:MAX_ROWS]]

    @_answer
    def impact(self, symbol: str) -> dict[str, Any]:
        found = self._analysis()
        return graphs.impact(found.index, found.graphs, str(symbol))

    @_answer
    def changes(self) -> dict[str, Any]:
        """Files changed since the last commit, the tests that cover them, and how to run those tests."""
        changed = git_intel.uncommitted_files(self._repo, self._settings.command_timeout_s)
        found = self._analysis()
        result = testing.impacted_tests(found.index, found.graphs, changed)
        tests = [t["file"] for t in result["tests"]]
        code = {m.file for m in found.index.modules.values()}
        result["other_files"] = sum(f not in code for f in result["changed_files"])
        return {**result, "commands": test_commands.commands(self._repo, tests) if tests else []}

    @_answer
    def secrets(self) -> dict[str, Any]:
        return security.find_secrets(self._repo, self._settings)

    @_answer
    def semgrep(self) -> dict[str, Any]:
        """Risky code patterns, with the rules that come with AegisOps (offline)."""
        return security.semgrep(self._repo, self._settings)

    @_answer
    def dependencies(self) -> list[dict[str, str]]:
        return security.dependencies(self._repo)

    @_answer
    def vulnerabilities(self) -> dict[str, Any]:
        """Sends package names and versions to the public OSV database, so the page asks only on a click."""
        with httpx.Client() as client:
            return security.vulnerabilities(security.dependencies(self._repo), client)

    @_answer
    def commits(self) -> list[dict[str, Any]]:
        return git_intel.recent_commits(self._repo, self._settings.command_timeout_s, MAX_ROWS)

    @_answer
    def activity(self) -> list[dict[str, Any]]:
        return git_intel.commits_per_day(self._repo, self._settings.command_timeout_s)

    @_answer
    def project(self) -> dict[str, str]:
        try:
            branch = git.run(self._repo, ["branch", "--show-current"], self._settings.command_timeout_s).strip()
        except ToolError:
            branch = ""  # not a Git project
        return {"name": self._repo.name, "path": str(self._repo), "branch": branch}


def page() -> str:
    return files("aegisops_mcp").joinpath("dashboard.html").read_text(encoding="utf-8")


def project_settings(repo: Path) -> McpSettings:
    return McpSettings(roots=[repo], _env_file=None)  # a project's own .env must not change what is read


def show(repo: Path) -> None:
    """Opens the window and stays until it is closed."""
    import webview  # noqa: PLC0415  (only installed with the "dashboard" extra)

    window = webview.create_window(f"AegisOps: {repo.name}", html=page(), js_api=Api(repo, project_settings(repo)),
                                   width=1400, height=920, min_size=(420, 520), text_select=True)  # fmt: skip

    def ready() -> None:
        print(READY, flush=True)
        quiet = os.open(os.devnull, os.O_WRONLY)  # the terminal that started this is free again
        os.dup2(quiet, 1)
        os.dup2(quiet, 2)

    window.events.loaded += ready
    webview.start()


def launch(repo: Path) -> None:
    """Starts the window in its own process, so the terminal stays usable and can be closed."""
    # -I: the project folder is not on Python's path, so a file in it named like a module is never run
    command = [sys.executable, "-I", "-m", "aegisops_mcp.dashboard", "window", "--repo", str(repo)]
    detach: dict[str, Any] = {"start_new_session": True}
    if sys.platform == "win32":
        detach = {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP}
    child = subprocess.Popen(  # noqa: S603
        command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace", **detach,
    )  # fmt: skip
    said: list[str] = []
    assert child.stdout is not None  # noqa: S101
    for line in child.stdout:
        if line.strip() == READY:
            print(f"AegisOps dashboard opened for {repo}")
            return
        said.append(line.rstrip())
    raise SystemExit("The dashboard window could not open:\n" + "\n".join(said[-5:] or ["no message"]))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="aegisops-dashboard", description="Shows a project in the AegisOps window")
    parser.add_argument("command", nargs="?", choices=["open", "window"], default="open",
                        help="open (default): open the window; window: the same, but the terminal waits for it")  # fmt: skip
    parser.add_argument("--repo", type=Path, default=Path.cwd(), help="project folder (default: the current folder)")
    args = parser.parse_args(argv)
    repo = args.repo.expanduser().resolve()
    if not repo.is_dir():
        raise SystemExit(f"{repo} is not a folder")
    try:
        import webview  # noqa: F401, PLC0415
    except ImportError:
        from aegisops_mcp.cli import requirement  # noqa: PLC0415

        raise SystemExit(f'The window is not installed yet. Run:\n  uv tool install "{requirement()}"') from None
    config.McpSettings.model_config["env_file"] = None
    show(repo) if args.command == "window" else launch(repo)


if __name__ == "__main__":
    main()
