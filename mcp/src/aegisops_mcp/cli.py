"""Command line: run the MCP server, or connect it to a project.

aegisops-mcp                          run the server for the current folder (an MCP client does this)
aegisops-mcp install [--platform X]   add it to a project's MCP configuration
aegisops-mcp uninstall                remove it again
aegisops-mcp status                   what is connected, and what the tools see in this project

`install` writes only one entry named "aegisops" into the client's project file and keeps everything else. It also
installs the command `aegisops-dashboard` for this user (`uv tool install`); `--no-dashboard` leaves that out.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from aegisops_mcp.core import config
from aegisops_mcp.core.config import McpSettings

NAME = "aegisops"
# client → (file in the project, key that holds the servers, how the client names the project folder)
CLIENTS: dict[str, tuple[str, str, str | None]] = {
    "claude": (".mcp.json", "mcpServers", None),  # started in the project folder already
    "cursor": (".cursor/mcp.json", "mcpServers", "${workspaceFolder}"),
    "vscode": (".vscode/mcp.json", "servers", "${workspaceFolder}"),
    "gemini": (".gemini/settings.json", "mcpServers", None),
}


def source() -> str | None:
    """Where this copy was installed from, as `uvx --from` takes it. None: the package index."""
    try:
        raw = distribution("aegisops-mcp").read_text("direct_url.json")
    except PackageNotFoundError:
        raw = None
    if not raw:
        return None
    data = json.loads(raw)
    if vcs := data.get("vcs_info"):
        tail = f"#subdirectory={data['subdirectory']}" if data.get("subdirectory") else ""
        revision = f"@{vcs['requested_revision']}" if vcs.get("requested_revision") else ""
        return f"{vcs['vcs']}+{data['url']}{revision}{tail}"
    return unquote(urlparse(data["url"]).path)


def requirement() -> str:
    """This copy with the dashboard window, as `uv tool install` takes it."""
    origin = source()
    if origin is None:
        return "aegisops-mcp[dashboard]"
    return f"aegisops-mcp[dashboard] @ {origin if '://' in origin else Path(origin).as_uri()}"


def install_dashboard() -> None:
    """Puts `aegisops-dashboard` on this user's computer. The MCP connection works without it, so a failure only warns."""
    uv, wanted = os.environ.get("UV") or shutil.which("uv"), requirement()
    by_hand = f'The dashboard command was not installed. To add it: uv tool install "{wanted}"'
    if not uv:
        print(by_hand)
        return
    print("Installing the aegisops-dashboard command…", flush=True)
    done = subprocess.run([uv, "tool", "install", wanted], capture_output=True, text=True, check=False)  # noqa: S603
    if done.returncode != 0:
        print(f"{by_hand}\n{done.stderr.strip()[-500:]}")
        return
    print("To see this project in a window, type: aegisops-dashboard open")
    where = subprocess.run(  # noqa: S603
        [uv, "--color", "never", "tool", "dir", "--bin"], capture_output=True, text=True, check=False
    )
    if where.stdout.strip() not in os.environ.get("PATH", "").split(os.pathsep):
        print("First run `uv tool update-shell` once and open a new terminal, so the command is found.")


def entry(client: str) -> dict[str, Any]:
    origin, folder = source(), CLIENTS[client][2]
    args = [*(["--from", origin] if origin else []), "aegisops-mcp", "serve"]
    out: dict[str, Any] = {"command": "uvx", "args": args + (["--repo", folder] if folder else [])}
    return {"type": "stdio", **out} if client == "vscode" else out


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8") or "{}")
    except ValueError as exc:
        raise SystemExit(f"{path} is not valid JSON, so it was left alone: {exc}") from None
    if not isinstance(data, dict):
        raise SystemExit(f"{path} does not hold a JSON object, so it was left alone")
    return data


def _write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def install(repo: Path, clients: list[str], dry_run: bool) -> None:
    for client in clients:
        file, key, _ = CLIENTS[client]
        path, data = repo / file, _read(repo / file)
        servers = data.setdefault(key, {})
        if not isinstance(servers, dict):
            raise SystemExit(f'"{key}" in {path} is not an object, so it was left alone')
        wanted = entry(client)
        if isinstance(servers.get(NAME), dict) and "env" in servers[NAME]:
            wanted["env"] = servers[NAME]["env"]  # addresses and switches the person added by hand
        if servers.get(NAME) == wanted:
            print(f"{client}: already connected ({path})")
            continue
        servers[NAME] = wanted
        if dry_run:
            print(f"{client}: would write {path}:\n{json.dumps({key: {NAME: wanted}}, indent=2)}")
        else:
            _write(path, data)
            print(f"{client}: connected ({path})")
    if not dry_run:
        print("Restart the AI tool in this project and approve the server when it asks.")


def uninstall(repo: Path, clients: list[str]) -> None:
    for client in clients:
        file, key, _ = CLIENTS[client]
        path, data = repo / file, _read(repo / file)
        if not isinstance(data.get(key), dict) or NAME not in data[key]:
            continue
        del data[key][NAME]
        if not data[key]:
            del data[key]
        if data:
            _write(path, data)
        else:
            path.unlink()
        print(f"{client}: removed from {path}")


def status(repo: Path) -> None:
    from aegisops_mcp.services import graphs, repository  # noqa: PLC0415  (slow to load; the other commands skip it)
    from aegisops_mcp.services.cache import analysis  # noqa: PLC0415

    connected = []
    for client, (file, key, _) in CLIENTS.items():
        if NAME in (_read(repo / file).get(key) or {}):
            connected.append(client)
    print(f"Project:   {repo}\nConnected: {', '.join(connected) or 'no AI tool yet (run: aegisops-mcp install)'}")
    settings = McpSettings(roots=[repo], _env_file=None)
    files, found = repository.structure(repo, settings), analysis(repo, settings)
    arch = graphs.architecture(found.index, found.graphs)
    functions = sum(s.kind in ("function", "method") for s in found.index.symbols.values())
    print(f"Files:     {files['files']} ({', '.join(f'{n} {k}' for k, n in list(files['languages'].items())[:5])})")
    print(f"Code:      {arch['modules']} modules, {functions} functions, {found.graphs.calls.number_of_edges()} calls, "
          f"{len(arch['endpoints'])} endpoints and pages")  # fmt: skip
    if not functions:
        print("Impact analysis reads Python, JavaScript and TypeScript; this project has none of them.")


def serve(repo: Path, demo: bool) -> None:
    # a project's .env belongs to that project: it must not be able to widen what this server may read or run
    config.McpSettings.model_config["env_file"] = None
    config.get_settings.cache_clear()
    settings = config.get_settings()
    if "roots" not in settings.model_fields_set:
        settings.roots = [repo]
    from aegisops_mcp.server import project_server  # noqa: PLC0415

    project_server(settings, demo).run()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="aegisops-mcp", description="AegisOps MCP server: read-only code, Git, "
                                     "security and test intelligence for a project")  # fmt: skip
    commands = parser.add_subparsers(dest="command")
    helps = {"serve": "run the server (an MCP client does this)", "install": "connect it to a project",
             "uninstall": "remove it from a project", "status": "what is connected and what the tools see"}  # fmt: skip
    for name, text in helps.items():
        sub = commands.add_parser(name, help=text)
        sub.add_argument("--repo", type=Path, default=Path.cwd(), help="project folder (default: the current folder)")
        if name == "serve":
            sub.add_argument("--demo", action="store_true", help="also offer the tools of the AegisOps demo company")
        if name in ("install", "uninstall"):
            default = "claude" if name == "install" else "all"
            sub.add_argument("--platform", choices=[*CLIENTS, "all"], default=default, help=f"default: {default}")
        if name == "install":
            sub.add_argument("--dry-run", action="store_true", help="show what would be written")
            sub.add_argument(
                "--no-dashboard", action="store_true", help="do not install the aegisops-dashboard command"
            )
    given = list(sys.argv[1:] if argv is None else argv)
    args = parser.parse_args(given or ["serve"])
    if args.command is None:
        parser.error("choose a command")
    repo = args.repo.expanduser().resolve()
    if not repo.is_dir():
        raise SystemExit(f"{repo} is not a folder")
    if args.command == "serve":
        serve(repo, args.demo)
    elif args.command == "status":
        status(repo)
    else:
        clients = list(CLIENTS) if args.platform == "all" else [args.platform]
        if args.command == "uninstall":
            uninstall(repo, clients)
            return
        install(repo, clients, args.dry_run)
        if args.dry_run and not args.no_dashboard:
            print(f'would run: uv tool install "{requirement()}"')
        elif not args.no_dashboard:
            install_dashboard()


if __name__ == "__main__":
    main()
