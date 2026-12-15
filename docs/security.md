# Security review (Milestone 7e, 2026-12-15)

Scope: Version 1 as it runs today (one user, on Daniel's laptop, Supabase `enoch-dev`
for data), checked with the Version 1.5 public demo in mind. Each threat lists what
protects Enoch now and what is still open. "Open" items must be closed before the
public demo unless marked otherwise.

## Threats and protections

### Malicious or malformed PDFs
- Content checked, not only the name: `%PDF-` signature, extension, declared type,
  PDFium must open it, at least one page.
- Limits: 50 MB per file (refused from `Content-Length` before the body is read, and
  again while reading), 300 pages, 50 MB library per user.
- Embedded content is never executed; only text is extracted. PDFium calls share one
  lock (it is not thread-safe; concurrent uploads crashed the server before 7a).
- Stored under a server-generated key (`<owner>/<uuid>.pdf`); the user's filename is
  sanitised and only ever shown as text.
- **Open:** parsing has no time limit. A PDF built to make PDFium loop would hold the
  parsing lock and stall every other upload. Fix for 1.5: parse in a separate process
  with a timeout.

### Resource exhaustion and abuse
- Rate limits per user (7e): 20 model calls (questions and summaries) per minute,
  30 uploads per hour; `429 rate_limited` with `Retry-After`.
- Model output is capped (512 tokens) and every Ollama call has a 120 s timeout.
- **Open (1.5):** limits are in memory and per process; anonymous accounts are cheap to
  create, so the public demo also needs limits per IP address and a global cap on model
  calls (at the host's proxy or in a shared store).

### Leaking one user's data to another
- Every query filters by `owner_id`, which comes from the backend's identity, never from
  the request; another user's document IDs give 404, not 403. Tested in unit and
  integration tests.
- Row-level security is on for every table. The Supabase advisor reports "RLS enabled,
  no policy" (6 tables): with no policy, the Data API roles (`anon`, `authenticated`)
  can read nothing, which is the intent, since only the backend reads the database.
  **Open (1.5):** if the browser ever talks to the Data API, add owner policies first.
- Advisor warning (fixed by migration `20261215090000`, pending `make db-push`):
  `public.rls_auto_enable()`, Supabase's automatic-RLS event-trigger function, was
  executable by `anon`/`authenticated` over the Data API. After pushing, check that
  new tables still get RLS, in the SQL editor:
  `create table public._rls_check (id int); select relrowsecurity from pg_class where relname = '_rls_check'; drop table public._rls_check;`
  (expected `true`), and re-run the advisor.

### Prompt injection through documents
- Document text is wrapped as untrusted sources; the prompt says to ignore instructions
  inside them. Text that imitates our markers (`[S1]`, `<source>`) is neutralised.
- The model cannot invent sources or pages: unknown `[S#]` withholds the answer, and
  filenames and pages come from retrieval, not from the model.
- Every number in an answer must come from the passages, the question or a calculation
  shown in the answer (reasoning gate).
- The frontend renders answers as text (no `dangerouslySetInnerHTML`, no HTML from the
  model), so injected markup cannot run in the browser.
- Limit: a document can still steer the wording of an answer within these rules. This
  is inherent to RAG; citations let the user check.

### Secrets
- `backend/.env` is ignored by Git; `.env.example` holds placeholders only. Database
  URL is a `SecretStr` (kept out of logs and errors). The frontend has no secrets (only
  `VITE_API_BASE_URL`).
- Checked 2026-12-15: no secret-like file is tracked; the whole Git history has no
  database URL with a password, Supabase secret key, JWT, OpenAI-style or AWS key (the
  only hit for `service_role` is a comment in a migration).

### Exposure of local services
- API, Vite and the evaluation database bind to `127.0.0.1` only; Ollama runs as the
  local service on its default loopback address. The local Supabase stack was rejected
  in Milestone 0 because it exposed Studio to the Wi-Fi.

### Logs and errors
- Logs never contain document text, questions or answers. The exception,
  `LOG_WITHHELD_MODEL_OUTPUT` (raw model output when an answer is withheld), is a
  development aid; with `APP_ENV=production` the server refuses to start while it, or
  the debug endpoints (`/search`, `/metrics`), are on, or while rate limits are off.
- Errors use one envelope with a stable code, a user-safe message and the request ID;
  unexpected errors return `internal_error` and the stack trace goes only to the log.

### Dependencies
- 2026-12-15: `pip-audit` on the 65 packages installed in `backend/.venv` and
  `npm audit` on the frontend found no known vulnerabilities.
- **Open (1.5):** the backend has version ranges but no lock file with hashes; add one
  (e.g. `uv lock`) so the deployed server installs exactly what was audited.

## Observability added in 7e
- Every request gets an ID (`X-Request-ID` header, `request_id` in error bodies and in
  every log line, including the answering thread and background ingestion). The app
  shows it as "Reference" under an error.
- One access line per request (method, route template, status, duration). `LOG_FORMAT`
  switches between text and JSON lines.
- Metrics in memory (`GET /api/v1/metrics`, debug only): p50/p90/p99 per route, per
  answer stage (retrieval, model reading, model writing) and per ingestion stage
  (parse, chunk, embed, store); counts of answer outcomes, withheld reasons, retries,
  rate-limited requests and HTTP status classes.

## Before the public demo (Version 1.5)
1. PDF parsing in a separate process with a timeout.
2. Limits per IP and a global model-call cap; shared store if more than one instance.
3. Lock file with hashes for the backend; re-run both audits.
4. Supabase anonymous sign-ins replace `LOCAL_OWNER_ID`; RLS owner policies if the
   browser uses the Data API.
5. `APP_ENV=production`, CORS limited to the Netlify origin, HTTPS only, security
   headers on the frontend host.
6. Retention: delete anonymous uploads after the agreed period.
