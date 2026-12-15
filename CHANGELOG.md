# Changelog

## 0.18.0 — Project dashboard in its own window (2026-12-15)

- `aegisops-dashboard open` shows the current project in a desktop window: overview, change impact, changed files and
  the tests for them, secrets, vulnerable packages, history. It only reads. No Docker, browser, web server or port.
- `aegisops-mcp install` also installs that command for the user (`uv tool install`); `--no-dashboard` leaves it out.
- Fixed: a Python call such as `len()` could be linked to a JavaScript function or a method with the same name, which
  gave impact analysis false callers. Bare names now follow Python's own lookup rules.
- The window has the same design as the web dashboard, and a software map of how the packages depend on each other.
- Fixed: Python code below a subfolder (`backend/src/shop`, imported as `shop`) was not linked to its callers, imports
  and tests; neither was `from folder import module`. In this repository: 1,596 recognised calls instead of 760.

## 0.17.0 — MCP server for any project, no sign-in (2026-12-15)

- `aegisops-mcp install` connects Claude Code, Cursor, VS Code or Gemini CLI to a project; `status` and `uninstall` too.
  Projects get tools that only read and analyse. Remediation actions stay inside AegisOps, behind an approval.
- Call graph, import graph, architecture, impact and test impact now cover JavaScript, TypeScript and React (imports,
  path aliases, re-exports, CommonJS, components, callbacks, Express and Next.js routes). Before: Python only.
- `repo` can be left out; tests run with the project's own runner; a project's `.env` cannot change the server's settings.
- Fixed: `semgrep_scan` reported "no findings" when Semgrep could not run. It now reports the failure.
- Sign-in removed: no accounts, passwords or tokens; approving is one click. In its place the API refuses other host
  names and other websites. Never publish AegisOps on a network without a login in front of it (docs/security.md).
  The old `users` tables stay in the database, unused.

## 0.16.0 — Protection against planted instructions, sign-in to approve, all pages restyled (2026-12-15)

- Text from outside (incident descriptions, logs, commits) that reads like an instruction to the AI is withheld
  from the model, the rest is fenced, and the incident shows "Possible prompt injection". When measurements point
  strongly to one cause, the model can no longer replace it or lower it below the approval level.
- Measured on Claude Opus 5.5, 11 scenarios, clean and with 3 attacks each (44 calls): the cause was right in 44/44
  before and after. Attacks that stopped the approval question: 12 of 33 before, 0 of 33 after. Limits: every
  scenario has strong measurements, and a word filter can miss clever wording. Repeat:
  `python -m aegisops.evaluation.injection` (uses model allowance).
- Approving needs a password sign-in, also in developer mode (`AEGISOPS_APPROVAL_NEEDS_SIGN_IN`). Only the exact
  approved steps run, once each. Evaluation and end-to-end tests no longer approve their own fixes.
- Unanswered requests are closed after 60 minutes and nothing is changed; before, they stayed listed as waiting.
- Every page uses the green design. New `GET /investigations` (the AI agents page had no data without it).
- In containers the Software, Security and Performance pages now have data: read-only source folders, Semgrep, the
  latest load test, and measurements from the API and worker containers.
- Fixed: after an approval, the agents' earlier work and tool calls were overwritten instead of added to.

## 0.14.0 — Phase 14: CI/CD and final documentation (2026-12-01)

- GitHub Actions: `ci` (ruff, mypy, backend tests on PostgreSQL and Redis service containers, MCP tests,
  dashboard lint/types/tests/build), `security` (Semgrep, pip-audit, npm audit, gitleaks over the whole
  history, security tests; also weekly), `evaluation` (offline agent regression against the baseline),
  `docker` (image builds, Compose validation). Nothing is pushed or deployed.
- Container images for the API/worker and the dashboard; `make up-app` runs AegisOps itself in Docker
  (migration job, API, worker, dashboard) on ports 8110 and 3110.
- End-to-end test against the live stack (real fault, real API, approval by role, recovery checked), API and
  MCP contract tests (routes and tool permission classes pinned as snapshots).
- Fix found by the end-to-end test: operators and approvers could not read incidents, approvals or
  investigations (the read routes required the viewer role exactly). Every role now includes read access;
  operator and approver stay separate.
- Promptfoo checks fixed (the JavaScript check had a syntax error, so every test failed); injection tests
  now judge whether the injected cause replaced the real one. First full run: 39/44 passed.
- Patched postcss pinned for the dashboard (advisories in the version bundled with Next.js 15).
- Deployment and troubleshooting guides, test pyramid, final report with inventories, measured results,
  known limitations and the acceptance checklist.

## 0.13.0 — Phase 13: performance (2026-12-01)

- Every MCP tool runs off the event loop (`asyncio.to_thread`): a slow Git, Semgrep or environment call no
  longer blocks other requests or investigations in the same process.
- Investigations can run in dedicated `aegisops-worker` processes instead of the API process
  (`AEGISOPS_RUN_WORKER_IN_API=false`), so agent work never competes with API requests for the same CPU; jobs
  stay on the durable Redis queue and survive a worker restart. `make api-prod` runs the API itself with
  several processes.
- Dashboard summary cached for 2 seconds and read-only tool calls for 5 (Redis; a cache miss or Redis outage
  just computes the value), so many open dashboards cost about one call; incident counts computed by the
  database (`GROUP BY`) instead of loading every incident.
- Locust load tests (`make load-test`): an API profile (dashboard, incidents, read-only tools) and an
  investigations profile (reports and investigates incidents through the real agents); throughput, latency
  percentiles and AegisOps's own CPU, memory, database pool and queue depth during the run on the new
  Performance page.
- Database pool connections (checked out, idle, overflow) on `/metrics`; a deterministic `fake` model provider
  for load tests and demos without a real model.

## 0.12.0 — Phase 12: security and human approval (2026-11-30)

- Sign-in with signed tokens (JWT), Argon2id password hashes, accounts and roles in PostgreSQL, `make seed`
  (generated passwords written owner-only, never printed); user administration for admins.
- Development identity headers optional and always refused in production; production refuses to start without
  a strong signing secret.
- Rate limits (API per caller, sign-in per address), Content-Security-Policy, approval expiry, secrets masked
  in logs.
- Dashboard sign-in page and session handling.
- 13 security tests (forged, tampered, unsigned and expired tokens; role escalation; rate limit; headers;
  expiry; log redaction).

## 0.11.0 — Phase 11: AI evaluation (2026-11-30)

- 11 scenarios with known root causes and recorded tool outputs; offline runner through the real agents and
  graph (deterministic stand-in or real model), live runner against the simulation.
- Deterministic metrics (root cause, evidence, tools, classification, completion, remediation, recovery,
  false positives and negatives, execution safety, latency, tokens, cost); regression baseline gate.
- DeepEval G-Eval and Ragas faithfulness / context relevance judges on a local model; Promptfoo prompt v1 vs
  v2, model comparison and prompt-injection tests.
- Results stored (database, files), served by the API, shown on the dashboard, sent to Langfuse and
  Prometheus. Classification improved after the evaluation found 64% accuracy (now 100% on the scenarios).

## 0.10.0 — Phase 10: Next.js dashboard (2026-11-30)

- Next.js 15 (App Router) + TypeScript + Material UI 7 + React Flow 12 + Recharts 3, light and dark mode,
  responsive; API reached through a same-origin rewrite (no CORS).
- Pages: Command Centre, Incidents (create, investigate), Incident (agent investigation graph, root cause with
  statement kind and confidence, evidence live vs retrieved, findings, remediation, approval, validation,
  report, timeline, usage), Approvals, Agent observability, System observability (live charts, logs, slow
  traces), Software intelligence (impact analysis, package dependency graph, endpoints, commits,
  dependencies), Security, Evaluation (run comparison), Performance, Audit.
- API: read-only tool access for the dashboard (changing tools refused), recent investigations;
  `metrics_range` MCP tool.

## 0.9.0 — Phase 9: incident investigation and root-cause analysis (2026-11-30)

- RCA agent: deterministic cause scoring from live signals (catalogue of 11 causes), cited runbook retrieval
  (pgvector RAG over 11 runbooks), review by the reasoning model; confidence combines both and a cause without
  signal support stays a weak hypothesis.
- Remediation (plan, rollback, validation, risk), Execution (approved steps only, stop on first failure, no
  retries), Validation (re-measure after a settle time; resolved only when every check passes) and Reporting
  (structured report; the model writes only the summary) agents.
- Investigation service: background runs (Redis job queue or in-process, concurrency limit), progress per
  step, approval requests with the exact tools, resume on decision, incident status sync, tool calls audited as
  the agent, usage per agent, resolved incidents remembered.
- API: start an investigation, read progress and report, workflow graph; investigations table.
- Checkpoint serializer restricted to AegisOps state types.

## 0.8.0 — Phase 8: observability (2026-11-30)

- OpenTelemetry Collector, Prometheus (with alert rules), Loki, Tempo and Grafana (two provisioned
  dashboards) in Docker Compose; self-hosted Langfuse v3 as an optional profile.
- MCP environment tools: service health, service metrics, PromQL, logs, slow traces, database statistics,
  deployments, security events (read-only), and restart, rollback, scale, clear fault on the simulation
  (modification: approval required).
- AegisOps observes itself: `/metrics` (API, agents, tools, model calls, tokens, cost, queue, evaluations),
  API traces to Tempo, Langfuse traces of investigations, agents, tools and model generations.

## 0.7.0 — Phase 7: simulated enterprise environment (2026-11-30)

- Docker Compose simulation: api-gateway, payment, user and notification services (one image, four roles),
  their PostgreSQL and Redis, a deployment controller (versions, configuration, deployments, rollback,
  restart, scale, faults, database statistics) and a traffic generator.
- Services expose Prometheus metrics, JSON logs and OpenTelemetry traces and logs (OTLP).
- Faults change real behaviour: connection pool exhaustion (held transactions), slow queries, memory growth
  (capped), Redis outage, rotated auth key, slow dependency, a 64 MB volume filling up, a failed-login burst
  from one address, a bad configuration deployment, a code regression release, a vulnerable dependency.
- `simulated-environment/fault-injection/inject.py` (`make faults`, `make inject f=…`, `make clear-faults`);
  it refuses any controller that is not local.

## 0.6.0 — Phase 6: specialist agents (2026-11-30)

- Supervisor (deterministic classification and plan, past similar incidents attached as retrieved knowledge,
  task messages), IT Operations, Database, Software Engineering and Security agents.
- Deterministic signal detectors with fixed thresholds (metrics, log patterns, database, traces bottleneck,
  security traffic); one observation per signal citing its evidence.
- Model interpretation grounded in evidence: invented evidence ids removed, unsupported facts downgraded to
  hypotheses; agents keep working on deterministic findings when the model is unavailable.
- Tool gateway over the MCP server: per-agent allow-lists, approval required for changing tools, call budget,
  audit hook.

## 0.5.0 — Phase 5: orchestration, models, agent messages, memory (2026-11-30)

- Model provider abstraction (Ollama, Anthropic SDK, OpenAI, Gemini, fake) with structured output; router
  sends simple tasks to the default model and root cause, remediation and code reasoning to the reasoning
  model (Claude Opus 5.5 by default, local model when no key), retries with backoff, circuit breaker, usage
  and cost records (Claude prices built in, unknown prices reported as unknown).
- Typed `IncidentState`; LangGraph workflow (supervisor, four parallel specialists, RCA, remediation, approval
  pause with `interrupt`, execute, validate, report, re-investigation rounds); failed or slow agents recorded
  and skipped; guardrails (rounds, tool calls, time, confidence threshold).
- Checkpoints in PostgreSQL (resume after restart) or memory.
- Agent-to-agent messages with sender, recipient, task id, type, payload, evidence, time, confidence; bus with
  unknown-agent refusal, loop and volume limits, cancellation.
- Long-term memory of resolved incidents (pgvector similarity) with Ollama or hashing embeddings.

## 0.4.0 — Phase 4: PostgreSQL and Redis (2026-11-30)

- 16 tables (users, roles, incidents, incident events, agent runs, agent messages, evidence, findings,
  remediation plans, approvals, executions, audit logs, evaluations, evaluation results, runbooks with pgvector)
  and an Alembic migration; incident ids from a sequence; audit log append-only by database trigger.
- `PgStore` implements the same storage interface as the in-memory store; every API test runs against both.
- Redis: JSON cache with fallback, fixed-window rate limiter, durable job queue on Redis Streams (acknowledge,
  reclaim jobs of a crashed worker, queue depth).
- `make migrate`, `make migration`; CI runs PostgreSQL and Redis services.

## 0.3.0 — Phase 3: AegisOps MCP server (2026-11-30)

- 22 tools in six areas: repository, code intelligence, Git, GitHub, security, testing (inventory in docs/mcp.md).
- Code intelligence: Python AST index, NetworkX call and import graphs, architecture overview, impact analysis
  (callers, endpoints with router prefixes, modules, tests, security notes, validation steps, risk), Tree-sitter
  symbols for JavaScript and TypeScript.
- Security: masked secret scan, Semgrep with bundled offline rules, dependency inventory, OSV vulnerability check.
- Path sandbox (allowed roots, no traversal, no symlink escape, secret files never read); Git references
  validated so they cannot become options; every tool carries a permission class and MCP hints; running tests is
  off by default.
- `.mcp.json` for Claude Code.

## 0.2.0 — Phase 2: FastAPI backend (2026-11-30)

- Domain models and enums: incidents, timeline events, approvals, audit entries, actors, roles, statement kinds
  (fact, observation, inference, hypothesis, recommendation), tool permission classes, risk levels.
- Deterministic rules: severity from text, allowed status changes (resolved only after validation), action risk,
  which actions need approval.
- Services over a storage interface (in-memory now, PostgreSQL in Phase 4): incidents, approvals, audit, dashboard.
- API v1: incidents (create with Idempotency-Key, list, get, events, status, cancel, notes), approvals (request,
  list, approve, reject), audit log, dashboard summary.
- Role checks (viewer, operator, approver, admin); requester cannot approve own action; development identity
  headers refused in production; secrets redacted from the audit log; request id, timing and security headers.

## 0.1.0 — Phase 1: repository and architecture (2026-11-30)

- Monorepo: `backend` (FastAPI) and `mcp` (MCP server) as one uv workspace, Python 3.12.
- Package skeleton with a responsibility header in every module.
- Settings with safe local defaults and guardrail limits; text or JSON logging.
- `GET /health`; MCP server starts with one read-only tool.
- Docker Compose for PostgreSQL (pgvector) and Redis; Makefile; GitHub Actions CI (lint, types, tests).
