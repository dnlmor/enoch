# Enoch

A local, document-grounded assistant for English PDFs and PowerPoint decks. Upload your
documents, ask questions, and get answers built only from them, with page and slide
citations, and an honest "I couldn't find this in the selected documents" when they
don't say. Everything, including the language model, runs on your own machine.

> **Status:** Version 1 complete (December 2026). Enoch runs locally; there is no public
> deployment, because free hosted models were too limited for it (see the roadmap).

## What it does

- **Grounded answers with citations.** Every claim cites a passage; citations point to
  real pages and slides. Answers that cite nothing, or cite something that was not
  retrieved, are withheld.
- **Honest refusals and partial answers.** If the documents don't cover a question,
  Enoch says so; if they cover only part of it, it answers that part, names what is
  missing, and searches once more for it.
- **Reasoning from the documents.** Calculations, comparisons, "what if" questions,
  arguments for and against, and ideas, each built on cited facts. Arithmetic is
  computed by the backend, and every number in an answer must come from the documents,
  the question or a shown calculation.
- **Questions of different kinds.** Each question is routed (lookup, judgement,
  brainstorm, compare, broad) and gets the retrieval and instruction it needs: "who was
  the fastest?", "suggest ways to…", "what do these documents say about…", "list every…".
- **Several documents at once.** Questions about a set of documents get passages from
  each one and an answer document by document.
- **Slides as well as PDFs.** `.pptx` decks are read slide by slide and cited by slide
  number: text boxes, speaker notes, tables, the data behind charts and SmartArt text.
  Hidden slides are skipped. Pictures on slides are described by the local model at
  upload; an answer that relies on such a description is flagged.
- **"How Enoch found this answer".** Under every answer, the real steps: how the question
  was read, both searches and their rankings, which passages were chosen and why, what
  the model was given and cited, every check, and how many of each sentence's words its
  cited passages contain.
- **Follow-up questions, saved conversations and per-document summaries.**
- **Optional "Beyond your documents".** Off by default: a separate, labelled section with
  the model's general knowledge, marked as unchecked, never mixed into the cited answer.

## How it works

```
PDF  ─▶ page text (pypdfium2) ──────────────┐
PPTX ─▶ slide text, tables, chart data,     ├─▶ chunks (≈350 tokens; one per slide) ─▶ embeddings (bge-small)
        SmartArt (python-pptx) + picture    │
        descriptions (qwen3.5:9b) ──────────┘
                                                                        │
                                                Postgres + pgvector + full-text index
                                                                        │
question ─▶ route ─▶ hybrid search (vector + keyword, RRF) ─▶ passages ─▶ qwen3.5:9b (Ollama)
                                                                        │
     answer ◀─ checks: citations, numbers, arithmetic, refusals, sentence support ◀┘
        │
        └─ partial? ─▶ search again for what is missing ─▶ answer once more (kept if it covers more)
```

## Advanced RAG, measured

Each technique was built, measured on the benchmark, and kept only if it helped
(taxonomy: Gao et al., *Retrieval-Augmented Generation for Large Language Models: A
Survey*, arXiv 2312.10997).

| Technique | Status | What the benchmark showed |
|---|---|---|
| Hybrid search (vector + keyword, reciprocal rank fusion) | **On** | Strict recall@5 86% → 99% on single documents |
| Question routing (5 modes, own retrieval and instructions) | **On** | 107/107 labelled questions routed correctly |
| Verification: citations, grounded numbers, backend arithmetic, one targeted retry | **On** | 0% answers using a fact absent from the documents |
| Sentence support check (word overlap, shown in the trace) | **On** | 1 false flag in 149 real sentences; NLI models measured and not used (~1 GB more memory, missed the real error class) |
| Corrective search after a partial answer | **On** | New hard items 3/6 → 4/6; all 23 refusal and partial items unchanged. Retrying refusals too: no gain, +8.8 s, off |
| Follow-ups: previous question added to the search | **On** | 8/8 follow-ups, against 4/8 for rewriting the question with the model |
| Cross-encoder reranker (MiniLM-L6, bge-reranker-base) | Off | Better order (strict MRR +4) but fewer answer passages reached the model; +0.8 s, ~1.1 GB |
| Small-to-big context (neighbouring chunks) | Off | No gain on 97 items; +2 s mean, +4 s at p90 |
| Two-step judgement (list facts, then judge) | Off | A usable fact table for 4 of 10 judgement questions; +8–19 s |

## Evaluation

A benchmark of 126 questions over seven documents: two real public papers (the NIST AI
Risk Management Framework 1.0 and the Ragas paper) and five synthetic documents with
known answers (three PDFs and two PowerPoint decks). Final run on qwen3.5:9b,
22 December 2026, default settings:

| | Result |
|---|---|
| Correct outcome (answer / partial answer / refusal) | 125 / 126 |
| Lookups, lists, definitions, follow-ups, partial and absent answers | 67 / 67 |
| Reasoning questions (calculations, hypotheticals, arguments), result in the first sentence | 12 / 12 |
| Judgement questions ("who was the fastest?"), correct verdict | 8 / 9 |
| Trap questions refused (nothing in the documents to judge by) | 4 / 4 |
| Questions over several documents, or about every item | 7 / 7 outcomes |
| Slide questions (text, notes, tables, charts, SmartArt, pictures) | 17 / 17 outcomes |
| Hard retrieval questions (answer outside the first five passages) | 5 / 6 |
| Answers using a fact deliberately absent from the documents | 0 % |
| Answer passage among the passages given to the model | 96 % |
| Median / slow (p90) answer time on an M1 Pro (16 GB) | 14.5 s / 35 s |

Known limits, each shown by benchmark items: the model can pick the wrong verdict or
maximum from figures it cites correctly (a 35% exam "counts the most" over a 40% project;
May instead of June as the busiest month), which no check catches yet; "for each X"
questions whose details sit in separate sections would need one search per item; a
question worded differently from the document ("retire" for "decommission") can miss its
passage when the first answer is a refusal; and the general-knowledge section can be
confidently wrong (it claimed the 50 m freestyle is not an Olympic event), which is why it
is labelled. Method and every intermediate result:
[docs/evaluation.md](docs/evaluation.md).

## Run it with Docker

The database, API and web app run in containers; the language model runs in
[Ollama](https://ollama.com) on your machine (on a Mac, containers cannot use the GPU).

```bash
ollama pull qwen3.5:9b          # once, about 6.6 GB; 16 GB of RAM recommended
docker compose up --build       # then open http://127.0.0.1:8080
```

Data stays in Docker volumes (`docker compose down` keeps it, `down -v` deletes it).
Embeddings run on the CPU inside Docker, so uploads are slower than in the setup below,
and on a 16 GB Mac Docker's own memory can slow the model down. On Linux, run Ollama in
a container too: `OLLAMA_BASE_URL=http://ollama:11434 docker compose --profile ollama up --build`,
then `docker compose exec ollama ollama pull qwen3.5:9b`.

## Development setup (macOS, Apple Silicon)

Prerequisites: Python 3.14 (Homebrew), Node.js, Ollama, Docker (for tests and the
benchmark), the Supabase CLI and access to a Supabase project.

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

Settings are in `backend/.env.example`: limits (50 MB per file, 300 pages or slides,
50 MB per library, 20 described pictures per deck, 20 model calls per minute and 30
uploads per hour per user) and the techniques above (`CORRECTIVE_SEARCH`,
`RERANKER_MODEL`, `CONTEXT_NEIGHBOURS`, `RETRIEVAL_HYBRID`).

## Stack

| Layer | Technology |
|---|---|
| Frontend | React 19, TypeScript, Vite, Tailwind CSS 4, TanStack Query |
| Backend | Python 3.14, FastAPI, psycopg 3 |
| Database | Postgres with pgvector (HNSW) and full-text search (Supabase in development, a container with Docker) |
| PDF parsing | pypdfium2 |
| Slides | python-pptx; Pillow for slide pictures |
| Embeddings | `BAAI/bge-small-en-v1.5` (Sentence Transformers, local) |
| Language model | `qwen3.5:9b` via Ollama, local, thinking turned off |
| Tests and CI | pytest, Vitest, Ruff, oxlint, Prettier, GitHub Actions |
| Packaging | Docker Compose (Postgres + pgvector, FastAPI, nginx) |

Cost: $0.

## Security and privacy

- `backend/.env` holds the database password; it is never committed and never copied
  into a Docker image.
- Every server listens on `127.0.0.1` only; with Docker the database is not published at
  all. The laptop, Ollama and the database are never exposed.
- Every query is filtered by owner; uploaded text is treated as untrusted data, not
  instructions.
- `APP_ENV=production` refuses unsafe settings at startup.

Threats and protections: [docs/security.md](docs/security.md).

## Roadmap

- **Version 1** (done): local, PDFs and slides, the measured techniques above.
- **Next:** grounded "idea cards" for brainstorming (evidence, inference, hypothesis,
  what's missing), question decomposition for "for each" questions, context compression,
  and a HyDE experiment, each measured the same way.
- **Later:** a research assistant across documents (notes, comparisons, export), then
  flashcards and quizzes. A public demo waits for a free hosted model that passes the
  same benchmark.

## Licences

Enoch's own code: [MIT](LICENSE). Models: qwen3.5 (Apache 2.0) and bge-small-en-v1.5
(MIT); the optional rerankers: ms-marco-MiniLM-L6-v2 (Apache 2.0) and bge-reranker-base
(MIT). Libraries for documents: pypdfium2 (Apache 2.0 or BSD-3-Clause), python-pptx
(MIT), Pillow (MIT-CMU). Benchmark documents: the NIST AI RMF 1.0 (a U.S. government
publication) and the Ragas paper (CC BY 4.0) are downloaded by `scripts/fetch_eval_docs.sh`,
not stored in the repository; the other five are generated by the code.
