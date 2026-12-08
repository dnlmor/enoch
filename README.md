# Enoch

A document-grounded RAG assistant: upload PDFs, ask questions, get answers with page citations — and an honest "I couldn't find this" when the documents don't say.

> **Status:** Version 1, Milestone 1 (repository skeleton). Not usable yet.

## Stack

- **Frontend:** React + TypeScript + Vite + Tailwind CSS
- **Backend:** Python 3.14 + FastAPI
- **Database:** Supabase Postgres + pgvector
- **Embeddings:** `BAAI/bge-small-en-v1.5` (Sentence Transformers, local)
- **LLM:** `qwen3:4b-instruct` via Ollama (local)

## Local setup (macOS, Apple Silicon)

Prerequisites: Python 3.14 (Homebrew), Node.js, Ollama, Supabase CLI, access to the Supabase project.

```bash
make setup                                   # backend venv + all dependencies
cp backend/.env.example backend/.env         # then fill in DATABASE_URL
cp frontend/.env.example frontend/.env
ollama pull qwen3:4b-instruct
supabase link --project-ref <project-ref>    # once
make db-push                                 # apply migrations
```

Run in two terminals:

```bash
make dev-backend    # http://127.0.0.1:8000/api/v1/health
make dev-frontend   # http://127.0.0.1:5173
```

Checks: `make test`, `make lint`, `make format`.

## Security notes

- `backend/.env` holds the database password and is never committed.
- Every `VITE_` variable is visible in the browser — public configuration only.
- Both dev servers listen on `127.0.0.1` only.

## License

To be decided.
