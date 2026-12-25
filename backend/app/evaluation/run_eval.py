"""Runs the benchmark against Enoch's real pipeline and writes a report.

    cd backend
    EVAL_DATABASE_URL=postgresql://postgres:postgres@127.0.0.1:55432/postgres \\
        python -m app.evaluation.run_eval --label baseline [--retrieval-only]

What it does
  1. (with --init-db) applies the migrations to the evaluation database;
  2. deletes earlier benchmark documents of the evaluation owner and ingests the
     benchmark PDFs again with the current chunking settings;
  3. for every item: retrieves the top 10 passages (retrieval metrics), then asks
     the full question through answer_question() (answer metrics), unless
     --retrieval-only is given;
  4. writes results/<timestamp>-<label>.json (every detail) and .md (summary).

The evaluation owner is a fixed UUID used only here, so benchmark documents never
mix with the user's own library. Ollama must be running for full runs.
"""

import argparse
import json
import logging
import time
from collections import defaultdict
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
from pydantic import SecretStr

from app.core.config import BACKEND_DIR, Settings
from app.db.documents import PostgresDocumentRepository
from app.db.pool import create_pool
from app.evaluation.dataset import Benchmark, Item, load_benchmark
from app.evaluation.memory import memory_snapshot
from app.evaluation.metrics import (
    Passage,
    anchor_evidence,
    citation_precision,
    evidence_recall,
    fact_recall,
    forbidden_hits,
    mean,
    percentile,
    reciprocal_rank,
)
from app.generation.followup import context_search_query
from app.generation.ideas import parse_idea_cards
from app.generation.llm_client import OllamaClient
from app.generation.pictures import PictureDescriber
from app.generation.prompts import REASONING_HEADING
from app.ingestion.embedder import SentenceTransformerEmbedder
from app.ingestion.pictures import PICTURE_LABEL
from app.ingestion.validation import validate_upload
from app.retrieval.reranker import CrossEncoderReranker, Reranker
from app.retrieval.retriever import retrieve
from app.services.chat_service import answer_question, retrieval_plan
from app.services.ingestion_service import PictureSettings, process_document
from app.storage.base import new_storage_key

logger = logging.getLogger("enoch.eval")

EVAL_OWNER_ID = UUID("00000000-0000-4000-8000-0000000e7a1e")
REPO_DIR = BACKEND_DIR.parent
DEFAULT_BENCHMARK = REPO_DIR / "data" / "evaluation" / "benchmark.json"
DEFAULT_DOCUMENTS = REPO_DIR / "data" / "evaluation" / "documents"
DEFAULT_RESULTS = REPO_DIR / "data" / "evaluation" / "results"
MIGRATIONS = REPO_DIR / "supabase" / "migrations"
RETRIEVAL_DEPTH = 10
EVAL_SEED = 42


class MemoryStorage:
    """Benchmark PDFs only need to live for the duration of the run."""

    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}

    def save(self, key: str, data: bytes) -> None:
        self.files[key] = data

    def read(self, key: str) -> bytes:
        return self.files[key]

    def delete(self, key: str) -> None:
        self.files.pop(key, None)

    def exists(self, key: str) -> bool:
        return key in self.files


@dataclass
class ItemResult:
    id: str
    type: str
    expect: str
    status: str
    question: str
    accepted: list[str] = field(default_factory=list)  # outcomes that count as correct
    retrieved: list[dict[str, Any]] = field(default_factory=list)
    recall_at_5: float | None = None
    recall_at_10: float | None = None
    mrr: float | None = None
    strict_recall_at_5: float | None = None
    strict_recall_at_10: float | None = None
    strict_mrr: float | None = None
    strict_recall_curve: list[float] = field(default_factory=list)  # recall@1..10
    # Strict recall of exactly the passages the model receives (top_k, after every
    # retrieval rule, e.g. named-document inclusion).
    prompt_recall: float | None = None
    outcome: str | None = None
    abstention_reason: str | None = None
    answer: str | None = None
    not_covered: str | None = None
    standalone_question: str | None = None
    cited: list[dict[str, Any]] = field(default_factory=list)
    fact_recall: float | None = None
    citation_precision: float | None = None
    citation_evidence_recall: float | None = None
    forbidden_found: list[str] = field(default_factory=list)
    timings_ms: dict[str, float] = field(default_factory=dict)
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    error: str | None = None
    repaired: bool = False  # the model got a second try (failed check or self-correction)
    self_corrected: bool = False  # the first answer corrected itself partway through
    abstention_detail: str | None = None  # what failed a check, e.g. which number
    dropped_sentences: int = 0  # removed for unsupported numbers or wrong arithmetic
    mode: str | None = None  # how the router classified the question
    truncated: bool = False  # the answer stopped at the token limit
    general_knowledge: bool = False  # the "Beyond your documents" section was asked for
    beyond_documents: str | None = None
    beyond_markers_removed: int = 0
    judgement_facts: int | None = None  # checked facts given to the judge (two steps)
    judgement_facts_dropped: int = 0
    judgement_table: str | None = None
    expected_mode: str | None = None
    # A cited passage holds a model-written picture description (the answer is flagged).
    from_picture: bool = False
    # Retrieval-only timings (the top-10 search for the recall metrics), every run.
    search_ms: float | None = None
    rerank_ms: float | None = None
    rerank_truncated: int = 0  # reranked passages cut at the cross-encoder's length limit
    # The passages in the prompt, as the model saw them: id ("S1"...), document, pages,
    # text. Used to score claim-level support offline (Milestone 10, step 2).
    sources: list[dict[str, Any]] = field(default_factory=list)
    # Cited sentences checked by word overlap, and those below the threshold (step 2).
    claims_checked: int = 0
    low_support: list[str] = field(default_factory=list)
    # Small-to-big (step 3): neighbouring passages added, and strict recall of everything
    # in the prompt (retrieved passages and their neighbours).
    neighbours_added: int = 0
    context_recall: float | None = None
    no_direct_answer: bool = False  # nothing before "Reasoning:" (recorded, not withheld)
    corrective: str | None = None  # a second search ran: after a "refusal" or "partial"
    corrective_kept: bool = False  # its answer replaced the first
    verdict_retried: bool = False  # the verdict check asked the model again
    ideas_retried: bool = False  # a refused brainstorm question was asked again
    verdict_problems: list[str] = field(default_factory=list)  # still flagged at the end
    idea_cards: int | None = None  # brainstorm answers: cards parsed (0 = plain text)


def main() -> None:
    args = _parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    for noisy in ("httpx2", "httpx", "sentence_transformers", "huggingface_hub", "app"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    url = _database_url(args)
    settings = Settings(database_url=SecretStr(url))  # type: ignore[call-arg]
    settings = _apply_overrides(settings, args)
    benchmark = load_benchmark(args.benchmark)
    if args.only:
        benchmark.items[:] = [i for i in benchmark.items if i.id.startswith(tuple(args.only))]
    if args.all_documents:
        everything = tuple(benchmark.documents)
        benchmark.items[:] = [replace(i, documents=everything) for i in benchmark.items]

    if args.init_db:
        _apply_migrations(url)

    memory_before = memory_snapshot()
    pool = create_pool(settings)
    pool.open(wait=True)
    try:
        repository = PostgresDocumentRepository(pool)
        embedder = SentenceTransformerEmbedder(
            settings.embedding_model, batch_size=settings.embedding_batch_size
        )
        reranker = CrossEncoderReranker(settings.reranker_name) if settings.reranker_name else None
        if reranker is not None:
            reranker.warm_up()  # so model loading is not counted in the first item's time
        llm = None
        if not args.retrieval_only:
            llm = OllamaClient(
                settings.ollama_base_url,
                settings.ollama_model,
                timeout_seconds=settings.ollama_timeout_seconds,
            )
        # Slide pictures are described only when a model is available (9b-2).
        pictures = None
        if llm is not None and settings.picture_descriptions:
            pictures = PictureSettings(
                describer=PictureDescriber(llm, settings.generation),
                max_per_document=settings.picture_max_per_document,
                min_share=settings.picture_min_share,
            )
        doc_ids, ingest_info = _ingest(
            benchmark, args.documents, repository, embedder, settings, pictures
        )
        page_texts = {
            key: {p.page_number: p.text for p in repository.get_pages(EVAL_OWNER_ID, doc_id)}
            for key, doc_id in doc_ids.items()
        }
        results = [
            _run_item(
                item,
                doc_ids,
                page_texts,
                repository,
                embedder,
                llm,
                settings,
                args.followup,
                seed=args.seed,
                reranker=reranker,
            )
            for item in benchmark.items
        ]
        if llm is not None:
            llm.close()
    finally:
        pool.close()

    report = _report(args, settings, benchmark, ingest_info, results)
    report["memory"] = {"before": memory_before, "after": memory_snapshot()}
    _write(report, results, args)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the Enoch benchmark.")
    parser.add_argument("--label", default="run", help="name for this run, e.g. baseline")
    parser.add_argument("--benchmark", type=Path, default=DEFAULT_BENCHMARK)
    parser.add_argument("--documents", type=Path, default=DEFAULT_DOCUMENTS)
    parser.add_argument("--results", type=Path, default=DEFAULT_RESULTS)
    parser.add_argument("--retrieval-only", action="store_true", help="skip the LLM")
    parser.add_argument("--init-db", action="store_true", help="apply migrations first")
    parser.add_argument("--only", nargs="*", help="run items whose id starts with these")
    parser.add_argument(
        "--all-documents",
        action="store_true",
        help="search every benchmark document for every item (harder: more distractors)",
    )
    parser.add_argument("--top-k", type=int, help="override retrieval top_k")
    parser.add_argument(
        "--hybrid", choices=["on", "off"], help="override hybrid (vector + keyword) search"
    )
    parser.add_argument("--model", help="override the Ollama model")
    parser.add_argument(
        "--think",
        choices=["on", "off", "default"],
        help="ask the model to think or not (qwen3.5); default sends nothing "
        "(for models without thinking, e.g. qwen3:4b-instruct)",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=EVAL_SEED,
        help="sampling seed (repeat with other seeds to see how stable answers are)",
    )
    parser.add_argument(
        "--pictures",
        choices=["on", "off"],
        help="describe slide pictures with the model at ingestion (default: settings)",
    )
    parser.add_argument(
        "--two-step",
        choices=["on", "off"],
        help="judgement questions: list and check facts first (on) or answer in one step",
    )
    parser.add_argument(
        "--followup",
        choices=["rewrite", "context", "none"],
        default="context",
        help="how follow-up items use their earlier turns (none = ignore the history)",
    )
    parser.add_argument(
        "--question-first", choices=["on", "off"], help="override the prompt layout"
    )
    parser.add_argument("--chunk-target", type=int, help="override chunk target tokens")
    parser.add_argument("--chunk-overlap", type=int, help="override chunk overlap tokens")
    parser.add_argument(
        "--reranker",
        help="cross-encoder reranker: none, minilm, bge, or a Hugging Face model id "
        "(default: RERANKER_MODEL)",
    )
    parser.add_argument(
        "--rerank-candidates", type=int, help="how many merged candidates to re-score"
    )
    parser.add_argument(
        "--neighbours",
        type=int,
        help="small-to-big: chunks added on each side of the best passages (0 = off)",
    )
    parser.add_argument(
        "--neighbour-passages", type=int, help="how many of the best passages get neighbours"
    )
    parser.add_argument(
        "--corrective",
        choices=["off", "partial", "all", "on"],
        help="search and answer once more after a partial answer (partial), also after a "
        "refusal (all; 'on' = all), or never (off). Default: CORRECTIVE_SEARCH",
    )
    parser.add_argument(
        "--idea-cards",
        choices=["on", "off"],
        help="write brainstorm answers as idea cards (facts, reasoning, assumptions, checks)",
    )
    parser.add_argument(
        "--verdict-check",
        choices=["on", "off"],
        help="check superlative verdicts against the cited passage, retry once if wrong",
    )
    return parser.parse_args()


def _database_url(args: argparse.Namespace) -> str:
    import os

    url = os.environ.get("EVAL_DATABASE_URL")
    if not url:
        raise SystemExit(
            "Set EVAL_DATABASE_URL to a disposable Postgres with pgvector "
            "(for example the `make test-integration` container)."
        )
    if args.init_db and "supabase.com" in url:
        raise SystemExit("Refusing to apply migrations to a Supabase database from the eval.")
    return url


def _apply_overrides(settings: Settings, args: argparse.Namespace) -> Settings:
    update: dict[str, Any] = {}
    if args.top_k:
        update["retrieval_top_k"] = args.top_k
    if args.hybrid:
        update["retrieval_hybrid"] = args.hybrid == "on"
    if args.model:
        update["ollama_model"] = args.model
    if args.think:
        update["ollama_think"] = None if args.think == "default" else args.think == "on"
    if args.two_step:
        update["judgement_two_step"] = args.two_step == "on"
    if args.idea_cards:
        update["idea_cards"] = args.idea_cards == "on"
    if args.verdict_check:
        update["verdict_check"] = args.verdict_check == "on"
    if args.pictures:
        update["picture_descriptions"] = args.pictures == "on"
    if args.question_first:
        update["prompt_question_first"] = args.question_first == "on"
    if args.chunk_target:
        update["chunk_target_tokens"] = args.chunk_target
    if args.chunk_overlap is not None:
        update["chunk_overlap_tokens"] = args.chunk_overlap
    if args.reranker is not None:
        update["reranker_model"] = args.reranker
    if args.rerank_candidates:
        update["retrieval_rerank_candidates"] = args.rerank_candidates
    if args.neighbours is not None:
        update["context_neighbours"] = args.neighbours
    if args.neighbour_passages:
        update["context_neighbour_passages"] = args.neighbour_passages
    if args.corrective:
        update["corrective_search"] = {"on": "all"}.get(args.corrective, args.corrective)
    return settings.model_copy(update=update) if update else settings


def _apply_migrations(url: str) -> None:
    with psycopg.connect(url, autocommit=True) as conn:
        exists = conn.execute("select to_regclass('public.documents') is not null").fetchone()
        if exists and exists[0]:
            logger.info("Database already migrated")
            return
        conn.execute("create schema if not exists extensions")
        for migration in sorted(MIGRATIONS.glob("*.sql")):
            conn.execute(migration.read_text())
        logger.info("Applied %d migrations", len(list(MIGRATIONS.glob("*.sql"))))


def _ingest(
    benchmark: Benchmark,
    documents_dir: Path,
    repository: PostgresDocumentRepository,
    embedder: SentenceTransformerEmbedder,
    settings: Settings,
    pictures: PictureSettings | None = None,
) -> tuple[dict[str, UUID], dict[str, Any]]:
    for existing in repository.list(EVAL_OWNER_ID):
        repository.delete(EVAL_OWNER_ID, existing.id)

    storage = MemoryStorage()
    doc_ids: dict[str, UUID] = {}
    info: dict[str, Any] = {}
    needed = {d for item in benchmark.items for d in item.documents}
    for key, spec in benchmark.documents.items():
        if key not in needed:
            continue
        path = documents_dir / spec.file
        if not path.exists():
            raise SystemExit(
                f"Missing {path}. Run scripts/fetch_eval_docs.sh and "
                "`python -m app.evaluation.synthetic`."
            )
        data = path.read_bytes()
        validated = validate_upload(
            data,
            filename=spec.file,
            content_type=None,
            max_bytes=settings.max_upload_bytes,
            max_pages=settings.max_pdf_pages,
        )
        storage_key = new_storage_key(EVAL_OWNER_ID, validated.kind)
        storage.save(storage_key, data)
        record = repository.create(
            owner_id=EVAL_OWNER_ID,
            filename=spec.file,
            storage_key=storage_key,
            sha256=validated.sha256,
            size_bytes=validated.size_bytes,
            page_count=validated.page_count,
        )
        started = time.perf_counter()
        process_document(
            repository=repository,
            storage=storage,
            embedder=embedder,
            chunking=settings.chunking,
            owner_id=EVAL_OWNER_ID,
            document_id=record.id,
            pictures=pictures,
        )
        done = repository.get(EVAL_OWNER_ID, record.id)
        if done is None or done.status != "ready":
            raise SystemExit(f"Ingestion of {spec.file} failed: {done and done.error_code}")
        doc_ids[key] = record.id
        info[key] = {
            "pages": done.page_count,
            "chunks": done.chunk_count,
            "sha256": validated.sha256,
            "ingest_ms": round((time.perf_counter() - started) * 1000),
        }
        logger.info("Ingested %s: %s pages, %s chunks", key, done.page_count, done.chunk_count)
    return doc_ids, info


def _run_item(
    item: Item,
    doc_ids: dict[str, UUID],
    page_texts: dict[str, dict[int, str]],
    repository: PostgresDocumentRepository,
    embedder: SentenceTransformerEmbedder,
    llm: OllamaClient | None,
    settings: Settings,
    followup: str = "rewrite",
    seed: int = EVAL_SEED,
    reranker: Reranker | None = None,
) -> ItemResult:
    key_of = {v: k for k, v in doc_ids.items()}
    strict = []
    selected = [doc_ids[d] for d in item.documents]
    result = ItemResult(
        id=item.id,
        type=item.type,
        expect=item.expect,
        status=item.status,
        question=item.question,
        accepted=list(item.accepted),
    )

    history = item.history if followup != "none" else ()
    # Retrieval metrics: in rewrite mode the real query is only known after the model
    # call, so the search for the curve uses the question with the previous one
    # (context mode); the given-to-the-model metric is corrected after generation.
    search_query = context_search_query(history, item.question) if history else item.question
    retrieval = retrieve(
        repository=repository,
        embedder=embedder,
        owner_id=EVAL_OWNER_ID,
        document_ids=selected,
        question=search_query,
        settings=settings.retrieval,
        top_k=RETRIEVAL_DEPTH,
        reranker=reranker,
    )
    result.search_ms = round(retrieval.duration_ms, 1)
    if "rerank" in retrieval.timings_ms:
        result.rerank_ms = round(retrieval.timings_ms["rerank"], 1)
    if retrieval.trace is not None:
        result.rerank_truncated = retrieval.trace.rerank_truncated
    ranked = [
        Passage(key_of[r.hit.document_id], tuple(r.hit.page_numbers), r.hit.text)
        for r in retrieval.results
    ]
    result.retrieved = [
        {"rank": r.rank, "document": p.document, "pages": list(p.pages), "similarity": r.similarity}
        for r, p in zip(retrieval.results, ranked, strict=True)
    ]
    if item.evidence:
        result.recall_at_5 = evidence_recall(ranked[:5], item.evidence)
        result.recall_at_10 = evidence_recall(ranked[:10], item.evidence)
        result.mrr = reciprocal_rank(ranked, item.evidence)
        strict = [anchor_evidence(e, item.facts, page_texts[e.document]) for e in item.evidence]
        result.strict_recall_at_5 = evidence_recall(ranked[:5], strict)
        result.strict_recall_at_10 = evidence_recall(ranked[:10], strict)
        result.strict_mrr = reciprocal_rank(ranked, strict)
        result.strict_recall_curve = [
            evidence_recall(ranked[:k], strict) for k in range(1, RETRIEVAL_DEPTH + 1)
        ]
        _mode, plan_k, cover = retrieval_plan(item.question, len(selected), settings.retrieval)
        given = retrieve(
            repository=repository,
            embedder=embedder,
            owner_id=EVAL_OWNER_ID,
            document_ids=selected,
            question=search_query,
            settings=settings.retrieval,
            top_k=plan_k,
            cover_every_document=cover,
            reranker=reranker,
        )
        result.prompt_recall = evidence_recall(
            [
                Passage(key_of[r.hit.document_id], tuple(r.hit.page_numbers), r.hit.text)
                for r in given.results
            ],
            strict,
        )

    if llm is None:
        return result

    options = settings.generation
    options = type(options)(**{**asdict(options), "seed": seed})
    try:
        chat = answer_question(
            repository=repository,
            embedder=embedder,
            llm=llm,
            owner_id=EVAL_OWNER_ID,
            document_ids=selected,
            question=item.question,
            retrieval_settings=settings.retrieval,
            options=options,
            history=history,
            followup="context" if followup == "none" else followup,
            general_knowledge=item.general_knowledge,
            reranker=reranker,
            # Benchmark documents are public or fictional: log what a withheld answer said.
            log_model_output=settings.log_withheld_model_output,
        )
    except Exception as exc:  # a failed item must not stop the whole run
        result.error = f"{type(exc).__name__}: {exc}"
        logger.warning("%s failed: %s", item.id, result.error)
        return result

    result.outcome = "abstain" if chat.abstained else ("partial" if chat.partial else "answer")
    result.abstention_reason = chat.abstention_reason
    result.answer = chat.answer
    result.standalone_question = chat.standalone_question
    if history and strict:
        # What the model was really given (after the rewrite, in rewrite mode).
        result.prompt_recall = evidence_recall(
            [
                Passage(key_of[r.hit.document_id], tuple(r.hit.page_numbers), r.hit.text)
                for r in chat.retrieval.results
            ],
            strict,
        )
    result.not_covered = chat.not_covered
    result.mode = chat.mode
    result.truncated = chat.truncated
    result.general_knowledge = item.general_knowledge
    result.beyond_documents = chat.beyond_documents
    result.beyond_markers_removed = chat.beyond_documents_markers_removed
    result.judgement_facts = chat.judgement_facts
    result.judgement_facts_dropped = chat.judgement_facts_dropped
    result.judgement_table = chat.judgement_table
    result.expected_mode = item.expected_mode
    result.repaired = chat.repaired
    result.self_corrected = chat.self_corrected
    result.abstention_detail = chat.abstention_detail
    result.dropped_sentences = chat.dropped_sentences
    cited = [Passage(key_of[s.hit.document_id], tuple(s.hit.page_numbers)) for s in chat.citations]
    result.cited = [{"document": c.document, "pages": list(c.pages)} for c in cited]
    result.claims_checked = sum(1 for c in chat.claim_support if c.score is not None)
    result.low_support = [c.text for c in chat.claim_support if c.low]
    result.sources = [
        {
            "id": f"S{n}",
            "document": key_of[h.document_id],
            "pages": list(h.page_numbers),
            "text": h.text,
            "neighbour": h.chunk_id in chat.neighbour_chunk_ids,
        }
        for n, h in enumerate(chat.prompt_passages, start=1)
    ]
    result.neighbours_added = len(chat.neighbour_chunk_ids)
    result.no_direct_answer = chat.no_direct_answer
    result.corrective = chat.corrective
    result.corrective_kept = chat.corrective_kept
    result.verdict_retried = chat.verdict_retried
    result.ideas_retried = chat.ideas_retried
    result.verdict_problems = list(chat.verdict_problems)
    if chat.mode == "brainstorm" and not chat.abstained:
        parsed = parse_idea_cards(chat.answer)
        result.idea_cards = len(parsed.cards) if parsed else 0
    if strict:
        result.context_recall = evidence_recall(
            [
                Passage(key_of[h.document_id], tuple(h.page_numbers), h.text)
                for h in chat.prompt_passages
            ],
            strict,
        )
    result.from_picture = any(PICTURE_LABEL in s.hit.text for s in chat.citations)
    result.timings_ms = {k: round(v, 1) for k, v in chat.timings_ms.items()}
    result.prompt_tokens = chat.prompt_tokens
    result.completion_tokens = chat.completion_tokens
    if item.expect != "abstain" and not chat.abstained:
        result.fact_recall = fact_recall(_scored_text(item, chat.answer), item.facts)
        result.citation_precision = citation_precision(cited, item.evidence)
        result.citation_evidence_recall = evidence_recall(cited, item.evidence)
    elif item.expect != "abstain":
        result.fact_recall = 0.0
    result.forbidden_found = forbidden_hits(chat.answer, item.forbidden)
    logger.info("%-14s expect=%-7s got=%-7s", item.id, item.expect, result.outcome)
    return result


def _scored_text(item: Item, answer: str) -> str:
    """For judgement and reasoning questions the key facts must be in the direct answer:
    a reasoning section that lists every option (40%, 35%, 25%) must not rescue a wrong
    verdict, and a later "Correction:" must not rescue a wrong first result (ob-04, 9b-2:
    "May, +480" scored correct because "June" and "665" came further down)."""
    if item.type in ("judgement", "reasoning"):
        return answer.split(REASONING_HEADING, 1)[0]
    return answer


def _summary(results: list[ItemResult]) -> dict[str, Any]:
    answerable = [r for r in results if r.expect != "abstain"]
    unanswerable = [r for r in results if r.expect == "abstain"]
    generated = [r for r in results if r.outcome is not None]
    summary: dict[str, Any] = {
        "items": len(results),
        "recall_at_5": mean(r.recall_at_5 for r in answerable),
        "recall_at_10": mean(r.recall_at_10 for r in answerable),
        "mrr": mean(r.mrr for r in answerable),
        "strict_recall_at_5": mean(r.strict_recall_at_5 for r in answerable),
        "strict_recall_at_10": mean(r.strict_recall_at_10 for r in answerable),
        "strict_mrr": mean(r.strict_mrr for r in answerable),
        "prompt_recall": mean(r.prompt_recall for r in answerable),
        "context_recall": mean(r.context_recall for r in answerable),
        "strict_recall_curve": [
            mean(r.strict_recall_curve[k] for r in answerable if r.strict_recall_curve)
            for k in range(RETRIEVAL_DEPTH)
        ],
        "search_ms_p50": percentile([r.search_ms for r in results if r.search_ms], 0.5),
        "search_ms_p90": percentile([r.search_ms for r in results if r.search_ms], 0.9),
        "rerank_ms_p50": percentile([r.rerank_ms for r in results if r.rerank_ms], 0.5),
        "rerank_ms_p90": percentile([r.rerank_ms for r in results if r.rerank_ms], 0.9),
        "rerank_truncated": sum(r.rerank_truncated for r in results),
    }
    if generated:
        gen_answerable = [r for r in answerable if r.outcome is not None]
        gen_unanswerable = [r for r in unanswerable if r.outcome is not None]
        expected_full = [r for r in gen_answerable if r.expect == "answer"]
        expected_partial = [r for r in gen_answerable if r.expect == "partial"]
        summary.update(
            {
                "fact_recall": mean(r.fact_recall for r in gen_answerable),
                "citation_precision": mean(r.citation_precision for r in gen_answerable),
                "citation_evidence_recall": mean(
                    r.citation_evidence_recall for r in gen_answerable
                ),
                "correct_outcome_rate": _rate([r for r in generated if not r.error], _outcome_ok),
                "correct_abstention_rate": _rate(gen_unanswerable, _outcome_ok),
                "false_abstention_rate": _rate(
                    gen_answerable, lambda r: r.outcome == "abstain" and not _outcome_ok(r)
                ),
                "partial_flag_on_full_answers": _rate(
                    expected_full, lambda r: r.outcome == "partial" and not _outcome_ok(r)
                ),
                "partial_detected": _rate(expected_partial, lambda r: r.outcome == "partial"),
                "forbidden_fact_rate": _rate(
                    [r for r in generated if not r.error], lambda r: bool(r.forbidden_found)
                ),
                "retry_rate": _rate(
                    [r for r in generated if not r.error],
                    lambda r: r.repaired and not r.self_corrected,
                ),
                "self_correction_rate": _rate(
                    [r for r in generated if not r.error], lambda r: r.self_corrected
                ),
                "beyond_given": _rate(
                    [r for r in generated if r.general_knowledge and not r.error],
                    lambda r: bool(r.beyond_documents),
                ),
                "beyond_markers_removed": sum(r.beyond_markers_removed for r in generated),
                "idea_cards_rate": _rate(
                    [r for r in generated if r.idea_cards is not None],
                    lambda r: bool(r.idea_cards),
                ),
                "routing_accuracy": _rate(
                    [r for r in generated if r.mode is not None],
                    lambda r: r.mode == r.expected_mode,
                ),
                "errors": sum(1 for r in results if r.error),
                "claims_checked": sum(r.claims_checked for r in generated),
                "low_support_claims": sum(len(r.low_support) for r in generated),
                "neighbours_added": sum(r.neighbours_added for r in generated),
                "corrective_runs": sum(1 for r in generated if r.corrective),
                "corrective_kept": sum(1 for r in generated if r.corrective_kept),
                "verdict_retries": sum(1 for r in generated if r.verdict_retried),
                "verdict_flagged": sum(1 for r in generated if r.verdict_problems),
            }
        )
        for key in (
            "retrieval",
            "judgement_extract",
            "general_knowledge",
            "generation",
            "llm_prompt_eval",
            "llm_decode",
            "total",
        ):
            values = [r.timings_ms[key] for r in generated if key in r.timings_ms]
            summary[f"{key}_ms_p50"] = percentile(values, 0.5)
            summary[f"{key}_ms_p90"] = percentile(values, 0.9)
        summary["prompt_tokens_p50"] = percentile(
            [r.prompt_tokens for r in generated if r.prompt_tokens], 0.5
        )
    return summary


def _outcome_ok(r: ItemResult) -> bool:
    return r.outcome in (r.accepted or [r.expect])


def _rate(rows: list[ItemResult], predicate) -> float | None:
    return sum(1 for r in rows if predicate(r)) / len(rows) if rows else None


def _report(args, settings, benchmark, ingest_info, results) -> dict[str, Any]:
    by_type: dict[str, list[ItemResult]] = defaultdict(list)
    for r in results:
        by_type[r.type].append(r)
    return {
        "label": args.label,
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "config": {
            "embedding_model": settings.embedding_model,
            "llm": None if args.retrieval_only else settings.ollama_model,
            "think": settings.ollama_think,
            "picture_descriptions": settings.picture_descriptions and not args.retrieval_only,
            "chunking": asdict(settings.chunking),
            "retrieval": asdict(settings.retrieval),
            "reranker": settings.reranker_name or None,
            "generation": asdict(settings.generation),
            "seed": None if args.retrieval_only else args.seed,
            "all_documents": args.all_documents,
            "followup": args.followup,
        },
        "documents": ingest_info,
        "draft_items": sum(1 for i in benchmark.items if i.status == "draft"),
        "summary": _summary(results),
        "by_type": {t: _summary(rows) for t, rows in sorted(by_type.items())},
    }


def _write(report: dict[str, Any], results: list[ItemResult], args: argparse.Namespace) -> None:
    args.results.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    base = args.results / f"{stamp}-{args.label}"
    payload = {**report, "items": [asdict(r) for r in results]}
    base.with_suffix(".json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    base.with_suffix(".md").write_text(_markdown(report, results), encoding="utf-8")
    print(_markdown(report, results))
    print(f"\nWrote {base}.json and {base}.md")


def _fmt(value: Any, pct: bool = True) -> str:
    if value is None:
        return "–"
    if isinstance(value, float):
        return f"{value * 100:.0f}%" if pct else f"{value:,.0f}"
    return str(value)


PCT_KEYS = [
    ("recall_at_5", "Evidence recall@5"),
    ("recall_at_10", "Evidence recall@10"),
    ("mrr", "MRR"),
    ("strict_recall_at_5", "Strict recall@5 (answer text in passage)"),
    ("strict_recall_at_10", "Strict recall@10"),
    ("strict_mrr", "Strict MRR"),
    ("prompt_recall", "Strict recall of the passages given to the model"),
    ("context_recall", "Strict recall of everything in the prompt (neighbours included)"),
    ("fact_recall", "Fact recall"),
    ("citation_precision", "Citation precision"),
    ("citation_evidence_recall", "Citation evidence recall"),
    ("correct_outcome_rate", "Correct outcome (answer / partial / refusal)"),
    ("correct_abstention_rate", "Correct abstentions"),
    ("false_abstention_rate", "False abstentions"),
    ("partial_flag_on_full_answers", "'Partly answered' on full answers"),
    ("partial_detected", "Partial questions flagged partial"),
    ("forbidden_fact_rate", "Answers using a forbidden fact"),
    ("retry_rate", "Answers retried after a failed arithmetic check"),
    ("self_correction_rate", "Answers retried after correcting themselves midway"),
    ("routing_accuracy", "Questions routed to the expected mode"),
    ("idea_cards_rate", "Brainstorm answers shown as idea cards"),
    ("beyond_given", "'Beyond your documents' given, when asked"),
]
COUNT_KEYS = [
    ("claims_checked", "Cited sentences checked by word overlap"),
    ("low_support_claims", "of which below the support threshold"),
    ("neighbours_added", "Neighbouring passages added (small-to-big)"),
    ("corrective_runs", "Corrective searches run (after a refusal or partial answer)"),
    ("corrective_kept", "of which the second answer was kept"),
    ("verdict_retries", "Verdict-check retries (wrong maximum or minimum)"),
    ("verdict_flagged", "of which still flagged after the retry"),
]
MS_KEYS = [
    ("retrieval_ms", "Retrieval"),
    ("judgement_extract_ms", "Judgement step A: listing facts"),
    ("general_knowledge_ms", "'Beyond your documents' call"),
    ("llm_prompt_eval_ms", "Model reading the prompt"),
    ("llm_decode_ms", "Model writing the answer"),
    ("total_ms", "Total"),
]


def _memory_lines(memory: dict[str, Any] | None) -> list[str]:
    if not memory:
        return []
    after, before = memory["after"], memory["before"]
    parts = [f"eval process peak {_fmt(after['process_peak_mb'], False)} MB"]
    if after.get("mps_driver_mb") is not None:
        parts.append(f"PyTorch on the GPU {_fmt(after['mps_driver_mb'], False)} MB at the end")
    if after.get("swap_used_mb") is not None:
        swap = f"{_fmt(before.get('swap_used_mb'), False)} → {_fmt(after['swap_used_mb'], False)}"
        parts.append(f"swap used {swap} MB")
    return ["Memory: " + " · ".join(parts) + " (Ollama's own memory not included)", ""]


def _markdown(report: dict[str, Any], results: list[ItemResult]) -> str:
    s = report["summary"]
    cfg = report["config"]
    llm = cfg["llm"] or "none (retrieval only)"
    lines = [
        f"# Enoch benchmark: {report['label']}",
        "",
        f"{report['created_at']} · {s['items']} items "
        f"({report['draft_items']} not yet reviewed) · LLM: {llm}",
        "",
        f"Chunking {cfg['chunking']} · retrieval top_k={cfg['retrieval']['top_k']}"
        + f" · hybrid={'on' if cfg['retrieval']['hybrid'] else 'off'}"
        + f" · reranker={cfg.get('reranker') or 'off'}"
        + (
            f" · neighbours={cfg['retrieval']['neighbours']} for the best "
            f"{cfg['retrieval']['neighbour_passages']}"
            if cfg["retrieval"].get("neighbours")
            else ""
        )
        + (
            f" · corrective search: {cfg['retrieval']['corrective']}"
            if cfg["retrieval"].get("corrective") not in (None, False, "off")
            else ""
        )
        + (f" ({cfg['retrieval']['rerank_candidates']} candidates)" if cfg.get("reranker") else "")
        + f" · follow-ups={cfg.get('followup', 'context')}"
        + (" · every document searched for every question" if cfg["all_documents"] else ""),
        "",
        *_memory_lines(report.get("memory")),
        "| Metric | Value |",
        "|---|---|",
    ]
    lines += [f"| {name} | {_fmt(s.get(key))} |" for key, name in PCT_KEYS if key in s]
    lines += [f"| {name} | {s[key]} |" for key, name in COUNT_KEYS if key in s]
    curve = s.get("strict_recall_curve") or []
    if any(v is not None for v in curve):
        lines += ["", "Strict recall by number of passages:", ""]
        lines += ["| k | " + " | ".join(str(k) for k in range(1, len(curve) + 1)) + " |"]
        lines += ["|---" * (len(curve) + 1) + "|"]
        lines += ["| recall | " + " | ".join(_fmt(v) for v in curve) + " |"]
    search = _fmt(s.get("search_ms_p50"), False), _fmt(s.get("search_ms_p90"), False)
    lines += ["", "| Search, top 10 (ms) | p50 | p90 |", "|---|---|---|"]
    lines.append(f"| Whole search | {search[0]} | {search[1]} |")
    if s.get("rerank_ms_p50") is not None:
        rerank = _fmt(s.get("rerank_ms_p50"), False), _fmt(s.get("rerank_ms_p90"), False)
        lines.append(f"| of which reranking | {rerank[0]} | {rerank[1]} |")
        lines.append(f"| Reranked passages cut at the length limit | {s['rerank_truncated']} | |")
    if "total_ms_p50" in s:
        lines += ["", "| Time (ms) | p50 | p90 |", "|---|---|---|"]
        for key, name in MS_KEYS:
            p50, p90 = _fmt(s.get(key + "_p50"), False), _fmt(s.get(key + "_p90"), False)
            lines.append(f"| {name} | {p50} | {p90} |")
        tokens = _fmt(s.get("prompt_tokens_p50"), False)
        lines.append(f"| Prompt tokens (p50) | {tokens} | |")

    lines += ["", "## By question type", ""]
    lines += [
        "| Type | n | Recall@5 | Strict@5 | Facts | Outcome OK |",
        "|---|---|---|---|---|---|",
    ]
    for type_, summary in report["by_type"].items():
        rows = [r for r in results if r.type == type_]
        ok = [r for r in rows if r.outcome is not None]
        outcome_ok = sum(1 for r in ok if _outcome_ok(r)) / len(ok) if ok else None
        lines.append(
            f"| {type_} | {len(rows)} | {_fmt(summary.get('recall_at_5'))} | "
            f"{_fmt(summary.get('strict_recall_at_5'))} | "
            f"{_fmt(summary.get('fact_recall'))} | {_fmt(outcome_ok)} |"
        )

    misses = [
        r
        for r in results
        if (r.prompt_recall is not None and r.prompt_recall < 1)
        or (r.outcome is not None and not _outcome_ok(r))
        or (r.fact_recall is not None and r.fact_recall < 1)
        or r.forbidden_found
        or r.dropped_sentences
        or (r.mode is not None and r.mode != r.expected_mode)
        or r.truncated
        or r.low_support
        or r.no_direct_answer
        or r.corrective
        or r.error
    ]
    if misses:
        lines += ["", "## Items to look at", ""]
        for r in misses:
            problems = []
            if r.prompt_recall is not None and r.prompt_recall < 1:
                problems.append(f"answer passage given to the model {_fmt(r.prompt_recall)}")
            if r.outcome is not None and not _outcome_ok(r):
                why = r.abstention_reason
                if r.abstention_detail:
                    why = f"{why}: {r.abstention_detail}"
                problems.append(f"expected {r.expect}, got {r.outcome} ({why})")
            if r.fact_recall is not None and r.fact_recall < 1:
                problems.append(f"facts {_fmt(r.fact_recall)}")
            if r.forbidden_found:
                problems.append(f"forbidden {r.forbidden_found}")
            if r.dropped_sentences:
                problems.append(f"{r.dropped_sentences} sentence(s) removed")
            if r.judgement_facts is not None or r.judgement_facts_dropped:
                problems.append(
                    f"judgement facts: {r.judgement_facts or 0} kept, "
                    f"{r.judgement_facts_dropped} dropped"
                )
            if r.truncated:
                problems.append("answer cut off at the token limit")
            for text in r.low_support:
                problems.append(f"low support: {text[:80]!r}")
            if r.no_direct_answer:
                problems.append("no direct answer before 'Reasoning:'")
            if r.corrective:
                kept = "kept" if r.corrective_kept else "not kept"
                problems.append(f"corrective search after a {r.corrective} ({kept})")
            if r.idea_cards == 0:
                problems.append("brainstorm answer not written as idea cards")
            if r.verdict_retried:
                problems.append("verdict check retried")
            if r.ideas_retried:
                problems.append("brainstorm refusal retried")
            for text in r.verdict_problems:
                problems.append(f"verdict still flagged: {text[:100]}")
            if r.mode is not None and r.mode != r.expected_mode:
                problems.append(f"routed as {r.mode}, expected {r.expected_mode}")
            if r.error:
                problems.append(r.error)
            lines.append(f"- **{r.id}** ({r.type}): {'; '.join(problems)}")
    asked = [r for r in results if r.general_knowledge]
    if asked:
        # Not scored automatically: the section is the model's own, unchecked knowledge.
        lines += ["", "## 'Beyond your documents' (read by hand)", ""]
        for r in asked:
            text = " ".join((r.beyond_documents or "(none)").split())
            lines.append(f"- **{r.id}**: {text[:400]}")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    main()
