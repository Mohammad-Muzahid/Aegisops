# aegisops-mcp

Gives an AI coding tool (Claude Code, Cursor, VS Code, Gemini CLI) a precise, read-only view of **your** project: what
breaks if you change something, which tests to run, secrets and known vulnerabilities, Git and CI history.
It runs on your computer, uses no AI itself and cannot change anything.

## Connect a project

Needs [uv](https://docs.astral.sh/uv/) and Git. In the project's folder:

```bash
uvx --from "git+https://github.com/Mohammad-Muzahid/Aegisops#subdirectory=mcp" aegisops-mcp install
```

Restart Claude Code in that folder and approve the server `aegisops` once. Other tools: add `--platform cursor`,
`vscode`, `gemini` or `all`. `--dry-run` shows what would be written. The command adds one entry to the project's MCP
file and keeps everything else. It also installs the command `aegisops-dashboard` for your user (`--no-dashboard`
leaves that out).

## See the project in a window

```bash
aegisops-dashboard open
```

Type it in the project's folder, or add `--repo <folder>`. A window opens on your computer with the project's overview,
what a change could break, the tests for your changed files, a map of the packages, secrets, risky code patterns,
vulnerable packages and the latest commits. It only reads, and it has no web address: there is no server or port. If the terminal does not know the command, run
`uv tool update-shell` once and open a new terminal.

macOS uses its built-in web view, Windows uses WebView2 (part of Windows 11), Linux installs Qt (a large download).
Tested on macOS only.

To type less, install the command once, then run `aegisops-mcp install` in any project:

```bash
uv tool install "aegisops-mcp[dashboard] @ git+https://github.com/Mohammad-Muzahid/Aegisops#subdirectory=mcp"
```

| Command | What it does |
|---|---|
| `aegisops-mcp install` | connect this project |
| `aegisops-dashboard open` | show this project in a window |
| `aegisops-mcp status` | what is connected, and how many modules, functions, calls and endpoints it sees |
| `aegisops-mcp uninstall` | remove it from this project (`uv tool uninstall aegisops-mcp` removes the commands) |
| `aegisops-mcp serve` | run the server (your AI tool does this) |

Update: `uvx --refresh --from "git+https://github.com/Mohammad-Muzahid/Aegisops#subdirectory=mcp" aegisops-mcp status` (or `uv tool upgrade aegisops-mcp`).

## Then ask, for example

- "What could break if I change `getProperties`?"
- "Which tests should I run for the files I changed?"
- "Show the architecture: the most used modules, import cycles and endpoints."
- "Is there a secret in this project? Are any dependencies known to be vulnerable?"

## What it understands

| | Python | JavaScript, TypeScript, React | Other languages |
|---|---|---|---|
| Calls, imports, architecture, impact, tests | yes | yes | no |
| Endpoints | FastAPI, Flask-style decorators | Express-style, Next.js routes and pages | no |
| Search, Git, secrets, dependencies | yes | yes | yes (dependencies: Python and npm only) |

Calls that cannot be told from the code alone (dynamic calls, outside libraries) are counted and reported, never guessed.

## Optional

Add these under `"env"` in the project's MCP entry; `install` keeps them.

| Setting | Effect |
|---|---|
| `AEGISOPS_MCP_PROMETHEUS_URL`, `_LOKI_URL`, `_TEMPO_URL` | adds metrics, log and trace search for your own monitoring |
| `AEGISOPS_MCP_ALLOW_TEST_RUN=true` | adds `run_tests`, which executes the project's tests |
| `GITHUB_TOKEN` (from your environment, not in the file) | private repositories for the `github_*` tools |

`semgrep_scan` needs Semgrep (`uv tool install semgrep`).

## Privacy and safety

- It reads only the project folder. `.env`, keys and certificates are never read; found secrets are masked.
- It ignores the project's `.env`, so a downloaded project cannot widen what the server may do.
- Network: only when asked, to GitHub, the OSV vulnerability database (package names and versions) and your monitoring.
