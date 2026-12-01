# Deployment

AegisOps is built to run on one laptop for development and demonstration, and to move to a cloud later without
code changes. Nothing in the code is tied to one cloud provider: every dependency is a standard service
(PostgreSQL with pgvector, Redis, an OpenTelemetry collector, a container runtime) reached through a URL in the
environment.

**No workflow deploys anything.** The GitHub Actions workflows only check and build. A deployment is always a
deliberate, manual step.

## What runs

| Component | Image / command | Port (local) | Scales by |
|---|---|---|---|
| API | `infrastructure/docker/backend.Dockerfile` → `uvicorn aegisops.main:app` | 8110 (container) · 8100 (dev) | more processes or replicas (stateless) |
| Investigation worker | same image → `aegisops-worker` | none | more replicas (Redis Streams consumer group) |
| Dashboard | `infrastructure/docker/frontend.Dockerfile` → Next.js standalone `node server.js` | 3110 (container) · 3100 (dev) | replicas (stateless) |
| Database migrations | same backend image → `alembic upgrade head` (one-shot job) | none | run once per release |
| PostgreSQL 17 + pgvector | `pgvector/pgvector:pg17` | 5442 | managed service in a cloud |
| Redis 7 | `redis:7-alpine` | 6391 | managed service in a cloud |
| Observability | OTel collector, Prometheus, Loki, Tempo, Grafana, Langfuse | see [observability.md](observability.md) | managed equivalents |
| MCP server | `aegisops-mcp` over stdio | none | runs inside the API/worker process, or locally for Claude Code |

The API and the worker share one image. With `AEGISOPS_RUN_WORKER_IN_API=false` the API only queues
investigations and the workers run them; this keeps the API responsive under load (see Phase 13 in the
[final report](final-report.md)).

## Local: everything in containers

```bash
docker compose up -d --wait   # PostgreSQL, Redis, observability, simulated company
make up-app                   # build and start migrate → api → worker → web
open http://127.0.0.1:3110    # dashboard   (API: http://127.0.0.1:8110/health)
make down-app                 # stop the AegisOps containers; infrastructure keeps running
```

The containers read `AEGISOPS_AUTH_SECRET` and `ANTHROPIC_API_KEY` (optional) from the root `.env`, reach
Ollama on the host through `host.docker.internal`, and the observability and simulation services by their
Compose names. The dashboard's API address is fixed when its image is built
(`--build-arg AEGISOPS_API_URL=...`), because Next.js rewrites are compiled into the build.

## Configuration

All settings are environment variables with the `AEGISOPS_` prefix (MCP tool settings use `AEGISOPS_MCP_`).
The full list with defaults is `backend/src/aegisops/core/config.py` and `mcp/src/aegisops_mcp/core/config.py`;
`.env.example` lists the main ones with placeholders.

| Variable | Production value |
|---|---|
| `AEGISOPS_ENVIRONMENT` | `production` (the API refuses to start without a 32+ character secret) |
| `AEGISOPS_AUTH_SECRET` | random, at least 32 characters (`openssl rand -hex 32`), from a secret store |
| `AEGISOPS_ALLOW_DEV_IDENTITY` | `false` (production refuses the development identity headers anyway) |
| `AEGISOPS_DATABASE_URL` | `postgresql+asyncpg://user:password@host:5432/aegisops` |
| `AEGISOPS_REDIS_URL` | `redis://host:6379/0` (TLS: `rediss://`) |
| `AEGISOPS_RUN_WORKER_IN_API` | `false`, with at least one worker |
| `AEGISOPS_LLM_DEFAULT`, `AEGISOPS_LLM_REASONING` | e.g. `anthropic:claude-sonnet-5-5`, `anthropic:claude-opus-5-5` |
| `ANTHROPIC_API_KEY` | from a secret store, only when a Claude model is configured |
| `AEGISOPS_OTEL_ENDPOINT` | the OTLP gRPC endpoint of the collector |
| `AEGISOPS_MCP_PROMETHEUS_URL`, `_LOKI_URL`, `_TEMPO_URL` | the monitoring systems the agents read |

Secrets never go into images, Compose files or Git; inject them at run time from the platform's secret store.

## Release steps

1. CI is green on the commit (ci, security, evaluation, docker workflows).
2. Build and tag both images with the commit hash; push them to your registry (a manual, approved step).
3. Run the migration job (`alembic upgrade head`) with the new image.
4. Roll out API, worker and dashboard; the API's `/health` endpoint is the readiness and liveness check.
5. Watch the AegisOps dashboards in Grafana (request latency, error rate, queue depth) and the evaluation page.
6. Roll back by redeploying the previous image tags; migrations are additive, so the old version keeps working.

## Moving to a cloud

| Need | AWS | Azure | Google Cloud |
|---|---|---|---|
| Containers | ECS Fargate or EKS | Container Apps or AKS | Cloud Run or GKE |
| PostgreSQL + pgvector | RDS / Aurora PostgreSQL | Azure Database for PostgreSQL (flexible) | Cloud SQL / AlloyDB |
| Redis | ElastiCache | Azure Cache for Redis | Memorystore |
| Secrets | Secrets Manager | Key Vault | Secret Manager |
| Traces, metrics, logs | ADOT collector → X-Ray, CloudWatch, Managed Prometheus | Azure Monitor (OTel) | Cloud Trace, Managed Prometheus, Cloud Logging |
| Model access | Anthropic API, or Claude on Amazon Bedrock | Anthropic API | Anthropic API, or Claude on Vertex AI |

Before production, also work through the checklist in [security.md](security.md#production-checklist):
TLS at a reverse proxy, real user accounts, and replacing the simulation tools with adapters for your real
platform, each with its permission class and approval rule.

## Not provided

- Kubernetes manifests or Terraform: the layout above maps directly onto them, but they depend on your cloud.
- Image publishing: images are built in CI but never pushed.
