# AegisOps MCP server

The capability layer. Deterministic tools only: no agent reasoning. Usable by Claude Code, the LangGraph
agents (Phase 5) and any MCP client.

## Run and connect

- `make mcp` starts it over stdio.
- Claude Code: the repository's `.mcp.json` registers it as `aegisops`. Open Claude Code in this folder and
  approve the server once when asked.
- Allowed folders: `AEGISOPS_MCP_ROOTS` (JSON list, default: the current folder). Every repository argument
  must resolve inside one of them; files that may hold secrets (`.env`, `*.pem`, `*.key`…) are never read.

## Tools

| Tool | Class | What it returns |
|---|---|---|
| `server_info` | read_only | version and every tool's permission class |
| `repo_structure` | read_only | files, languages, top-level folders, key files |
| `code_search` | read_only | matching lines (text or regex) |
| `read_file` | read_only | up to 500 numbered lines of one file |
| `symbol_search` | read_only | functions, classes, methods (Python AST; JS/TS via Tree-sitter) |
| `impact_analysis` | analysis | direct and indirect callers, endpoints, modules, tests, security notes, validation steps, risk |
| `call_graph` | analysis | Python call graph, whole or around one function |
| `import_graph` | analysis | module import graph |
| `architecture` | analysis | packages, most depended-on modules, import cycles, HTTP endpoints |
| `git_recent_commits` | read_only | commits with line counts, optionally for one path |
| `git_changed_files` | read_only | files changed between two references |
| `git_commit` | read_only | one commit, optionally with its diff |
| `github_pull_requests` | read_only | pull requests of owner/name |
| `github_commits` | read_only | newest commits on GitHub |
| `github_workflow_runs` | read_only | GitHub Actions runs and results |
| `secret_scan` | analysis | possible secrets with a masked preview only |
| `semgrep_scan` | analysis | Semgrep findings (bundled offline rules or a registry ruleset) |
| `dependencies` | read_only | declared Python and npm dependencies |
| `dependency_vulnerabilities` | analysis | known advisories for pinned versions (OSV database) |
| `test_discovery` | read_only | tests per file |
| `test_impact` | analysis | tests affected by changed files, and untested changes |
| `run_tests` | analysis | runs pytest targets; off unless `AEGISOPS_MCP_ALLOW_TEST_RUN=true` |

Metrics, logs, traces and infrastructure tools are added in Phase 8 with the observability stack.

## How call resolution works

Calls are resolved from the code only: `self.m()`, imported names, parameters annotated with a class
(including FastAPI `Annotated[...]` dependencies and module-level aliases), attributes stored from annotated
`__init__` parameters, same-module names, and names defined once in the repository. Everything else is
counted as unresolved and reported in the `limits` field instead of being guessed.

## Add a tool

1. Logic in `services/<area>.py` (or a client in `adapters/`).
2. A function in `tools/<area>.py` with `@mcp.tool(annotations=annotations("name", Permission.X, "Title"))`.
3. A test in `mcp/tests/`. The test suite fails if a tool has no permission class.
