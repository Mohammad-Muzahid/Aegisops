"""Bare calls in Python: only names Python itself would find."""

from aegisops_mcp.core.config import McpSettings
from aegisops_mcp.services.cache import analysis
from aegisops_mcp.services.python_index import resolve_call


def test_builtins_methods_and_javascript_are_not_targets(tmp_path):
    (tmp_path / "ui.js").write_text("export const len = (a) => a.x\nexport function draw(a) { return len(a) }\n")
    (tmp_path / "worker.py").write_text("class Worker:\n    def join(self):\n        return 1\n")
    (tmp_path / "app.py").write_text(
        "def size(rows):\n    draw(rows)\n    join(rows)\n    return len(rows)\n\n\n"
        "def outer():\n    def flush():\n        return 1\n\n    return flush()\n"
    )
    found = analysis(tmp_path, McpSettings(roots=[tmp_path], _env_file=None))
    calls = found.graphs.calls
    assert list(calls.successors("app.size")) == []
    assert list(calls.successors("app.outer")) == ["app.outer.flush"]
    assert list(calls.predecessors("ui.len")) == ["ui.draw"]


def test_a_star_import_still_finds_the_one_function(tmp_path):
    (tmp_path / "helpers.py").write_text("def clean(x):\n    return x\n")
    (tmp_path / "app.py").write_text("from helpers import *\n\n\ndef run(x):\n    return clean(x)\n")
    index = analysis(tmp_path, McpSettings(roots=[tmp_path], _env_file=None)).index
    assert resolve_call(index, index.symbols["app.run"], "clean") == "helpers.clean"
