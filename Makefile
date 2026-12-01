# AegisOps developer commands. `make help` lists them.
.DEFAULT_GOAL := help
DOCKER ?= $(shell command -v docker || echo /Applications/Docker.app/Contents/Resources/bin/docker)

help: ## list commands
	@grep -E '^[a-z0-9-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-12s %s\n", $$1, $$2}'

setup: ## install Python packages and the dashboard
	uv sync --all-packages --all-groups --all-extras
	cd frontend && npm ci

start: ## start Postgres and Redis (Docker), migrate, then the API
	$(DOCKER) compose up -d --wait
	$(DOCKER) compose exec -T postgres psql -U aegisops -tc "SELECT 1 FROM pg_database WHERE datname='aegisops_test'" | grep -q 1 || \
		$(DOCKER) compose exec -T postgres psql -U aegisops -c "CREATE DATABASE aegisops_test"
	$(MAKE) migrate
	$(MAKE) api

stop: ## stop the Docker services
	$(DOCKER) compose down

migrate: ## apply database migrations (main and test databases)
	cd backend && uv run alembic upgrade head
	cd backend && uv run alembic -x url=postgresql+asyncpg://aegisops:aegisops@127.0.0.1:5442/aegisops_test upgrade head

migration: ## create a migration: make migration m="what changed"
	cd backend && uv run alembic revision --autogenerate -m "$(m)"

seed: ## create the user accounts (passwords in data/initial-passwords.txt)
	set -a && . ./.env && set +a && uv run python scripts/seed_data.py

api-prod: ## run the API with 4 processes (no reload), as a deployment would
	set -a && . ./.env && set +a && uv run uvicorn aegisops.main:app --app-dir backend/src --host 127.0.0.1 --port 8100 --workers 4 --log-level warning

api: ## run the API on http://127.0.0.1:8100 (reads .env)
	set -a && . ./.env && set +a && uv run uvicorn aegisops.main:app --app-dir backend/src --host 127.0.0.1 --port 8100 --reload

web: ## run the dashboard on http://127.0.0.1:3100 (development mode)
	cd frontend && npm run dev

web-build: ## production build of the dashboard
	cd frontend && npm ci && npm run build

worker: ## run an investigation worker (Redis queue); use with AEGISOPS_RUN_WORKER_IN_API=false on the API
	set -a && . ./.env && set +a && uv run aegisops-worker

mcp: ## run the MCP server over stdio
	uv run aegisops-mcp

test: ## unit and integration tests (backend, MCP, dashboard)
	cd backend && uv run pytest -q
	cd mcp && uv run pytest -q
	cd frontend && npx vitest run

lint: ## lint
	uv run ruff check .
	uv run ruff format --check .
	cd frontend && npx eslint .

format: ## format code
	uv run ruff check --fix .
	uv run ruff format .

typecheck: ## static types
	uv run mypy
	cd frontend && npx tsc --noEmit

check: lint typecheck test ## lint, types and tests (the ci workflow; see also security, evaluate, docker-build)

e2e: ## end-to-end test against the running stack (API on 8100 and a worker; several minutes)
	AEGISOPS_E2E_API=$${AEGISOPS_E2E_API:-http://127.0.0.1:8100} uv run pytest tests/end_to_end -v

security: ## security scans: semgrep, dependency audits, secrets in history, security tests
	uvx semgrep scan --metrics=off --error --quiet --config p/python --config p/typescript --config p/secrets \
	  --exclude tests --exclude evaluations --exclude simulated-environment backend/src mcp/src frontend/src
	uv export --frozen --all-packages --no-dev --no-emit-workspace --no-hashes --no-header --no-annotate \
	  --format requirements-txt > $${TMPDIR:-/tmp}/aegisops-requirements.txt
	uvx pip-audit --strict --disable-pip --no-deps -r $${TMPDIR:-/tmp}/aegisops-requirements.txt
	cd frontend && npm audit --omit=dev --audit-level=high
	docker run --rm -v "$$PWD:/repo" ghcr.io/gitleaks/gitleaks:v8.28.0 git /repo --redact
	cd backend && uv run pytest -q tests/security

docker-build: ## build the API/worker and dashboard images
	docker build -f infrastructure/docker/backend.Dockerfile -t aegisops-api:local .
	docker build -f infrastructure/docker/frontend.Dockerfile -t aegisops-web:local .

up-app: ## run AegisOps itself in containers: dashboard http://127.0.0.1:3110, API http://127.0.0.1:8110
	docker compose --profile app up -d --build migrate api worker web

down-app: ## stop the AegisOps containers (infrastructure keeps running)
	docker compose --profile app stop api worker web

health: ## call the API health endpoint
	@curl -fsS http://127.0.0.1:8100/health && echo

faults: ## list the faults the simulation can inject
	uv run python simulated-environment/fault-injection/inject.py list

inject: ## inject a fault: make inject f=db_connection_exhaustion
	uv run python simulated-environment/fault-injection/inject.py inject $(f)

clear-faults: ## clear every fault and roll back bad deployments
	uv run python simulated-environment/fault-injection/inject.py clear all

langfuse: ## start self-hosted Langfuse on http://127.0.0.1:3103 (heavy: about 2 GB of memory)
	$(DOCKER) compose --profile langfuse up -d

grafana: ## open-ready URLs of the observability stack
	@echo "Grafana    http://127.0.0.1:3101  (dashboards: AegisOps folder)"
	@echo "Prometheus http://127.0.0.1:9091"
	@echo "Langfuse   http://127.0.0.1:3103  (after make langfuse)"

evaluate: ## offline agent evaluation against the regression baseline
	set -a && . ./.env && set +a && uv run aegisops-eval

evaluate-llm: ## evaluation with the local model and LLM judges (slow)
	set -a && . ./.env && set +a && uv run aegisops-eval --model ollama:qwen3:14b --judge

promptfoo: ## prompt regression, model comparison and injection tests
	uv run python evaluations/promptfoo/build_tests.py
	cd evaluations/promptfoo && npx --yes promptfoo@0.126.0 eval -c promptfooconfig.yaml --no-progress-bar

USERS ?= 40
DURATION ?= 60
load-test: ## load test the running API: "api" profile then "investigations" profile; results on the Performance page
	mkdir -p tests/performance/results
	uv run locust -f tests/performance/locustfile.py --host http://127.0.0.1:8100 --headless -u $(USERS) -r 10 \
		-t $(DURATION)s --csv tests/performance/results/api --only-summary DashboardUser OperatorUser ToolUser
	uv run locust -f tests/performance/locustfile.py --host http://127.0.0.1:8100 --headless -u 5 -r 5 \
		-t $(DURATION)s --csv tests/performance/results/inv --only-summary InvestigatorUser
	uv run python tests/performance/summarise.py tests/performance/results/api $(USERS) $(DURATION) tests/performance/results/inv

.PHONY: e2e security docker-build up-app down-app api-prod worker evaluate-llm promptfoo seed web web-build langfuse grafana faults inject clear-faults help setup start stop migrate migration api mcp test lint format typecheck check health evaluate load-test
