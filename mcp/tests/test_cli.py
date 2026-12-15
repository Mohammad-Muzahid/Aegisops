import json

import pytest

from aegisops_mcp import cli

DASHBOARD: list[int] = []


@pytest.fixture(autouse=True)
def from_github(monkeypatch):
    monkeypatch.setattr(cli, "source", lambda: "git+https://github.com/o/r#subdirectory=mcp")
    monkeypatch.setattr(cli.subprocess, "run", lambda *a, **k: pytest.fail("a test must not install anything"))
    monkeypatch.setattr(cli, "install_dashboard", lambda: DASHBOARD.append(1))
    DASHBOARD.clear()


def test_install_keeps_other_servers_and_uninstall_restores(tmp_path, capsys):
    file = tmp_path / ".mcp.json"
    before = {"mcpServers": {"other": {"command": "x"}}, "note": "keep"}
    file.write_text(json.dumps(before))
    run = ["--repo", str(tmp_path)]
    cli.main(["install", *run])
    data = json.loads(file.read_text())
    assert data["mcpServers"]["other"] == {"command": "x"} and data["note"] == "keep"
    assert data["mcpServers"]["aegisops"] == {
        "command": "uvx",
        "args": ["--from", "git+https://github.com/o/r#subdirectory=mcp", "aegisops-mcp", "serve"],
    }
    cli.main(["install", *run])
    assert "already connected" in capsys.readouterr().out
    cli.main(["uninstall", *run])
    assert json.loads(file.read_text()) == before


def test_settings_added_by_hand_survive_a_reinstall(tmp_path):
    file = tmp_path / ".mcp.json"
    env = {"AEGISOPS_MCP_PROMETHEUS_URL": "http://x"}
    file.write_text(json.dumps({"mcpServers": {"aegisops": {"command": "old", "env": env}}}))
    cli.main(["install", "--repo", str(tmp_path)])
    entry = json.loads(file.read_text())["mcpServers"]["aegisops"]
    assert entry["command"] == "uvx" and entry["env"] == env


def test_all_clients_and_clean_removal(tmp_path):
    cli.main(["install", "--platform", "all", "--repo", str(tmp_path)])
    vscode = json.loads((tmp_path / ".vscode/mcp.json").read_text())["servers"]["aegisops"]
    assert vscode["type"] == "stdio" and vscode["args"][-2:] == ["--repo", "${workspaceFolder}"]
    cli.main(["uninstall", "--repo", str(tmp_path)])
    assert not [p for p in tmp_path.rglob("*") if p.is_file()]


def test_dry_run_and_broken_files_change_nothing(tmp_path):
    cli.main(["install", "--dry-run", "--repo", str(tmp_path)])
    assert not list(tmp_path.iterdir())
    (tmp_path / ".mcp.json").write_text("{broken")
    with pytest.raises(SystemExit, match="left alone"):
        cli.main(["install", "--repo", str(tmp_path)])
    assert (tmp_path / ".mcp.json").read_text() == "{broken"


def test_install_adds_the_dashboard_command_unless_told_not_to(tmp_path, capsys):
    cli.main(["install", "--dry-run", "--repo", str(tmp_path)])
    cli.main(["install", "--no-dashboard", "--repo", str(tmp_path)])
    assert not DASHBOARD
    assert "aegisops-mcp[dashboard] @ git+https://github.com/o/r#subdirectory=mcp" in capsys.readouterr().out
    cli.main(["install", "--repo", str(tmp_path)])
    assert DASHBOARD == [1]
