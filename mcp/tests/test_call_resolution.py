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


def test_code_in_subfolders_is_found_by_its_import_name(tmp_path):
    files = {
        "backend/src/shop/__init__.py": "",
        "backend/src/shop/cart.py": "def total(x):\n    return x\n",
        "backend/src/shop/logging.py": "def setup():\n    return 1\n",
        "backend/src/shop/api.py": "import logging\n\nfrom shop.cart import total\n\n\n"
        "def show(x):\n    logging.setup()\n    return total(x)\n",
        "backend/tests/test_api.py": "from shop import api\n\n\ndef test_show():\n    assert api.show(1)\n",
        "other/app/main.py": "def run():\n    return 1\n",
        "other/tests/test_main.py": "from app.main import run\n\n\ndef test_run():\n    assert run()\n",
        "third/app/main.py": "def run():\n    return 2\n",
        "scripts/go.py": "from app.main import run\n\n\ndef go():\n    return run()\n",
    }
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text)
    calls = analysis(tmp_path, McpSettings(roots=[tmp_path], _env_file=None)).graphs.calls
    assert list(calls.successors("backend.src.shop.api.show")) == ["backend.src.shop.cart.total"]
    assert list(calls.successors("backend.tests.test_api.test_show")) == ["backend.src.shop.api.show"]
    assert list(calls.successors("other.tests.test_main.test_run")) == ["other.app.main.run"]
    assert list(calls.successors("scripts.go.go")) == []  # two projects have app.main: not guessed
