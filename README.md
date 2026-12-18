# Enoch

A local, document-grounded assistant for English PDFs. Upload your documents, ask
questions, and get answers built only from them, with page citations, and an honest
"I couldn't find this in the selected documents" when they don't say.

> **Status:** Version 1, in development. Milestones 0–8 are done; next are slides
> (Milestone 9) and the Version 1 delivery (Milestone 10). Enoch runs locally on a
> MacBook; a public demo is planned for Version 1.5.

## What it does

- **Grounded answers with citations.** Every claim cites a passage; citations point to
  real pages. Answers that cite nothing, or cite something that was not retrieved, are
  withheld.
- **Honest refusals and partial answers.** If the documents don't cover a question,
  Enoch says so; if they cover only part of it, it answers that part and names what is
  missing.
- **Reasoning from the documents.** Calculations, comparisons, "what if" questions,
  arguments for and against, and ideas, each built on cited facts. Arithmetic is
  computed by the backend, and every number in an answer must come from the documents,
  the question or a shown calculation.
- **Questions of different kinds.** Each question is routed (lookup, judgement,
  brainstorm, compare, broad) and gets the retrieval and instruction it needs: "who was
  the fastest?", "suggest ways to…", "what do these documents say about…", "list every…".
- **Several documents at once.** Questions about a set of documents get passages from
  each one and an answer document by document.
- **Follow-up questions and saved conversations**, and per-document summaries.
- **Optional "Beyond your documents".** Off by default. When turned on, a separate,
  clearly labelled section adds the model's general knowledge, marked as unchecked and
  possibly out of date. It is never mixed into the cited answer and never used as a
  source later in the conversation.

## How it works

```
PDF ─▶ page text (pypdfium2) ─▶ chunks (≈350 tokens, bge tokenizer) ─▶ embeddings (bge-small)
                                                                        │
                                                Postgres + pgvector + full-text index
                                                                        │
question ─▶ route ─▶ hybrid search (vector + keyword, RRF) ─▶ passages ─▶ qwen3.5:9b (Ollama)
                                                                        │
            answer ◀─ checks: citations, numbers, arithmetic, refusals ◀┘
```

## Evaluation

Measured, not assumed: a benchmark of 103 questions over five documents, two real
public papers (the NIST AI Risk Management Framework 1.0 and the Ragas paper) and three
synthetic documents with known answers. Final Milestone 8 run on qwen3.5:9b:

| | Result |
|---|---|
| Correct outcome (answer / partial answer / refusal) | 102 / 103 |
| Questions from Milestones 1–7 | 66 / 67 |
| Reasoning questions (calculations, hypotheticals, arguments) | 12 / 12 |
| Judgement questions, correct verdict | 8 / 10 |
| Trap questions refused (nothing in the documents to judge by) | 4 / 4 |
| Answers using a fact deliberately absent from the documents | 0 % |
| Correct passage among the 5 given to the model (lookups) | 98–100 % |
| Median answer time on an M1 Pro (lookups / other questions) | ~11–16 s / ~15–18 s |

Known limits (documented, with the benchmark items that show them): the model can
misread placings in ranked results ("1. X; 2. Y"); "for each X" questions whose details
sit in separate sections need one search per item, which is not done to keep answers
fast; and the general-knowledge section can be confidently wrong, which is why it is
labelled. Details, method and every intermediate result: [docs/evaluation.md](docs/evaluation.md).

## Stack

| Layer | Technology |
|---|---|
| Frontend | React 19, TypeScript, Vite, Tailwind CSS 4, TanStack Query |
| Backend | Python 3.14, FastAPI, psycopg 3 |
| Database | Supabase Postgres with pgvector (HNSW) and full-text search |
| PDF parsing | pypdfium2 |
| Embeddings | `BAAI/bge-small-en-v1.5` (Sentence Transformers, local) |
| Language model | `qwen3.5:9b` via Ollama, local, thinking turned off |
| Tests and CI | pytest, Vitest, Ruff, oxlint, Prettier, GitHub Actions |

Everything runs on the laptop except the database (a free Supabase project). Cost: $0.

## Local setup (macOS, Apple Silicon)

Prerequisites: Python 3.14 (Homebrew), Node.js, Ollama, Docker (for tests and the
benchmark), the Supabase CLI and access to a Supabase project. The model needs about
6.6 GB of memory; it was developed on a 16 GB M1 Pro.

```bash
make setup                                   # backend venv + all dependencies
cp backend/.env.example backend/.env         # then fill in DATABASE_URL
cp frontend/.env.example frontend/.env
ollama pull qwen3.5:9b
supabase link --project-ref <project-ref>    # once
make db-push                                 # apply migrations
make dev                                     # API on :8000 and web app on :5173
```

Open http://127.0.0.1:5173.

| Command | What it does |
|---|---|
| `make dev` | API and web app together (or `make dev-backend` / `make dev-frontend`) |
| `make test` | Backend and frontend tests |
| `make test-integration` | All backend tests against a throwaway local Postgres |
| `make lint` / `make format` | Lint and type-check / auto-format both apps |
| `make eval` | The benchmark (Docker + Ollama); e.g. `make eval EVAL_ARGS="--only jd-"` |

Limits (in `backend/.env`): 50 MB per PDF, 300 pages, 50 MB per library; 20 model calls
per minute and 30 uploads per hour per user.

## Security and privacy

- `backend/.env` holds the database password and is never committed.
- Both dev servers and every Docker service listen on `127.0.0.1` only; the laptop,
  Ollama and the database are never exposed.
- Every query is filtered by owner; uploaded text is treated as untrusted data, not
  instructions.
- `APP_ENV=production` refuses unsafe settings at startup.

Threats and protections: [docs/security.md](docs/security.md).

## Roadmap

- **Version 1** (now): local; Milestone 9 adds slides (`.pptx` text first, then tables
  and images); Milestone 10 is the delivery (documentation, demo video).
- **Version 1.5:** public demo without registration (hosted model, anonymous sessions,
  retention and rate limits), images inside PDFs.
- **Version 2:** research assistant (research across documents, notes, comparing
  documents, exporting notes).
- **Version 2.5:** flashcards and quizzes.
- **Version 3:** accounts for any user.

## Licences

Enoch's own licence is still to be decided. Models: qwen3.5 (Apache 2.0) and
bge-small-en-v1.5 (MIT). Benchmark documents: the NIST AI RMF 1.0 (a U.S. government
publication) and the Ragas paper (CC BY 4.0) are downloaded by `scripts/fetch_eval_docs.sh`,
not stored in the repository; the other three are generated by the code.
