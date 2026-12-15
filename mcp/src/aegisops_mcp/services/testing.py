"""Testing intelligence: discover tests, find the tests affected by changed files, and (only when switched
on) run selected tests with a timeout.

Running tests executes the repository's code, so `run_tests` is refused unless AEGISOPS_MCP_ALLOW_TEST_RUN
is true, and it is limited to the allowed roots.
"""

import importlib.util
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import networkx as nx

from aegisops_mcp.core.config import McpSettings
from aegisops_mcp.core.errors import ToolError
from aegisops_mcp.services.graphs import Graphs
from aegisops_mcp.services.python_index import CodeIndex
from aegisops_mcp.services.test_commands import plan

_TARGET = re.compile(r"^[\w.@(\[][\w./@()\[\]-]*(::[\w\[\]-]+)*$")  # never starts with "-": that would be an option


def discover(index: CodeIndex) -> dict[str, Any]:
    tests = [s for s in index.symbols.values() if s.is_test and s.kind in ("function", "method")]
    files: dict[str, int] = {}
    for t in tests:
        files[t.file] = files.get(t.file, 0) + 1
    return {"tests": len(tests), "files": dict(sorted(files.items()))}


def reached_by_tests(index: CodeIndex, graphs: Graphs) -> dict[str, int]:
    """How many functions a test calls, directly or through others. Read from the code; no test is run."""
    seen = {q for q in graphs.calls if index.symbols[q].is_test or index.modules[index.symbols[q].module].is_test}
    todo = list(seen)
    while todo:
        for called in graphs.calls.successors(todo.pop()):
            if called not in seen:
                seen.add(called)
                todo.append(called)
    functions = [
        s.qualname for s in index.symbols.values()
        if s.kind in ("function", "method") and not s.is_test and not index.modules[s.module].is_test
    ]  # fmt: skip
    return {"functions": len(functions), "reached": sum(q in seen for q in functions)}


def impacted_tests(index: CodeIndex, graphs: Graphs, changed: list[str]) -> dict[str, Any]:
    """Tests that call a function defined in, or import a module from, any changed file."""
    changed_set = {c.strip("/") for c in changed}
    changed_symbols = {q for q, s in index.symbols.items() if s.file in changed_set and s.kind != "module"}
    changed_modules = {m.name for m in index.modules.values() if m.file in changed_set}
    hits: dict[str, set[str]] = {}
    for q in changed_symbols:
        if q in graphs.calls:
            for caller in nx.ancestors(graphs.calls, q):
                if index.symbols[caller].is_test:
                    hits.setdefault(index.symbols[caller].file, set()).add(f"calls {q}")
    for mod in index.modules.values():
        if mod.is_test and mod.name in graphs.imports:
            reached = nx.descendants(graphs.imports, mod.name) & changed_modules
            for m in reached:
                hits.setdefault(mod.file, set()).add(f"imports {m}")
    test_files = {m.file for m in index.modules.values() if m.is_test}
    for t in changed_set & test_files:
        hits.setdefault(t, set()).add("test file changed")
    covered: set[str] = set()
    for reasons in hits.values():
        for reason in reasons:
            target = reason.split(" ", 1)[-1]
            if target in index.symbols:
                covered.add(index.symbols[target].file)
    code_files = {m.file for m in index.modules.values()}
    untested = sorted((changed_set - test_files - covered) & code_files)
    return {
        "changed_files": sorted(changed_set),
        "tests": [{"file": f, "why": sorted(why)} for f, why in sorted(hits.items())],
        "untested_changes": untested,
    }


def run_tests(repo: Path, settings: McpSettings, targets: list[str]) -> dict[str, Any]:
    if not settings.allow_test_run:
        raise ToolError("Running tests is switched off (AEGISOPS_MCP_ALLOW_TEST_RUN=false): it executes code")
    for t in targets:
        if not _TARGET.match(t) or ".." in t:
            raise ToolError(f"Invalid test target: {t!r}")
    outcomes = [_run(folder, _python(folder, command), settings) for folder, command in plan(repo, targets)]
    worst = max(outcomes, key=lambda o: abs(o["exit_code"]), default=None)
    if worst is None:
        raise ToolError("Give at least one test file")
    return {"exit_code": worst["exit_code"], "passed": worst["exit_code"] == 0,
            "summary": "; ".join(o["summary"] for o in outcomes), "output_tail": "\n".join(o["tail"] for o in outcomes)}  # fmt: skip


def _python(folder: Path, command: list[str]) -> list[str]:
    """pytest from the project's own environment; this server's environment does not have the project's packages."""
    if command[0] != "pytest":
        return command
    rest = ["-q", "-x", "-p", "no:cacheprovider", *command[1:]]
    if (folder / "uv.lock").exists():
        return ["uv", "run", "pytest", *rest]
    own = folder / ".venv" / "bin" / "python"
    here = sys.executable if importlib.util.find_spec("pytest") else "python3"
    return [str(own) if own.exists() else here, "-m", "pytest", *rest]


def _run(folder: Path, command: list[str], settings: McpSettings) -> dict[str, Any]:
    try:
        done = subprocess.run(  # noqa: S603
            command,
            cwd=folder,
            capture_output=True,
            text=True,
            timeout=settings.command_timeout_s * 5,
            check=False,
        )
    except FileNotFoundError:
        raise ToolError(f"{command[0]} is not installed on this computer") from None
    except subprocess.TimeoutExpired:
        raise ToolError("The tests took too long and were stopped") from None
    text = re.sub(r"\x1b\[[0-9;]*m", "", done.stdout + done.stderr)
    summary = next((ln for ln in reversed(text.splitlines()) if re.search(r"pass|fail|error", ln)), "")
    return {"exit_code": done.returncode, "summary": summary.strip("= "), "tail": text[-3000:]}
