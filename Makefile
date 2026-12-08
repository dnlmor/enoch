# Enoch — common development commands. Run from the repository root.
# Note: the folder path contains a space, so all paths here are relative.

PYTHON := /opt/homebrew/bin/python3.14
VENV   := backend/.venv

.PHONY: help setup dev-backend dev-frontend test test-backend test-frontend lint format db-push

help:
	@echo "make setup         Create the backend venv and install all dependencies"
	@echo "make dev-backend   Run the API on http://127.0.0.1:8000"
	@echo "make dev-frontend  Run the web app on http://127.0.0.1:5173"
	@echo "make test          Run backend and frontend tests"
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

lint:
	cd backend && .venv/bin/ruff check . && .venv/bin/ruff format --check .
	cd frontend && npm run lint && npm run typecheck && npm run format:check

format:
	cd backend && .venv/bin/ruff check --fix . && .venv/bin/ruff format .
	cd frontend && npm run format

db-push:
	supabase db push --remote
