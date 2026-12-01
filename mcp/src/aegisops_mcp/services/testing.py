"""Testing intelligence: discover tests, find the tests affected by changed files, and (only when switched
on) run selected tests with a timeout.

Running tests executes the repository's code, so `run_tests` is refused unless AEGISOPS_MCP_ALLOW_TEST_RUN
is true, and it is limited to the allowed roots.
"""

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

_TARGET = re.compile(r"^[\w./-]+(::[\w\[\]-]+)*$")


def discover(index: CodeIndex) -> dict[str, Any]:
    tests = [s for s in index.symbols.values() if s.is_test and s.kind in ("function", "method")]
    files: dict[str, int] = {}
    for t in tests:
        files[t.file] = files.get(t.file, 0) + 1
    return {"tests": len(tests), "files": dict(sorted(files.items()))}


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
    untested = sorted(f for f in changed_set - test_files - covered if f.endswith(".py"))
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
    command = ["uv", "run", "pytest", "-q", "-x", *targets] if (repo / "uv.lock").exists() else [
        sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", *targets
    ]  # fmt: skip
    try:
        done = subprocess.run(  # noqa: S603
            command,
            cwd=repo,
            capture_output=True,
            text=True,
            timeout=settings.command_timeout_s * 5,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise ToolError("The tests took too long and were stopped") from None
    summary = next((ln for ln in reversed(done.stdout.splitlines()) if re.search(r"passed|failed|error", ln)), "")
    return {"exit_code": done.returncode, "passed": done.returncode == 0, "summary": summary.strip("= "),
            "output_tail": done.stdout[-3000:]}  # fmt: skip
