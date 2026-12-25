# Enoch

**A local research assistant that answers only from your documents — and shows its work.**

Upload PDFs and PowerPoint decks, ask questions, and get answers built only from them,
with a page or slide citation on every claim. Ask for ideas and you get cards that keep
what the documents say apart from what Enoch infers. When the documents don't say, Enoch
says *"I couldn't find this in the selected documents."* Everything, including the
language model, runs on your own machine.

> **Version 1, December 2026.** 126 of 129 benchmark questions answered with the right
> outcome · 0% answers using a fact the documents don't contain · runs offline on a
> 16 GB laptop · $0.

<!-- screenshot or GIF: answer with citations, idea cards, and the trace panel -->

## What it does

- **Grounded answers with citations.** Every claim cites a passage, and every citation
  points to a real page or slide. One click on a source opens the original PDF at that
  page (decks download). Answers that cite nothing, or cite a passage that was not
  retrieved, are withheld.
- **Brainstorm with your documents.** "Suggest ways…" and "arguments for and against…"
  come back as **idea cards**: *From the documents* (cited facts), then Enoch's own *Why*,
  *Assumes* and *To check*, visibly set apart as reasoning the documents don't state.
- **Checked reasoning.** Calculations are computed by the backend, not the model; every
  number in an answer must come from the documents, the question or a shown calculation;
  and a verdict such as "the most" or "the fastest" is compared with every value in its
  cited passage, and corrected once if the model picked the wrong one.
- **Honest refusals and partial answers.** If the documents don't cover a question, Enoch
  says so; if they cover part of it, it answers that part, names what is missing and
  searches once more for it.
- **Questions of different kinds.** Each question is routed (lookup, judgement,
  brainstorm, compare, broad) and gets the retrieval and instructions it needs.
- **Several documents at once**, answered document by document.
- **Slides as well as PDFs.** `.pptx` decks are read slide by slide: text, speaker notes,
  tables, chart data and SmartArt; hidden slides are skipped; pictures are described by
  the local model at upload, and an answer resting on such a description is flagged.
- **"How Enoch found this answer".** Under every answer, the real steps: how the
  question was routed, both searches and their rankings, the passages chosen and why,
  every check and retry, and how well each cited sentence matches its passage.
- **Follow-up questions, saved conversations and per-document summaries.**

## How it works

```
PDF  ─▶ page text (pypdfium2) ───────────┐
PPTX ─▶ slides: text, notes, tables,     ├─▶ chunks (≈350 tokens; one per slide) ─▶ embeddings (bge-small, local)
        charts, SmartArt + picture       │                                              │
        descriptions (qwen3.5:9b) ───────┘                     Postgres + pgvector + full-text index
                                                                                        │
question ─▶ route ─▶ hybrid search (vector + keyword, rank fusion) ─▶ passages ─▶ qwen3.5:9b (Ollama)
                                                                                        │
answer ◀─ checks: citations · grounded numbers · backend arithmetic · verdicts · refusals · support
   │
   ├─ wrong arithmetic or verdict, or a refused brainstorm ─▶ one targeted retry
   └─ partial answer ─▶ search again for the missing part ─▶ kept only if it covers more
```

## Advanced RAG, measured

Each technique was built, measured on the benchmark and kept only if it helped (taxonomy:
Gao et al., *Retrieval-Augmented Generation for Large Language Models: A Survey*,
arXiv 2312.10997).

| Technique | Status | What the benchmark showed |
|---|---|---|
| Hybrid search (vector + keyword, reciprocal rank fusion) | **On** | Strict recall@5 86% → 99% on single documents |
| Question routing (5 modes, own retrieval and instructions) | **On** | All labelled questions routed correctly |
| Verification: citations, grounded numbers, backend arithmetic, one targeted retry | **On** | 0% answers using a fact absent from the documents |
| Verdict check (superlatives compared with the cited passage) | **On** | Flagged 5 of 341 recorded answers, all real errors, no false alarms; fixed the live error it was built for |
| Idea cards for brainstorming | **On** | 5/5 brainstorm answers as cards, at the same writing time as plain answers |
| Sentence support check (word overlap, shown in the trace) | **On** | 1 false flag in 149 real sentences; NLI models measured and not used (~1 GB more memory) |
| Corrective search after a partial answer | **On** | Hard retrieval items 3/6 → 4/6; refusal and partial items unchanged |
| Follow-ups: previous question added to the search | **On** | 8/8 follow-ups, against 4/8 when the model rewrites the question |
| Cross-encoder reranker (MiniLM-L6, bge-reranker-base) | Off | Better order but fewer answer passages reached the model; +0.8 s, ~1.1 GB |
| Small-to-big context (neighbouring chunks) | Off | No gain on 97 items; +2 s mean |
| Two-step judgement (list facts, then judge) | Off | A usable fact table for 4 of 10 judgement questions; +8–19 s |

Results are reproducible: dependencies are pinned (`backend/constraints.txt`) and search
is deterministic (exact tie-breaks), so two runs on the same documents return the same
passages in the same order.

## Evaluation

129 questions over seven documents: two real public papers (the NIST AI Risk Management
Framework 1.0 and the Ragas paper) and five synthetic documents with known answers (three
PDFs, two PowerPoint decks). Final run: qwen3.5:9b, 24–25 December 2026, default settings.

| | Result |
|---|---|
| Correct outcome (answer / partial answer / refusal) | **126 / 129** |
| Lookups, lists, definitions, follow-ups, partial and absent answers | 67 / 67 |
| Reasoning questions (calculations, hypotheticals, arguments) | 12 / 12 |
| Brainstorm questions answered as idea cards | 5 / 5 |
| Judgement questions ("who was the fastest?"), correct verdict | 8 / 9 |
| Wrong maxima caught and corrected by the verdict check | 2 / 2 |
| Trap questions refused (nothing in the documents to judge by) | 4 / 4 |
| Questions over several documents, or about every item | 7 / 7 outcomes |
| Slide questions (text, notes, tables, charts, SmartArt, pictures) | 17 / 17 outcomes |
| Hard retrieval questions (answer outside the first five passages) | 3 / 6 |
| Answer passage among the passages given to the model | 96 % |
| Answers using a fact deliberately absent from the documents | 0 % |
| Median / slow (p90) answer time on an M1 Pro (16 GB) | 14.9 s / 30.1 s |

Method, every experiment and every intermediate result: [docs/evaluation.md](docs/evaluation.md).

## Quick start (Docker)

You need [Docker Desktop](https://www.docker.com/products/docker-desktop/),
[Ollama](https://ollama.com) and about 10 GB of free disk; 16 GB of RAM is recommended.
The database, API and web app run in containers; the language model runs in Ollama on
your machine (on a Mac, containers cannot use the GPU).

1. **Get the model** (once, about 6.6 GB):
   ```bash
   ollama pull qwen3.5:9b
   ```
2. **Get the code and start Enoch:**
   ```bash
   git clone https://github.com/dnlmor/enoch.git
   cd enoch
   docker compose up --build
   ```
   The first build downloads the Python and Node images and the embedding model, so it
   takes several minutes; later starts take seconds.
3. **Open http://127.0.0.1:8080**, upload a PDF or `.pptx`, select it and ask a question.
   The first answer is slower while Ollama loads the model into memory.
4. **Stop** with `Ctrl+C`. Your documents stay in Docker volumes: `docker compose down`
   keeps them, `docker compose down -v` deletes them.

**No documents at hand?** Generate the five fictional test documents and upload them:
```bash
docker compose exec backend python -m app.evaluation.synthetic /tmp/samples
docker compose cp backend:/tmp/samples ./samples
```
Then try, with the matching document selected:
- *"Which month had the most swims?"* (results review deck)
- *"Suggest ways Northwind could use its Bean Club loyalty programme to support its 2026
  expansion."* (Northwind report: idea cards)
- *"Who is the CEO of Northwind's main competitor?"* (it should say it couldn't find this)

On Linux, Ollama can run in a container too:
`OLLAMA_BASE_URL=http://ollama:11434 docker compose --profile ollama up --build`, then
`docker compose exec ollama ollama pull qwen3.5:9b`.

## Development setup (macOS, Apple Silicon)

For working on the code: embeddings run on the GPU and the backend reloads on change.
Prerequisites: Python 3.14 (Homebrew), Node.js, Ollama, Docker (for tests and the
benchmark), the Supabase CLI and a Supabase project.

```bash
make setup                                   # backend venv (pinned versions) + frontend packages
cp backend/.env.example backend/.env         # then fill in DATABASE_URL
cp frontend/.env.example frontend/.env
ollama pull qwen3.5:9b
supabase link --project-ref <project-ref>    # once
make db-push                                 # apply the migrations
make dev                                     # API on :8000, web app on http://127.0.0.1:5173
```

| Command | What it does |
|---|---|
| `make dev` | API and web app together (or `make dev-backend` / `make dev-frontend`) |
| `make test` | Backend and frontend tests |
| `make test-integration` | All backend tests against a throwaway local Postgres |
| `make lint` / `make format` | Lint and type-check / auto-format both apps |
| `make eval` | The benchmark (Docker + Ollama), e.g. `make eval EVAL_ARGS="--only jd-"` |

Settings live in `backend/.env.example`: limits (50 MB per file, 300 pages or slides, 50 MB
per library, 20 model calls per minute per user) and each technique
(`VERDICT_CHECK`, `IDEA_CARDS`, `CORRECTIVE_SEARCH`, `RERANKER_MODEL`,
`CONTEXT_NEIGHBOURS`, `RETRIEVAL_HYBRID`).

## Troubleshooting

| Symptom | Fix |
|---|---|
| "The language model is not reachable" | Start Ollama (`ollama serve`, or open the app) and check `ollama list` shows `qwen3.5:9b`. With Docker, Ollama must listen on the host: the containers reach it at `host.docker.internal:11434`. |
| Answers take a minute or time out | Close memory-heavy apps: the 9B model needs about 7 GB of free RAM. The first answer after a start is always slower. |
| `docker compose up` fails on a port | Something else uses 8000 or 8080; stop it, or change the left-hand port in `docker-compose.yml`. |
| `make dev`: `.venv/bin/uvicorn: … No such file or directory` | The repository folder was moved; a venv can't be moved. Run `rm -rf backend/.venv && make setup`. |
| "Open page N" opens page 1 | Your browser's PDF viewer ignores `#page=`; Chrome and Firefox honour it. |
| A picture-based answer looks wrong | Answers resting on a slide picture are flagged: check the slide itself; the description was written by the model. |

## Stack

| Layer | Technology |
|---|---|
| Frontend | React 19, TypeScript, Vite, Tailwind CSS 4, TanStack Query |
| Backend | Python 3.14, FastAPI, psycopg 3 |
| Database | Postgres with pgvector (HNSW) and full-text search (Supabase in development, a container with Docker) |
| Documents | pypdfium2 (PDF), python-pptx and Pillow (slides) |
| Embeddings | `BAAI/bge-small-en-v1.5` (Sentence Transformers, local) |
| Language model | `qwen3.5:9b` via Ollama, local, thinking off |
| Tests and CI | pytest, Vitest, Ruff, oxlint, Prettier, GitHub Actions |
| Packaging | Docker Compose (Postgres + pgvector, FastAPI, nginx) |

## Security and privacy

- Every server listens on `127.0.0.1` only; with Docker the database is not published at
  all, and documents and questions never leave your machine (the development setup
  stores them in your own Supabase project).
- Every query is filtered by owner, original files are served only to their owner, and
  uploaded text is treated as untrusted data, never as instructions.
- `backend/.env` holds the database password; it is never committed or copied into an
  image. `APP_ENV=production` refuses unsafe settings at startup.

Threats and protections: [docs/security.md](docs/security.md).

## Limits and next steps

- **Hard retrieval.** When the answer sits outside the first five passages, or the
  question uses other words than the document ("retire" for "decommission"), Enoch more
  often says what it found and what is missing than finds the passage (3 of 6 such items
  answered).
- **"For each…" questions** whose details sit in separate sections get the first few items
  right but not all of them; this needs one search per item.
- **Checks read digits, not words.** "Five events" is not counted against the document,
  and the optional "Beyond your documents" section is the model's unchecked memory, which
  is why it is labelled and kept apart.
- **Next:** question decomposition for "for each" questions, a passage highlight inside
  the PDF viewer, then a research workspace across documents (notes, comparisons,
  export). A public demo waits for a free hosted model that passes the same benchmark.

## Licences

Enoch's own code: [MIT](LICENSE). Models: qwen3.5 (Apache 2.0) and bge-small-en-v1.5
(MIT); the optional rerankers: ms-marco-MiniLM-L6-v2 (Apache 2.0) and bge-reranker-base
(MIT). Document libraries: pypdfium2 (Apache 2.0 or BSD-3-Clause), python-pptx (MIT),
Pillow (MIT-CMU). Benchmark documents: the NIST AI RMF 1.0 (a U.S. government
publication) and the Ragas paper (CC BY 4.0) are downloaded by
`scripts/fetch_eval_docs.sh`, not stored in the repository; the other five are generated
by the code.
