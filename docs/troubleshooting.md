# Troubleshooting

Problems met while building and running AegisOps, with the fix for each. Start with `make health` (API) and
`docker compose ps` (services).

## Start-up

| Symptom | Cause | Fix |
|---|---|---|
| API exits with "AEGISOPS_AUTH_SECRET (32+ characters) is required in production" | `AEGISOPS_ENVIRONMENT=production` without a 32+ character secret | set `AEGISOPS_AUTH_SECRET` (`openssl rand -hex 32`) |
| Settings error about a list value (e.g. `AEGISOPS_MCP_ROOTS`) after `set -a; . ./.env` | the shell strips the double quotes of a JSON list | write JSON values in single quotes in `.env`: `AEGISOPS_MCP_ROOTS='["/path"]'` |
| `connection refused` on 5442 or 6391 | PostgreSQL or Redis not running | `make start`; `docker compose ps postgres redis` should say healthy |
| `relation ... does not exist` | migrations not applied | `make migrate` (applies to the main and test databases) |
| Port already in use | another process on 8100 / 3100 | find it with `lsof -i :8100`; the container ports are 8110 / 3110 so both can run |
| `docker: command not found` (macOS) | Docker Desktop's CLI is not on `PATH` | start Docker Desktop, or add `/Applications/Docker.app/Contents/Resources/bin` to `PATH` |

## Investigations

| Symptom | Cause | Fix |
|---|---|---|
| Investigation stays `queued` | `AEGISOPS_RUN_WORKER_IN_API=false` but no worker is running | `make worker` (or `make up-app`, which starts one) |
| Slow investigations (minutes) | local 14B model: about 15 s per model call on an Apple-silicon laptop | expected; use a smaller local model for development or a Claude model for speed |
| Root-cause steps use Ollama instead of Claude | no `ANTHROPIC_API_KEY`; the router falls back to the default model | set the key, or set `AEGISOPS_LLM_REASONING` to a local model on purpose |
| Investigation finds "no anomaly" right after a fault is injected | metrics and logs need time to show the fault | wait about a minute after `make inject` (the end-to-end test waits 75 s) |
| Approval button refused (403) | the user lacks the approver role, or tries to approve their own request | sign in as an approver; operators cannot approve |
| Approval expired | approvals are valid for `AEGISOPS_APPROVAL_TTL_MINUTES` (default 60) | start the investigation again |
| A tool returns `ToolFailed` | the monitoring system or the simulation is down | `docker compose ps`; the agents treat a failed tool as missing evidence, not as a finding |

## Dashboard

| Symptom | Cause | Fix |
|---|---|---|
| Pages show "Failed to fetch" | the API is not reachable from the dashboard server | check `AEGISOPS_API_URL` (dev) or rebuild the image with the right `--build-arg AEGISOPS_API_URL` |
| Always redirected to `/login` | the token expired (`AEGISOPS_TOKEN_TTL_MINUTES`) or the secret changed | sign in again |
| Performance page empty | no load test run yet | `make load-test` with the API running |
| Evaluation page empty | no evaluation run stored | `make evaluate` with the database configured |

## Tests and checks

| Symptom | Cause | Fix |
|---|---|---|
| PostgreSQL tests skipped | test database not reachable | `make start && make migrate` |
| Dashboard tests fail with a `localStorage` error on Node 26 | Node 26 defines its own `localStorage`, which breaks jsdom | already handled by the in-memory storage shim in `frontend/tests`; keep it when adding tests |
| End-to-end test skipped | `AEGISOPS_E2E_API` not set | `make e2e` (needs the stack, the API and a worker) |
| End-to-end test times out | local model slower than the wait limit | raise `AEGISOPS_E2E_TIMEOUT_S` (default 900) |
| `make evaluate` reports a regression | a change lowered a metric below `evaluations/regression/baseline.json` | fix the change; only run `uv run aegisops-eval --update-baseline` when the new result is intended |
| LLM judge scores missing (`null`) | the judge call or its answer parsing failed; a failure is recorded as missing, never as zero | run `make evaluate-llm` again with Ollama running; see Known limitations in the [final report](final-report.md) |
| `npm audit` reports postcss | Next.js 15 ships postcss 8.4 | `frontend/package.json` overrides it with a patched 8.5 version; keep the override until Next.js updates |

## Observability

| Symptom | Cause | Fix |
|---|---|---|
| No traces in Tempo | `AEGISOPS_OTEL_ENDPOINT` not set | set it to the collector (`http://127.0.0.1:4319` locally) |
| Langfuse not reachable on 3103 | the Langfuse profile is not started (it needs about 2 GB of memory) | `make langfuse` |
| Grafana shows no data | Prometheus cannot scrape the API | the API must listen where `infrastructure/prometheus` expects it; check Prometheus' Targets page |
