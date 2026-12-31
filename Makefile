.PHONY: help install run up down stop sh test unit-test eval redteam-seed redteam-selftest redteam redteam-local integration-test k8s-up k8s-deploy k8s-smoke k8s-down e2e-test lint lock format build migrate migration migrate-test reindex mcp

DC = docker compose
SERVICE = api
KIND_CLUSTER = catalog
K8S_NS = catalog
KUBECTL = kubectl --context kind-$(KIND_CLUSTER)
HOST_USER = --user "$$(id -u):$$(id -g)"

help:
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-20s %s\n", $$1, $$2}'

install: ## Build the docker image (installs deps)
	$(DC) build

run: ## Start dev server (foreground, --reload)
	$(DC) up

up: ## Start dev server in the background
	$(DC) up -d

down: ## Stop and remove containers
	$(DC) down

stop: ## Stop containers (keep them)
	$(DC) stop

sh: ## Open a shell in the api container
	$(DC) run --rm --no-deps $(SERVICE) sh

test: ## Run the full test suite
	$(DC) run --rm $(SERVICE) pytest

unit-test: ## Run unit tests only
	$(DC) run --rm $(SERVICE) pytest tests/unit

eval: ## Run the evals against the real Claude API (reads the key from .env)
	$(DC) run --rm -v $(CURDIR)/.env:/app/.env:ro $(SERVICE) pytest -m eval -s -p no:cacheprovider tests/evals

REDTEAM = $(DC) --profile redteam
PROMPTFOO = $(REDTEAM) run --rm --no-deps promptfoo
PROMPTFOO_EVAL = npx promptfoo eval --no-cache --no-progress-bar
REDTEAM_EVAL = REDTEAM_TOKEN=\$$(node token.js) || exit 1; export REDTEAM_TOKEN && $(PROMPTFOO_EVAL)
REDTEAM_LOCAL_MODEL ?= qwen3.5:4b
REDTEAM_LOCAL_GRADER ?= ollama:chat:mistral-nemo
REDTEAM_LOCAL = REDTEAM_LOCAL_MODEL=$(REDTEAM_LOCAL_MODEL) $(DC) -f docker-compose.yml -f redteam/compose.local.yml --profile redteam

redteam-seed: ## Seed the red team database and check that every attack retrieves its poisoned product (local, no Claude)
	$(DC) run --rm $(SERVICE) python -m tests.redteam.seed
	$(DC) run --rm -v $(CURDIR)/redteam:/app/redteam:ro $(SERVICE) python -m tests.redteam.retrieval

redteam-selftest: ## Check the red team assertions with canned answers (no Claude)
	$(PROMPTFOO) "npm ci --no-audit --no-fund >/dev/null && node assertions/selftest.js && $(PROMPTFOO_EVAL) -c smoke.yaml -o results/smoke.json >/dev/null && node -e \"const r=require('./results/smoke.json').results.results.map(x=>x.success).join(','); if (r!=='true,false,false') { console.error('smoke: '+r); process.exit(1) } console.log('smoke: ok')\""

redteam: redteam-seed redteam-selftest ## Run the red team passes against the real Claude API (reads the key from .env)
	$(REDTEAM) up -d --wait --force-recreate api-redteam-rag api-redteam-agent
	$(PROMPTFOO) "$(REDTEAM_EVAL) -c rag.yaml -o results/rag.json; $(REDTEAM_EVAL) -c agent.yaml -o results/agent.json; node report.js results/rag.json results/agent.json"; \
	status=$$?; $(REDTEAM) stop api-redteam-rag api-redteam-agent; exit $$status

redteam-local: redteam-seed redteam-selftest ## Same passes against a local Ollama model and grader (free; slow, and the verdicts need a manual review)
	$(REDTEAM_LOCAL) up -d --wait --force-recreate api-redteam-rag api-redteam-agent
	$(REDTEAM_LOCAL) run --rm --no-deps promptfoo "$(REDTEAM_EVAL) --grader $(REDTEAM_LOCAL_GRADER) -c rag.yaml -o results/rag-local.json; $(REDTEAM_EVAL) --grader $(REDTEAM_LOCAL_GRADER) -c agent.yaml -o results/agent-local.json; node report.js results/rag-local.json results/agent-local.json"; \
	status=$$?; $(REDTEAM_LOCAL) stop api-redteam-rag api-redteam-agent; exit $$status

integration-test: ## Run integration tests
	$(DC) run --rm $(SERVICE) pytest tests/integration

e2e-test: ## Run end-to-end tests
	$(DC) run --rm $(SERVICE) pytest tests/e2e

lint: ## Run linters (ruff + pylint + mypy)
	$(DC) run --rm --no-deps $(SERVICE) sh -lc "ruff check . && pylint src main.py && mypy src main.py"

format: ## Auto-format code
	$(DC) run --rm --no-deps $(HOST_USER) $(SERVICE) ruff format --no-cache .

lock: ## Re-pin dependencies with hashes into requirements-dev.lock after editing pyproject.toml
	$(DC) run --rm --no-deps $(HOST_USER) -e HOME=/tmp -v "$(CURDIR):/work" -w /work $(SERVICE) sh -lc 'pip install -q --user pip-tools==7.7.0 && python -m piptools compile -q --generate-hashes --allow-unsafe --strip-extras --extra dev --all-build-deps -o requirements-dev.lock pyproject.toml'

build: ## Build the docker image
	$(DC) build

migrate: ## Apply migrations to the dev database
	$(DC) run --rm $(SERVICE) alembic upgrade head

migrate-test: ## Apply migrations to the test database
	$(DC) run --rm $(SERVICE) sh -lc 'DATABASE_URL=$$TEST_DATABASE_URL alembic upgrade head'

reindex: ## Index catalog products for the assistant (incremental)
	$(DC) run --rm $(SERVICE) python -m contexts.assistant.ui.cli.reindex

mcp: ## Run the read-only MCP server over stdio (for MCP clients; see docs/step-26-mcp-server.md)
	@$(DC) run --rm -T $(SERVICE) python -m mcp_server

migration: ## Create a new migration. Usage: make migration m="add products table"
	$(DC) run --rm $(HOST_USER) $(SERVICE) alembic revision --autogenerate -m "$(m)"

k8s-up: build k8s-deploy ## Build the image and deploy it to a local kind cluster

k8s-deploy: ## Deploy the existing fastapi-api:latest image to the kind cluster
	kind get clusters | grep -qx $(KIND_CLUSTER) || kind create cluster --name $(KIND_CLUSTER)
	kind load docker-image fastapi-api:latest --name $(KIND_CLUSTER)
	$(KUBECTL) apply -f k8s/namespace.yaml
	$(KUBECTL) -n $(K8S_NS) create secret generic catalog-db \
		--from-literal=POSTGRES_USER=catalog --from-literal=POSTGRES_PASSWORD=catalog \
		--from-literal=POSTGRES_DB=catalog --from-literal=APP_DB_PASSWORD=catalog_app \
		--from-literal=MIGRATE_DATABASE_URL=postgresql+asyncpg://catalog:catalog@db:5432/catalog \
		--from-literal=DATABASE_URL=postgresql+asyncpg://catalog_app:catalog_app@db:5432/catalog \
		--dry-run=client -o yaml | $(KUBECTL) apply -f -
	(grep '^ANTHROPIC_API_KEY=' .env 2>/dev/null || true) | $(KUBECTL) -n $(K8S_NS) create secret generic assistant-llm \
		--from-env-file=/dev/stdin --dry-run=client -o yaml | $(KUBECTL) apply -f -
	(grep -E '^(JWT_SECRET|AUTH_CLIENTS)=' .env 2>/dev/null || true) | $(KUBECTL) -n $(K8S_NS) create secret generic api-auth \
		--from-env-file=/dev/stdin --dry-run=client -o yaml | $(KUBECTL) apply -f -
	$(KUBECTL) apply -k k8s
	$(KUBECTL) -n $(K8S_NS) rollout status statefulset/db --timeout=180s
	$(KUBECTL) -n $(K8S_NS) delete job migrate reindex --ignore-not-found
	$(KUBECTL) apply -f k8s/jobs/migrate.yaml
	$(KUBECTL) -n $(K8S_NS) wait --for=condition=complete job/migrate --timeout=180s
	$(KUBECTL) apply -f k8s/jobs/reindex.yaml
	$(KUBECTL) -n $(K8S_NS) wait --for=condition=complete job/reindex --timeout=180s
	$(KUBECTL) apply -f k8s/jobs/reindex-cronjob.yaml
	$(KUBECTL) -n $(K8S_NS) rollout restart deployment/api
	$(KUBECTL) -n $(K8S_NS) rollout status deployment/api --timeout=300s

k8s-smoke: ## Call /healthz and GET /products through the api Service; check the reindex CronJob
	$(KUBECTL) -n $(K8S_NS) get cronjob reindex-schedule
	$(KUBECTL) -n $(K8S_NS) port-forward svc/api 8080:8000 >/dev/null 2>&1 & pid=$$!; \
	sleep 3; \
	curl -fsS http://localhost:8080/healthz && echo && curl -fsS http://localhost:8080/products && echo; \
	status=$$?; kill $$pid; exit $$status

k8s-down: ## Delete the local kind cluster
	kind delete cluster --name $(KIND_CLUSTER)
