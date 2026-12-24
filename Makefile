# AgentCanvas monorepo tasks. Run `make help`.
.PHONY: help setup crewai framework mastra infra dev-api dev-fake dev-web docker-up docker-matura docker-matura-down \
  docker-matura-logs docker-matura-backup docker-matura-restore docker-down docker-logs docker-doctor backup restore \
  docker-support-bundle docker-dumps test test-api test-web e2e copilot-evals framework-versions framework-bump screenshots demo lint fmt \
  schema clients gallery migrate check ci ci-full hooks docs connector-check

help:       ## show targets
	@grep -E '^[a-z-]+:.*## ' Makefile | sed 's/:.*## /\t/'

setup:      ## install Python and web dependencies
	cd apps/api && uv sync
	cd apps/web && pnpm install

crewai:     ## CrewAI flows (S27): CrewAI in its own Python environment, apps/api/.frameworks/crewai, from its lock as in the image
	cd apps/api && uv venv --allow-existing --python 3.13 .frameworks/crewai \
	  && uv pip sync --require-hashes --python .frameworks/crewai/bin/python framework-locks/crewai.txt

framework:  ## mixed flows (S28), ADK (S29), Pydantic AI and Agno (S32), Agent Framework (S33), Strands and LlamaIndex (S35) workflows: a framework in its own environment, e.g. make framework FW=agno
	cd apps/api && uv venv --allow-existing --python $(if $(filter crewai,$(FW)),3.13,3.14) .frameworks/$(FW) \
	  && uv pip sync --require-hashes --python .frameworks/$(FW)/bin/python framework-locks/$(FW).txt

mastra:     ## Mastra workflows (S36): Mastra and its flow runtime from npm, as pinned by package-lock.json, in apps/api/.frameworks/mastra (needs Node.js 22.18+)
	cd apps/api && mkdir -p .frameworks/mastra && cp agentcanvas/adapters/mastra/package.json agentcanvas/adapters/mastra/package-lock.json .frameworks/mastra/ \
	  && npm ci --prefix .frameworks/mastra --no-audit --no-fund --loglevel=error

infra:      ## start local Postgres (Docker; ports on 127.0.0.1 only)
	docker compose -f infra/docker-compose.yml up -d postgres

dev-api:    ## API with real models (needs provider keys)
	cd apps/api && uv run uvicorn agentcanvas.api.main:app --reload --port 8000

dev-fake:   ## API with scripted fake models (no keys)
	cd apps/api && uv run uvicorn agentcanvas.dev.fake_server:app --reload --port 8000

dev-web:    ## web app on http://localhost:5173
	cd apps/web && pnpm dev

comma := ,
LOCAL_COMPOSE = docker compose -f infra/compose.local.yml $(if $(wildcard infra/.env.local),--env-file infra/.env.local)
# a value in infra/.env.local, quotes taken off: the shell's environment would win over the file in compose, so
# `make docker-up` passes FRAMEWORKS on only when it comes from the command line, the environment or this file
local_env = $(shell sed -n 's/^$(1)=//p' infra/.env.local 2>/dev/null | tail -n 1 | sed 's/^"\(.*\)"$$/\1/')
DOCKER_FRAMEWORKS = $(or $(FRAMEWORKS),$(call local_env,FRAMEWORKS),all)
# where the web app answers: the port Docker actually published (WEB_PORT, WEB_BIND)
web_address = $$($(1) port web 8080 2>/dev/null | head -n 1 | sed 's/^0\.0\.0\.0:/localhost:/; s/^127\.0\.0\.1:/localhost:/')
docker-up:  ## the whole app in Docker on http://localhost:7777 (builds the images) with every framework; FRAMEWORKS=none (or ids, here or in infra/.env.local) for fewer
	GIT_SHA="$$(git rev-parse HEAD 2>/dev/null)" FRAMEWORKS="$(DOCKER_FRAMEWORKS)" \
	  WITH_MASTRA=$(if $(filter all mastra,$(subst $(comma), ,$(DOCKER_FRAMEWORKS))),true,false) \
	  $(LOCAL_COMPOSE) up -d --build --wait
	@echo "AgentCanvas is running on http://$(call web_address,$(LOCAL_COMPOSE))"

MATURA_COMPOSE = docker compose -p agentcanvas-matura -f infra/compose.local.yml -f infra/compose.matura.yml \
  --env-file infra/.env.matura
docker-matura: ## the app in Docker, signing in through a Matura on this computer (needs infra/.env.matura)
	@test -f infra/.env.matura || { echo "copy infra/.env.matura.example to infra/.env.matura and fill it in"; exit 1; }
	GIT_SHA="$$(git rev-parse HEAD 2>/dev/null)" $(MATURA_COMPOSE) up -d --build --wait
	@echo "AgentCanvas is running on http://$(call web_address,$(MATURA_COMPOSE))"

docker-matura-down: ## stop it (your data stays)
	$(MATURA_COMPOSE) down

docker-matura-logs: ## follow its logs
	$(MATURA_COMPOSE) logs -f

docker-matura-backup: ## back up the Docker app with Matura into backups/ (as make backup, BACKUP= too)
	@mkdir -p backups
	COMPOSE="$(MATURA_COMPOSE)" infra/scripts/backup.sh "$(or $(BACKUP),backups/agentcanvas-matura-$(STAMP).dump)"

docker-matura-restore: ## replace its data with a backup: make docker-matura-restore DUMP=backups/<name>.dump
	@test -n "$(DUMP)" || { echo "usage: make docker-matura-restore DUMP=backups/<name>.dump"; exit 1; }
	COMPOSE="$(MATURA_COMPOSE)" infra/scripts/restore.sh "$(DUMP)"

docker-down: ## stop the Docker app (your data stays; add -v to the compose command to delete it)
	$(LOCAL_COMPOSE) down

docker-logs: ## follow the Docker app's logs
	$(LOCAL_COMPOSE) logs -f

docker-doctor: ## check what the running Docker app's settings name: database, sandbox, egress, models (agentcanvas.doctor)
	$(LOCAL_COMPOSE) exec api python -m agentcanvas.doctor

docker-support-bundle: ## one archive for a request for help: versions, settings, state and errors; no content, names or keys
	@$(LOCAL_COMPOSE) logs --no-color --since 24h api | $(LOCAL_COMPOSE) exec -T api \
		python -m agentcanvas.support_bundle --logs - --out - > agentcanvas-support.zip
	@echo "agentcanvas-support.zip: look through it before you send it"

STAMP = $(shell date -u +%Y%m%dT%H%M%SZ)
backup:     ## back up the Docker app (database, workspaces, a manifest) into backups/; BACKUP=backups/<name>.dump to choose
	@mkdir -p backups
	COMPOSE="$(LOCAL_COMPOSE)" infra/scripts/backup.sh "$(or $(BACKUP),backups/agentcanvas-$(STAMP).dump)"

restore:    ## replace the Docker app's data with a backup: make restore DUMP=backups/<name>.dump
	@test -n "$(DUMP)" || { echo "usage: make restore DUMP=backups/<name>.dump (make backup writes them)"; exit 1; }
	COMPOSE="$(LOCAL_COMPOSE)" infra/scripts/restore.sh "$(DUMP)"

docker-dumps: ## copy the dumps taken before each start's migrations (the predump service) into backups/ and list them
	@mkdir -p backups
	$(LOCAL_COMPOSE) run --rm --no-deps -T --entrypoint tar predump -C /backups -cf - . | tar -C backups -xf -
	@ls -l backups/pre-migrate-*.dump 2>/dev/null || echo "none yet: one is taken each time the app starts on a database it already set up"

test: test-api test-web  ## all unit/integration tests

test-api:
	cd apps/api && uv run pytest -q

test-web:
	cd apps/web && pnpm test && pnpm exec vitest run --root ../../packages/client-ts

e2e:        ## Playwright end-to-end (starts servers itself)
	cd apps/web && pnpm e2e

MODEL ?=
BASE_URL ?=
ENGINE ?= loop
OUT ?= $(CURDIR)/copilot-evals.json
copilot-evals: ## the Copilot evaluation, every suite, on this computer: the project's default model, or MODEL=provider:model [BASE_URL=http://host:port/v1] (MODEL=demo: the offline demo Copilot) ENGINE=loop|deepagents OUT=report.json
	cd apps/api && uv run python -m agentcanvas.copilot.evals $(if $(MODEL),--model "$(MODEL)") $(if $(BASE_URL),--base-url "$(BASE_URL)") --engine "$(ENGINE)" --suite all --out "$(OUT)"

connector-check: ## check business connector manifests as a reviewer would, then the conformance suite; FILE=my_app.json checks your own file(s), ID=jira one connector's cases
	cd apps/api && uv run python -m agentcanvas.connectors.check $(abspath $(FILE))
	$(if $(FILE),,cd apps/api && uv run pytest -q -p no:cacheprovider tests/test_connector_manifest.py tests/test_connector_conformance.py $(if $(ID),-k "$(ID)"))

framework-versions: ## which agent framework pins are behind their latest release, with each one's changelog
	cd apps/api && uv run python scripts/framework_versions.py

framework-bump: ## move one framework pin everywhere it is written: make framework-bump PKG=crewai VERSION=1.15.39
	cd apps/api && uv run python scripts/framework_versions.py bump "$(PKG)" "$(VERSION)"
	cd apps/api && uv run python scripts/framework_versions.py lock
	cd apps/api && uv run pytest -q -p no:cacheprovider tests/test_framework_pins.py tests/test_framework_versions.py

screenshots: ## retake the pictures in docs/user-guide/img (fake-model server, made-up data)
	d=$$(mktemp -d) && cd apps/web && DATABASE_URL="sqlite+aiosqlite:///$$d/shots.db" AGENTCANVAS_WORKSPACES_DIR="$$d/ws" \
	  SCREENSHOTS=1 E2E_PROD=1 npx playwright test e2e/screenshots.spec.ts; rc=$$?; rm -rf "$$d"; exit $$rc

demo:       ## record the README's demo, docs/assets/demo.gif and demo.mp4 (fake-model server, made-up data; needs ffmpeg)
	d=$$(mktemp -d) && cd apps/web && DATABASE_URL="sqlite+aiosqlite:///$$d/demo.db" AGENTCANVAS_WORKSPACES_DIR="$$d/ws" \
	  DEMO=1 E2E_PROD=1 npx playwright test e2e/demo.spec.ts --trace off --output "$$d/out" \
	  && ../../scripts/demo-gif.sh "$$d/out/demo-demo/video.webm"; rc=$$?; rm -rf "$$d"; exit $$rc

lint:       ## ruff, pyright, import contracts, tsc, oxlint (the API clients in packages/client-* and the CLI too)
	cd apps/api && uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run lint-imports
	cd apps/api && uv run ruff check ../../packages/client-python --config pyproject.toml && uv run pyright -p ../../packages/client-python
	cd apps/api && uv run ruff check ../../packages/cli --config pyproject.toml && uv run ruff format --check ../../packages/cli && uv run pyright -p ../../packages/cli
	cd apps/api && uv run ruff check ../../.github/actions/agentcanvas --config pyproject.toml && uv run ruff format --check --config pyproject.toml ../../.github/actions/agentcanvas
	cd apps/web && pnpm typecheck && pnpm lint && pnpm exec tsc -p ../../packages/client-ts

fmt:        ## format Python
	cd apps/api && uv run ruff format . && uv run ruff check --fix .

schema:     ## export IR JSON Schema + node manifests to packages/ir-schema, the site's API reference, then the API clients from its openapi.json
	cd apps/api && uv run python scripts/export_ir_schema.py
	$(MAKE) clients

clients:    ## the Python and TypeScript API clients (packages/client-python, packages/client-ts) from packages/ir-schema/openapi.json
	cd apps/api && uv run python scripts/gen_clients.py

gallery:    ## the packs and index that come with the server (registry/gallery), from the templates whose steps do real work
	cd apps/api && uv run python scripts/build_gallery.py

migrate:    ## apply database migrations (DATABASE_URL)
	cd apps/api && uv run alembic upgrade head

# what `make schema` and `pnpm gen` write from a source (tests/test_generated_copies.py compares two of them too)
GENERATED := packages/ir-schema apps/web/src/api/generated.ts apps/web/src/ir/generated.ts \
  apps/web/src/help/diagnostics.generated.json apps/api/agentcanvas/copilot/knowledge/user-guide \
  packages/client-python packages/client-ts docs/user-guide/api-reference
check:      ## every CI gate except e2e and the docs build (lint, formats, types, contracts, schema/type drift, tests, build)
	$(MAKE) lint
	$(MAKE) schema
	cd apps/web && pnpm gen
	git diff --exit-code -- $(GENERATED)
	@test -z "$$(git status --porcelain -- $(GENERATED))" || { git status --short -- $(GENERATED); echo "generated but not committed"; exit 1; }
	$(MAKE) test
	cd apps/web && pnpm build

ci:         ## local CI, the default gates: check, strict docs build, dependency audit, Helm lint (see scripts/ci-local.sh)
	scripts/ci-local.sh default

ci-full:    ## local CI, everything: framework environments, the full API suite, images and compose, e2e (slow)
	scripts/ci-local.sh full

hooks:      ## run lint, types and web tests before every git push (skip once with --no-verify)
	git config core.hooksPath .githooks
	@echo "pre-push hook installed"

docs:       ## documentation site on http://localhost:8001 (MkDocs Material)
	uvx --from mkdocs==1.6.1 --with mkdocs-material==9.8.1 mkdocs serve -a localhost:8001
