# Development guide

## Commands

`make help` lists everything. Main ones: `make setup`, `make check`, `make api`, `make mcp`.

| Command | What it runs | Also in CI (workflow) |
|---|---|---|
| `make check` | lint (ruff, eslint), types (mypy, tsc via build), backend + MCP + dashboard tests | `ci` |
| `make security` | semgrep, pip-audit, npm audit, gitleaks, security tests | `security` |
| `make evaluate` | offline agent evaluation against the regression baseline | `evaluation` |
| `make docker-build` | API/worker and dashboard images | `docker` |
| `make e2e` | end-to-end test against the running stack | not in CI (needs the full stack and a model) |
| `make load-test` | Locust load test against the running API | not in CI |

## Test pyramid

```text
        End-to-end   tests/end_to_end            real stack, real fault, real API
       /          \
 Integration    Evaluation  backend/tests/integration, PostgreSQL-backed API tests · evaluations/ (separate)
   /     \
Unit   Contract   backend/tests/{unit,agents,orchestration,security}, mcp/tests · API schema tests
```

Agent evaluation is kept apart from the software tests: tests check that code behaves as written; evaluation
checks that the agents reach the right conclusions (see [evaluation.md](evaluation.md)).

## Where to change things

| I want to… | Go to | Then |
|---|---|---|
| add an agent | `backend/src/aegisops/agents/<name>/` (copy an existing agent) | register its node in `orchestration/graph.py`, routing in `orchestration/routing.py`, add tests and an evaluation scenario |
| add an MCP tool | `mcp/src/aegisops_mcp/tools/<area>.py` (implementation in `services/`, external client in `adapters/`) | declare its permission class, add a test in `mcp/tests/` |
| add a model provider | `backend/src/aegisops/llm/providers/<name>.py` implementing the provider interface | register it in the provider registry; agents need no change |
| add a dashboard page | `frontend/src/app/<route>/page.tsx` | add it to the navigation |
| add an evaluation scenario | `evaluations/scenarios/<name>.json` (+ fault in `simulated-environment/fault-injection/`) | run `make evaluate` |
| add a monitoring integration | `mcp/src/aegisops_mcp/adapters/<system>.py` | expose it through a tool, add scrape or data source config in `infrastructure/` |

Step-by-step guides: [agents.md](agents.md#add-an-agent), [mcp.md](mcp.md#add-a-tool), [evaluation.md](evaluation.md#add-a-scenario), [observability.md](observability.md#add-a-monitoring-integration). The [final report](final-report.md) has a short version of each.

## Module header

Every important module starts with a docstring: purpose, responsibilities, dependencies, who calls it, what it
must not contain, how to modify it.

## Code style

Ruff (lint and format, line length 120), mypy strict, pytest. Run `make check` before committing.
