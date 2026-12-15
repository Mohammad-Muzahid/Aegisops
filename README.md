# AegisOps AI

**Autonomous enterprise IT and software operations platform.** AegisOps investigates software and
infrastructure incidents with a team of AI agents, explains the root cause with evidence and a confidence
score, proposes a fix, waits for a person to approve anything risky, checks that the system recovered, and
records every step for audit and evaluation.

> Status: **all 14 phases built.** See [docs/final-report.md](docs/final-report.md) for what works, what was
> measured and the known limitations.

## Use it in your own projects

AegisOps includes an MCP server that gives Claude Code, Cursor, VS Code or Gemini CLI a read-only view of any Python,
JavaScript or TypeScript project: what breaks if you change something, which tests to run, secrets, vulnerabilities, Git
and CI history. In your project's folder:

```bash
uvx --from "git+https://github.com/Mohammad-Muzahid/Aegisops#subdirectory=mcp" aegisops-mcp install
```

Details: [mcp/README.md](mcp/README.md). The rest of this page is about the full platform, which investigates incidents
in a simulated company.

## How an investigation runs

```text
Incident ─► classify ─► collect evidence (metrics, logs, traces, code, Git, deployments, security)
        ─► correlate ─► root cause + confidence ─► remediation plan ─► risk check
        ─► human approval (risky actions) ─► execute ─► validate ─► report ─► evaluate ─► audit
```

Every statement an agent makes is labelled **FACT, OBSERVATION, INFERENCE, HYPOTHESIS or RECOMMENDATION**, so
a guess is never shown as a confirmed fact.

## Layers

| Layer | Folder | Technology |
|---|---|---|
| Dashboard | `frontend/` | Next.js, TypeScript, Material UI, React Flow, Recharts |
| API | `backend/src/aegisops/api` | FastAPI, Pydantic |
| Orchestration and agents | `backend/src/aegisops/orchestration`, `agents/` | LangGraph |
| Capability layer | `mcp/` | MCP Python SDK (usable by Claude Code too) |
| Storage | `database/`, `docker-compose.yml` | PostgreSQL + pgvector, Redis |
| Observability | `infrastructure/` | OpenTelemetry, Prometheus, Loki, Tempo, Grafana, Langfuse |
| Simulated company | `simulated-environment/` | Docker Compose services with fault injection |
| Evaluation | `evaluations/` | DeepEval, Ragas, Promptfoo, own scenario metrics |

Details: [docs/architecture.md](docs/architecture.md).

## Quick start

```bash
cp .env.example .env   # then fill in the secrets it names
make setup             # Python packages (uv) and the dashboard (npm)
make start             # Docker services + migrations, then the API http://127.0.0.1:8100 (leave it running)
# in a second terminal:
make web               # dashboard  http://127.0.0.1:3100
make inject f=db_connection_exhaustion   # break something in the simulated company, then investigate it
```

Or everything in containers: `docker compose up -d --wait && make up-app` (dashboard http://127.0.0.1:3110). `make help` lists all commands.

Requires Python 3.12, [uv](https://docs.astral.sh/uv/), Node.js 22+, Docker Desktop, and optionally Ollama
(`qwen3:14b`, `nomic-embed-text`). Runs on a MacBook (Apple silicon, 24 GB); cloud models are optional.

| Read | For |
|---|---|
| [docs/final-report.md](docs/final-report.md) | inventories, results, limitations, acceptance checklist |
| [docs/development.md](docs/development.md) | commands, test pyramid, where to change things |
| [docs/deployment.md](docs/deployment.md) · [docs/troubleshooting.md](docs/troubleshooting.md) | running it elsewhere · fixing problems |
| [docs/agents.md](docs/agents.md) · [docs/mcp.md](docs/mcp.md) · [docs/evaluation.md](docs/evaluation.md) | how the parts work |

## Automatic checks and the AI model

The **Automation & AI** page in the dashboard holds both settings:

- **Automatic investigations**: an on/off switch and an interval from 10 seconds to 30 days. A check compares
  measurements with fixed limits and uses no AI. Only a fault opens an incident and starts the agents; fixes still
  wait for approval. Faults found in one check share one incident, and a service is left alone for 30 minutes
  after its incident ends.
- **AI model** (optional): rules only, a local Ollama model, a Claude or ChatGPT subscription, or an Anthropic,
  OpenAI or Gemini API key. Subscriptions need `make bridge` running on the computer where you are signed in to
  Claude Code or Codex. The bridge listens on 127.0.0.1, needs a token and runs the model without tools.

## Continuous integration

GitHub Actions check every push and pull request and never deploy: **ci** (lint, types, unit and integration
tests, dashboard build), **security** (Semgrep, pip-audit, npm audit, gitleaks, security tests), **evaluation**
(agent regression against the baseline), **docker** (image builds, Compose validation).

## Safety defaults

- Tools are **read-only** unless a tool is explicitly classed otherwise.
- Restarts, rollbacks, deployments, configuration, scaling, code and database changes need **human approval**.
- Fault injection only touches the local simulated environment.
- No secrets in code or logs; keys come from the environment.

## License

MIT — see [LICENSE](LICENSE).
