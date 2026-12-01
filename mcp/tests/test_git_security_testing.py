import shutil
import subprocess

import httpx
import pytest

from aegisops_mcp.adapters.git import check_ref
from aegisops_mcp.adapters.github import GitHub
from aegisops_mcp.core.config import McpSettings
from aegisops_mcp.core.errors import ToolError, UnavailableError
from aegisops_mcp.services import git_intel, security, testing
from aegisops_mcp.services.cache import analysis
from tests.conftest import SHOP

FAKE_KEY = "sk-" + "A1b2C3d4" * 6  # built at runtime: no real-looking key is stored in the repository


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "user.email", "dev@example.com")
    git(tmp_path, "config", "user.name", "Dev")
    (tmp_path / "app.py").write_text("def pay():\n    return 1\n")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-q", "-m", "first")
    git(tmp_path, "tag", "v1")
    (tmp_path / "app.py").write_text("def pay():\n    return 2\n\n\ndef refund():\n    return 0\n")
    (tmp_path / "new.py").write_text("x = 1\n")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-q", "-m", "change pay, add refund")
    return tmp_path


def test_recent_commits_and_changed_files(repo):
    commits = git_intel.recent_commits(repo, 30)
    assert [c["subject"] for c in commits] == ["change pay, add refund", "first"]
    assert commits[0]["files"] == 2
    changed = {c["file"]: c["status"] for c in git_intel.changed_files(repo, 30, "v1")}
    assert changed == {"app.py": "M", "new.py": "A"}
    detail = git_intel.commit_detail(repo, 30, "HEAD")
    assert detail["subject"] == "change pay, add refund"
    assert "+def refund" in git_intel.diff_text(repo, 30, "HEAD")


@pytest.mark.parametrize("bad", ["--output=/tmp/x", "-p", "a..b", "x y", ""])
def test_refs_cannot_become_options(bad):
    with pytest.raises(ToolError):
        check_ref(bad)


def test_secrets_are_found_and_masked(tmp_path):
    settings = McpSettings(roots=[tmp_path], _env_file=None)  # type: ignore[call-arg]
    (tmp_path / "config.py").write_text(f'OPENAI = "{FAKE_KEY}"\npassword = "CorrectHorse99"\nTOKEN = "changeme"\n')
    out = security.find_secrets(tmp_path, settings)
    assert {f["type"] for f in out["findings"]} == {"OpenAI API key", "Hard-coded password or secret"}
    text = str(out)
    assert FAKE_KEY not in text
    assert "CorrectHorse99" not in text
    assert "changeme" not in text  # placeholders are not reported


def test_semgrep_local_rules(tmp_path):
    # copied out of this repository: Semgrep skips folders named tests/ by default
    shutil.copytree(SHOP, tmp_path / "shop")
    settings = McpSettings(roots=[tmp_path], _env_file=None)  # type: ignore[call-arg]
    try:
        out = security.semgrep(tmp_path / "shop", settings)
    except UnavailableError as exc:  # Semgrep not installed on this machine
        pytest.skip(str(exc))
    found = {(f["rule"], f["file"]) for f in out["findings"]}
    assert ("subprocess-shell-true", "shop/report.py") in found


def test_dependencies_and_vulnerabilities():
    deps = security.dependencies(SHOP.resolve())
    assert {(d["name"], d["version"]) for d in deps} == {("fastapi", "0.95.0"), ("requests", "")}

    def osv(request: httpx.Request) -> httpx.Response:
        queries = __import__("json").loads(request.content)["queries"]
        assert [q["package"]["name"] for q in queries] == ["fastapi"]  # only pinned versions are checked
        return httpx.Response(200, json={"results": [{"vulns": [{"id": "GHSA-test-0001"}]}]})

    out = security.vulnerabilities(deps, httpx.Client(transport=httpx.MockTransport(osv)))
    assert out["vulnerable"][0]["advisories"] == ["GHSA-test-0001"]


def test_test_impact_and_discovery(settings):
    a = analysis(SHOP.resolve(), settings)
    assert testing.discover(a.index)["tests"] == 1
    out = testing.impacted_tests(a.index, a.graphs, ["shop/db.py", "shop/report.py"])
    assert out["tests"][0]["file"] == "tests/test_auth.py"
    assert out["untested_changes"] == ["shop/report.py"]


def test_running_tests_is_off_by_default(settings):
    with pytest.raises(ToolError, match="switched off"):
        testing.run_tests(SHOP.resolve(), settings, ["tests"])


def test_github_client_with_a_fake_api():
    def api(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/repos/acme/shop/actions/runs"
        run = {
            "id": 1,
            "name": "ci",
            "head_branch": "main",
            "head_sha": "abcdef123",
            "status": "completed",
            "conclusion": "success",
            "created_at": "2026-11-30T00:00:00Z",
        }
        return httpx.Response(200, json={"workflow_runs": [run]})

    gh = GitHub(
        "https://api.github.com", httpx.Client(base_url="https://api.github.com", transport=httpx.MockTransport(api))
    )
    assert gh.workflow_runs("acme/shop")[0]["conclusion"] == "success"
    with pytest.raises(ToolError):
        gh.workflow_runs("../../etc")
