# Enoch — common development commands. Run from the repository root.
# Note: the folder path contains a space, so all paths here are relative.

PYTHON := /opt/homebrew/bin/python3.14
VENV   := backend/.venv

.PHONY: help setup dev-backend dev-frontend test test-backend test-frontend test-db-up test-db-down \
        test-integration test-model test-llm lint format db-push

help:
	@echo "make setup         Create the backend venv and install all dependencies"
	@echo "make dev-backend   Run the API on http://127.0.0.1:8000"
	@echo "make dev-frontend  Run the web app on http://127.0.0.1:5173"
	@echo "make test          Run backend and frontend tests (integration tests skipped)"
	@echo "make test-integration  Start a throwaway local Postgres and run all backend tests"
	@echo "make test-model    Run the tests that load the real embedding model"
	@echo "make test-llm      Run end-to-end answer tests with the real Ollama model"
	@echo "make lint          Lint and type-check both apps"
	@echo "make format        Auto-format both apps"
	@echo "make db-push       Apply new migrations to the linked Supabase project"

setup:
	test -d $(VENV) || $(PYTHON) -m venv $(VENV)
	$(VENV)/bin/pip install -U pip
	$(VENV)/bin/pip install -e "backend[dev]"
	cd frontend && npm install

dev-backend:
	cd backend && .venv/bin/uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

dev-frontend:
	cd frontend && npm run dev

test: test-backend test-frontend

test-backend:
	cd backend && .venv/bin/pytest

test-frontend:
	cd frontend && npm test

test-model:
	cd backend && ENOCH_RUN_MODEL_TESTS=1 .venv/bin/pytest -m model

test-llm:
	cd backend && ENOCH_RUN_LLM_TESTS=1 .venv/bin/pytest -m llm -v

# Throwaway Postgres + pgvector for integration tests. Bound to 127.0.0.1 only,
# never the Wi-Fi; never point these tests at enoch-dev.
TEST_DB_URL := postgresql://postgres:postgres@127.0.0.1:55432/postgres

test-db-up:
	docker run -d --rm --name enoch-test-db -e POSTGRES_PASSWORD=postgres \
		-p 127.0.0.1:55432:5432 pgvector/pgvector:pg17
	@until docker exec enoch-test-db pg_isready -U postgres >/dev/null 2>&1; do sleep 1; done; sleep 2

test-db-down:
	docker stop enoch-test-db

test-integration: test-db-up
	cd backend && TEST_DATABASE_URL=$(TEST_DB_URL) .venv/bin/pytest; \
		status=$$?; docker stop enoch-test-db >/dev/null; exit $$status

lint:
	cd backend && .venv/bin/ruff check . && .venv/bin/ruff format --check .
	cd frontend && npm run lint && npm run typecheck && npm run format:check

format:
	cd backend && .venv/bin/ruff check --fix . && .venv/bin/ruff format .
	cd frontend && npm run format

db-push:
	supabase db push --remote
# --- Add to the Makefile -------------------------------------------------------------
# 1) Append " eval" to the .PHONY list.
# 2) Add this line to the help target:
#	@echo "make eval          Run the RAG benchmark (needs Docker + Ollama). LABEL=name EVAL_ARGS=..."
# 3) Add the block below (recipe lines must start with a TAB).

EVAL_DB_URL := postgresql://postgres:postgres@127.0.0.1:55433/postgres
LABEL ?= run
EVAL_ARGS ?=

eval:
	@test -f data/evaluation/documents/nist-ai-rmf-1.0.pdf || ./scripts/fetch_eval_docs.sh
	cd backend && .venv/bin/python -m app.evaluation.synthetic ../data/evaluation/documents
	docker run -d --rm --name enoch-eval-db -e POSTGRES_PASSWORD=postgres \
		-p 127.0.0.1:55433:5432 pgvector/pgvector:pg17 >/dev/null
	@until docker exec enoch-eval-db pg_isready -U postgres >/dev/null 2>&1; do sleep 1; done; sleep 2
	cd backend && EVAL_DATABASE_URL=$(EVAL_DB_URL) .venv/bin/python -m app.evaluation.run_eval \
		--init-db --label $(LABEL) $(EVAL_ARGS); \
		status=$$?; docker stop enoch-eval-db >/dev/null; exit $$status
# --- Add to the Makefile -------------------------------------------------------------
# 1) Append " dev" to the .PHONY list.
# 2) Add this line to the help target:
#	@echo "make dev           Run the API and the web app together (Ctrl+C stops both)"
# 3) Add the block below (recipe lines must start with a TAB).

# Runs dev-backend and dev-frontend in parallel in one terminal. Ctrl+C reaches both,
# because they share the terminal's process group. Both stay bound to 127.0.0.1.
dev:
	@echo "API      http://127.0.0.1:8000/api/v1/health"
	@echo "Web app  http://127.0.0.1:5173  (Ctrl+C stops both)"
	@$(MAKE) --no-print-directory -j2 dev-backend dev-frontend
