import json
import subprocess
import sys
from pathlib import Path

import pytest

from aegisops_mcp import cli, dashboard

STOREFRONT = Path(__file__).parent / "fixtures" / "storefront"


def api(repo):
    return dashboard.Api(repo, dashboard.project_settings(repo))


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=T", "-c", "user.email=t@example.com", *args], check=True,
                   capture_output=True)  # fmt: skip


@pytest.fixture
def project(tmp_path):
    (tmp_path / "shop.py").write_text("def price(x):\n    return x\n\n\ndef total(x):\n    return price(x)\n")
    (tmp_path / "test_shop.py").write_text("from shop import total\n\n\ndef test_total():\n    assert total(1) == 1\n")
    git(tmp_path, "init", "-b", "main")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-m", "<b>first</b>")
    return tmp_path


def test_every_page_gets_data_the_window_can_carry(project):
    a = api(project)
    answers = [a.overview(), a.symbols("price"), a.impact("shop.price"), a.changes(), a.secrets(), a.dependencies(),
               a.commits(), a.branch()]  # fmt: skip
    assert all("error" not in x for x in answers)
    json.dumps(answers)
    assert answers[0]["data"]["most_called"][0] == {"name": "shop.price", "callers": 1, "file": "shop.py"}
    assert answers[2]["data"]["affected_tests"] == ["test_shop.py"]
    assert answers[7]["data"] == "main"


def test_changes_include_new_and_edited_files(project):
    assert api(project).changes()["data"]["changed_files"] == []
    (project / "shop.py").write_text("def price(x):\n    return x + 0\n\n\ndef total(x):\n    return price(x)\n")
    (project / "new file.py").write_text("def fresh():\n    return 1\n")
    data = api(project).changes()["data"]
    assert data["changed_files"] == ["new file.py", "shop.py"]
    assert data["untested_changes"] == ["new file.py"]
    assert "test_shop.py" in data["commands"][0]


def test_problems_are_reported_to_the_page(tmp_path):
    assert "git" in api(tmp_path).commits()["error"].lower()
    assert "No function" in api(tmp_path).impact("nope")["error"]


def test_search_puts_the_exact_name_first():
    names = [s["name"] for s in api(STOREFRONT).symbols("e")["data"]]
    last = names[-1].rsplit(".", 1)[-1]
    assert api(STOREFRONT).symbols(last)["data"][0]["name"].rsplit(".", 1)[-1] == last
    assert api(STOREFRONT).symbols("  ")["data"] == []


def test_page_never_builds_html_from_text_and_loads_nothing():
    html = dashboard.page()
    assert not [
        w for w in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "src=", "fetch(") if w in html
    ]
    assert "default-src 'none'" in html


def test_without_the_window_package_it_says_how_to_install(monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "webview", None)
    monkeypatch.setattr(cli, "source", lambda: "git+https://github.com/o/r#subdirectory=mcp")
    with pytest.raises(SystemExit, match=r"aegisops-mcp\[dashboard\] @ git\+https"):
        dashboard.main(["open", "--repo", str(tmp_path)])


def test_a_window_that_fails_to_start_is_reported(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "executable", "/bin/echo")
    with pytest.raises(SystemExit, match="could not open"):
        dashboard.launch(tmp_path)
