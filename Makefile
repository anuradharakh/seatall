# SeatAll — local development commands. Run from the repo root:  make help
#
# Python 3.10+ is required (3.12 recommended — same as Cloud Run).
# Override the interpreter if needed:  make setup PYTHON=/path/to/python3.12

SHELL      := /bin/bash
API_DIR    := apps/api
BOOKING_DIR:= apps/fake_booking
EVENTS_DIR  := apps/events
WEB_DIR    := apps/mobile
PYTHON     ?= $(shell command -v python3.12 || command -v python3.11 || command -v python3.10 || echo python3)
VENV       := $(API_DIR)/.venv
VPY        := $(abspath $(VENV))/bin/python
BPY        := $(abspath $(BOOKING_DIR))/.venv/bin/python
EPY        := $(abspath $(EVENTS_DIR))/.venv/bin/python

.DEFAULT_GOAL := help
.PHONY: help setup env db-up db-down db-reset db-check migrate migrate-down migrate-redo seed fresh reset-demo \
        test-db test test-booking test-events events-venv ingest compile embed mood webhook psql-events api triggers booking booking-venv web psql status eval-routing eval-yes eval-validate eval-scenarios eval-events

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-13s\033[0m %s\n", $$1, $$2}'

# ── Setup ────────────────────────────────────────────────────────────────────

setup: ## Create apps/api/.venv (Python 3.10+) and install requirements
	@$(PYTHON) -c 'import sys; v=sys.version_info; sys.exit(0 if v >= (3,10) else 1)' \
	  || { echo "Python 3.10+ needed, found $$($(PYTHON) --version 2>&1) at $(PYTHON)."; \
	       echo "Install one:  brew install python@3.12   then re-run: make setup"; exit 1; }
	@if [ -x "$(VPY)" ] && ! "$(VPY)" -c 'import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)'; then \
	  echo "Existing $(VENV) uses Python < 3.10 — recreating it"; rm -rf "$(VENV)"; fi
	@[ -x "$(VPY)" ] || $(PYTHON) -m venv $(VENV)
	@$(VPY) -m pip install --quiet --upgrade pip
	@$(VPY) -m pip install --quiet -r $(API_DIR)/requirements.txt pytest
	@echo "OK: $$($(VPY) --version) in $(VENV)"
	@$(MAKE) --no-print-directory env
	@$(MAKE) --no-print-directory accounts

accounts: ## Create apps/api/seed/accounts.local.json (who is whose Google account) from the example if missing
	@if [ ! -f $(API_DIR)/seed/accounts.local.json ]; then \
	  cp $(API_DIR)/seed/accounts.local.example.json $(API_DIR)/seed/accounts.local.json; \
	  echo "Created $(API_DIR)/seed/accounts.local.json from the example (the shared seatall.test.* accounts)."; \
	  echo "To use your own Google accounts, edit it: one line per seed person (alberto, anu, beste, minhae, sam)."; \
	  echo "It is git-ignored: never commit it. Then run:  make seed"; \
	else \
	  echo "$(API_DIR)/seed/accounts.local.json already exists (left untouched). It maps: $$($(VPY) -c 'import json;print(", ".join(k for k in json.load(open("$(API_DIR)/seed/accounts.local.json")) if not k.startswith("_")))' 2>/dev/null || echo "?")"; \
	fi

env: ## Create apps/api/.env from .env.example if it does not exist
	@if [ ! -f $(API_DIR)/.env ]; then cp $(API_DIR)/.env.example $(API_DIR)/.env; \
	  echo "Created $(API_DIR)/.env from .env.example — fill in your real keys (GCP, Places, ...)"; \
	else \
	  grep -q '^DATABASE_URL=' $(API_DIR)/.env || echo "WARNING: DATABASE_URL missing in $(API_DIR)/.env (see .env.example)"; \
	  grep -q '^TEST_DATABASE_URL=' $(API_DIR)/.env || echo "WARNING: TEST_DATABASE_URL missing in $(API_DIR)/.env (see .env.example)"; \
	fi

# ── Local Postgres (Docker) ──────────────────────────────────────────────────

db-up: ## Start local Postgres 16 + pgvector and wait until healthy
	@command -v docker >/dev/null || { echo "docker not found — open Docker Desktop / fix PATH"; exit 1; }
	@docker compose up -d
	@printf "Waiting for Postgres"; for i in $$(seq 1 30); do \
	  [ "$$(docker inspect -f '{{.State.Health.Status}}' seatall-postgres 2>/dev/null)" = "healthy" ] && { echo " — healthy"; exit 0; }; \
	  printf "."; sleep 2; done; echo " — not healthy after 60 s (docker compose logs postgres)"; exit 1

db-down: ## Stop local Postgres (data is kept)
	@docker compose down

db-reset: ## DELETE all local Postgres data and start fresh (asks first)
	@read -p "This deletes ALL local database data. Type 'yes' to continue: " ans; [ "$$ans" = "yes" ] || { echo "Cancelled"; exit 1; }
	@docker compose down -v
	@$(MAKE) --no-print-directory db-up

db-check: ## Check the API can reach the database and the extensions exist
	@cd $(API_DIR) && $(VPY) -m scripts.db_check

psql: ## Open a psql shell on the local database
	@docker exec -it seatall-postgres psql -U seatall -d seatall

psql-events: ## Open psql on the events schema (seatall_events + one table per source), e.g. SELECT title, sources FROM seatall_events LIMIT 5;
	@docker exec -it -e PGOPTIONS="-c search_path=events" seatall-postgres psql -U events_app -d seatall

# ── Migrations ───────────────────────────────────────────────────────────────

events-venv: # internal: the events service has its own virtualenv
	@cd $(EVENTS_DIR) && { [ -x .venv/bin/python ] || $(PYTHON) -m venv .venv; } \
	  && .venv/bin/python -m pip install --quiet -r requirements-dev.txt

booking-venv: # internal: the booking service has its own virtualenv
	@cd $(BOOKING_DIR) && { [ -x .venv/bin/python ] || $(PYTHON) -m venv .venv; } \
	  && .venv/bin/python -m pip install --quiet -r requirements-dev.txt

migrate: booking-venv events-venv ## Apply all migrations: SeatAll (public) + LangGraph memory tables, then the booking service (schema booking) and the events service (schema events)
	@cd $(API_DIR) && $(VPY) -m alembic upgrade head && $(VPY) -m alembic current
	@cd $(API_DIR) && $(VPY) -m scripts.setup_langgraph
	@cd $(BOOKING_DIR) && $(BPY) -m scripts.setup_database && $(BPY) -m alembic upgrade head && $(BPY) -m alembic current
	@cd $(EVENTS_DIR) && $(EPY) -m scripts.setup_database && $(EPY) -m alembic upgrade head && $(EPY) -m alembic current

migrate-down: booking-venv events-venv ## Undo all migrations (alembic downgrade base) — local only
	@cd $(EVENTS_DIR) && $(EPY) -m alembic downgrade base
	@cd $(BOOKING_DIR) && $(BPY) -m alembic downgrade base
	@cd $(API_DIR) && $(VPY) -m alembic downgrade base

migrate-redo: booking-venv events-venv ## Downgrade to base and upgrade again (reversibility check) — local only
	@cd $(EVENTS_DIR) && $(EPY) -m alembic downgrade base
	@cd $(BOOKING_DIR) && $(BPY) -m alembic downgrade base
	@cd $(API_DIR) && $(VPY) -m alembic downgrade base && $(VPY) -m alembic upgrade head
	@cd $(API_DIR) && $(VPY) -m scripts.setup_langgraph
	@cd $(BOOKING_DIR) && $(BPY) -m scripts.setup_database && $(BPY) -m alembic upgrade head
	@cd $(EVENTS_DIR) && $(EPY) -m scripts.setup_database && $(EPY) -m alembic upgrade head

prod-accounts: ## Create the five sign-in accounts in the database named by DATABASE_URL in your shell (Cloud SQL via the proxy); ARGS=--dry-run first
	@[ -n "$$DATABASE_URL" ] || { echo "Set DATABASE_URL in this shell first (the Cloud SQL proxy address). Without it the script would use apps/api/.env, your LOCAL database."; exit 1; }
	@cd $(API_DIR) && $(VPY) -m scripts.create_accounts $(ARGS)

seed: ## Load all 12 people and the 4 demo groups (Wine Thursday, SeatAll Team, Veg Friends, Booking UI Test) into the local database (idempotent)
	@cd $(API_DIR) && $(VPY) -m scripts.seed $(ARGS)

reset-demo: ## DELETE all local plans, chats and groups, then reload the 4 demo groups with empty chats (keeps people, preferences, calendars; asks first)
	@read -p "This deletes ALL local plans, chats and groups (people and calendars are kept). Type 'yes' to continue: " ans; [ "$$ans" = "yes" ] || { echo "Cancelled"; exit 1; }
	@cd $(API_DIR) && $(VPY) -m scripts.reset_demo

e2e: ## Browser end-to-end tests (Playwright, headless): start make api, make booking and make web first; makes and removes its own "E2E …" data
	@cd apps/mobile && npx playwright test $(ARGS)

demo: ## A demo-ready machine: start Postgres, migrate, reset the demo data (asks first), load demo events; then start api, booking and web
	@$(MAKE) --no-print-directory db-up
	@$(MAKE) --no-print-directory migrate
	@curl -sf -o /dev/null http://localhost:8090/health || echo "Note: the booking service isn't running, so its venues keep their old seatings. Start it (make booking) and run make demo again for brunch and lunch tables."
	@$(MAKE) --no-print-directory reset-demo
	@$(MAKE) --no-print-directory seed-events
	@echo ""
	@echo "Ready. In three terminals: make api   make booking   make web   (then open http://localhost:19006)"

fresh: ## Rebuild the local schema from scratch and seed it (local only)
	@$(MAKE) --no-print-directory migrate-redo
	@$(MAKE) --no-print-directory seed

# ── Tests ────────────────────────────────────────────────────────────────────

test-db: ## Schema tests against seatall_test (needs db-up)
	@cd $(API_DIR) && $(VPY) -m pytest tests/db -v

test: test-booking ## All API tests (and the booking service's)
	@cd $(API_DIR) && $(VPY) -m pytest -q

test-booking: booking-venv ## Booking service tests (needs db-up)
	@cd $(BOOKING_DIR) && $(BPY) -m pytest -q

ingest: events-venv ## Fill the events table from a provider:  make ingest SOURCE=grok ARGS="--months 2"
	@cd $(EVENTS_DIR) && $(EPY) -m app.ingest --source $(SOURCE) $(ARGS)

seed-events: events-venv ## Load ~24 made-up demo events dated from today (local only, no API calls; replaces the last demo set)
	@cd $(EVENTS_DIR) && $(EPY) -m scripts.seed_demo

compile: events-venv ## Rebuild seatall_events from the source tables (free: nothing is fetched)
	@cd $(EVENTS_DIR) && $(EPY) -m app.compile

embed: events-venv ## Embed events that have no vector yet (Vertex AI; needs gcloud application-default login)
	@cd $(EVENTS_DIR) && $(EPY) -m app.embed

mood: events-venv ## Try a mood on the stored events:  make mood Q="cozy date night"  (or make mood ARGS=--all)
	@cd $(EVENTS_DIR) && $(EPY) -m app.mood $(if $(Q),"$(Q)",) $(ARGS)

webhook: events-venv ## Start the Muse webhook on :8097 (expose it with ngrok; print each user's URL: cd apps/events && python -m scripts.muse_show_urls <ngrok url>)
	@cd $(EVENTS_DIR) && $(EPY) -m uvicorn webhook.main:app --port 8097

test-events: events-venv ## Events Scout tests (needs db-up)
	@cd $(EVENTS_DIR) && $(EPY) -m pytest -q

# ── Run the app ──────────────────────────────────────────────────────────────

eval-scenarios: ## Play the agent scenarios through real Gemini on the test DB (ONLY=ids/tags REPEATS=n ROUTING=off/shadow/on)
	@cd $(API_DIR) && SEATALL_EVAL_LIVE=1 SEATALL_EVAL_ONLY=$(ONLY) SEATALL_EVAL_REPEATS=$(REPEATS) SEATALL_EVAL_ROUTING=$(ROUTING) $(VPY) -m pytest tests/db/test_scenarios_live.py -s -q -p no:warnings $(ARGS)

eval-validate: ## Check every agent scenario in evals/scenarios (no Gemini, no Jev, no database)
	@cd $(API_DIR) && $(VPY) scripts/eval_validate.py

eval-routing: ## Measure outing routing on evals/routing_cases.jsonl with real Jev (ARGS="--repeats 1 --only home")
	@cd $(API_DIR) && $(VPY) scripts/eval_routing.py $(ARGS)

eval-yes: ## Measure the booking yes check on evals/yes_cases.jsonl with real Jev (ARGS="--repeats 1")
	@cd $(API_DIR) && $(VPY) scripts/eval_yes.py $(ARGS)

eval-events: ## Events ranking: pairwise accuracy + top-3 leak rate on a frozen snapshot (ARGS=snapshot|suggest|accept; offline after snapshot)
	@cd $(API_DIR) && $(VPY) scripts/eval_events.py $(ARGS)

api: ## Start the API on http://localhost:8080
	@cd $(API_DIR) && $(VPY) -m uvicorn main:app --reload --host 0.0.0.0 --port 8080 --timeout-graceful-shutdown 2

triggers: ## Watch open plans and let SeatAll nudge the group (loop every 30 s; ARGS="once" or "loop 10 --advance-hours 25")
	@cd $(API_DIR) && $(VPY) -m scripts.run_agent_triggers $(or $(ARGS),loop)

booking: booking-venv ## Start the demo booking provider on http://localhost:8090 (state in Postgres: run make migrate first)
	@cd $(BOOKING_DIR) && $(BPY) -m uvicorn main:app --reload --host 0.0.0.0 --port 8090

web: ## Start the web app (Expo) against the local API
	@cd $(WEB_DIR) && { [ -f .env ] || echo "EXPO_PUBLIC_API_BASE_URL=http://localhost:8080" > .env; } \
	  && npm install && npx expo start --web --port 19006 -c

status: ## Show what is running locally
	@docker compose ps 2>/dev/null || true
	@curl -s -o /dev/null -w "API :8080      %{http_code}\n" http://localhost:8080/health || echo "API :8080      down"
	@curl -s -o /dev/null -w "Booking :8090  %{http_code}\n" http://localhost:8090/health || echo "Booking :8090  down"
	@curl -s -o /dev/null -w "Booking DB     %{http_code}  (/health/ready)\n" http://localhost:8090/health/ready || echo "Booking DB     down"
