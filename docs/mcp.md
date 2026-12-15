# AegisOps MCP server

The capability layer. Deterministic tools only: no agent reasoning. It is used in two ways:

1. **In any project**, by Claude Code, Cursor, VS Code or Gemini CLI: read-only tools, connected with
   `aegisops-mcp install`. Start with [mcp/README.md](../mcp/README.md).
2. **Inside AegisOps**, by the agents, in the backend's own process: all tools, where the tool gateway demands an
   approval for everything that changes a system. A project or an outside AI tool never gets those.

`make mcp` starts the project server here; `aegisops-mcp serve --demo` adds the read-only tools of the demo company.

Allowed folders: the project folder, or `AEGISOPS_MCP_ROOTS` (JSON list). Every `repo` argument must resolve inside
one of them and can be left out; files that may hold secrets (`.env`, `*.pem`, `*.key`…) are never read.

## Tools

| Tool | Class | What it returns |
|---|---|---|
| `server_info` | read_only | version and every tool's permission class |
| `repo_structure` | read_only | files, languages, top-level folders, key files |
| `code_search` | read_only | matching lines (text or regex) |
| `read_file` | read_only | up to 500 numbered lines of one file |
| `symbol_search` | read_only | functions, classes, methods, components (Python, JavaScript, TypeScript) |
| `impact_analysis` | analysis | direct and indirect callers, endpoints, modules, tests, security notes, validation steps, risk |
| `call_graph` | analysis | call graph, whole or around one function |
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
| `run_tests` | analysis | runs the given test files with the project's own runner; off unless `AEGISOPS_MCP_ALLOW_TEST_RUN=true` |

`metrics_query`, `metrics_range`, `logs_search` and `traces_slowest` appear when the address of Prometheus, Loki or
Tempo is configured.

## How call resolution works

Calls are resolved from the code only: `self.m()`, imported names, parameters annotated with a class
(including FastAPI `Annotated[...]` dependencies and module-level aliases), attributes stored from annotated
`__init__` parameters, same-module names, and names defined once in the repository. Everything else is
counted as unresolved and reported in the `limits` field instead of being guessed.

JavaScript and TypeScript follow the rules at the top of `services/ts_index.py`: imports (ES modules, `require`, path
aliases, re-exports), `this`, `new`, JSX components and functions passed on as values.

## Add a tool

1. Logic in `services/<area>.py` (or a client in `adapters/`).
2. A function in `tools/<area>.py` with `@mcp.tool(annotations=annotations("name", Permission.X, "Title"))`.
3. A test in `mcp/tests/`. The test suite fails if a tool has no permission class.
