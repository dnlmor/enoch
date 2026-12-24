"""Vector retrieval over the owner's selected documents.

Security rules enforced here (and again in SQL):
- the owner comes from the backend identity, never from the request body;
- an empty selection is rejected, never treated as "search everything";
- every selected ID must belong to the owner (otherwise: not found);
- only 'ready' documents can be searched.
"""

import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from uuid import UUID

from app.core.errors import DocumentNotReadyError, NoDocumentsSelectedError, NotFoundError
from app.db.documents import ChunkHit, DocumentRepository
from app.ingestion.embedder import Embedder
from app.retrieval.reranker import Reranker
from app.retrieval.settings import RetrievalSettings

__all__ = ["RetrievalSettings", "reciprocal_rank_fusion", "remove_redundant", "retrieve"]

logger = logging.getLogger(__name__)

_WORD = re.compile(r"\w+")
SHINGLE_SIZE = 5


# Candidates shown in the "How Enoch found this answer" trace (the best of the merged
# list, plus any passage added for a named or uncovered document).
TRACE_CANDIDATES = 15


@dataclass(frozen=True)
class TraceCandidate:
    """One passage considered for the answer, and how each search ranked it."""

    hit: ChunkHit
    vector_rank: int | None  # position in the vector (meaning) search, 1 = best
    keyword_rank: int | None  # position in the keyword search; None if not found there
    fused_score: float | None  # reciprocal rank fusion score (hybrid search)
    rerank_rank: int | None  # position after the cross-encoder; None if not re-scored
    rerank_score: float | None  # the cross-encoder's raw score (higher = more relevant)
    selected: bool  # among the passages retrieval returned
    reason: str | None  # why selected: ranked, fair_share, named_document, every_document


@dataclass(frozen=True)
class RetrievalTrace:
    hybrid: bool
    documents_searched: int
    top_k: int
    every_document: bool
    vector_candidates: int
    keyword_candidates: int
    candidates: list[TraceCandidate]
    reranker: str | None = None  # model name when reranking was on
    reranked: int = 0  # candidates the reranker scored
    rerank_truncated: int = 0  # of those, pairs cut at the model's length limit
    rerank_ms: float | None = None


@dataclass(frozen=True)
class RankedHit:
    rank: int
    hit: ChunkHit

    @property
    def similarity(self) -> float:
        return 1.0 - self.hit.distance


@dataclass(frozen=True)
class RetrievalResult:
    results: list[RankedHit]
    embedding_model: str
    candidates_considered: int
    removed_as_redundant: int
    removed_by_distance: int
    duration_ms: float
    timings_ms: dict[str, float] = field(default_factory=dict)
    trace: RetrievalTrace | None = None


def retrieve(
    *,
    repository: DocumentRepository,
    embedder: Embedder,
    owner_id: UUID,
    document_ids: list[UUID],
    question: str,
    settings: RetrievalSettings,
    top_k: int | None = None,
    cover_every_document: bool = False,
    reranker: Reranker | None = None,
) -> RetrievalResult:
    """`cover_every_document` (questions about several documents as a set): each
    selected document gets its best passage for the question, as a named document does.

    With a `reranker`, the best `settings.rerank_candidates` of the merged ranking (at
    least k) are re-scored by the cross-encoder and reordered before near-duplicate
    removal and the per-document rules; the rest keep their order after them."""
    started = time.perf_counter()
    selected = list(dict.fromkeys(document_ids))  # de-duplicate, keep order
    if not selected:
        raise NoDocumentsSelectedError()
    if len(selected) > settings.max_documents:
        raise NoDocumentsSelectedError(
            f"Select at most {settings.max_documents} documents per question."
        )

    statuses = repository.statuses(owner_id, selected)
    missing = [d for d in selected if d not in statuses]
    if missing:
        # Same response for "doesn't exist" and "belongs to someone else".
        raise NotFoundError("One or more selected documents were not found.")
    not_ready = [str(d) for d in selected if statuses[d] != "ready"]
    if not_ready:
        raise DocumentNotReadyError(document_ids=not_ready)

    k = top_k or settings.top_k
    t0 = time.perf_counter()
    query_vector = embedder.embed_query(question)
    if len(query_vector) != embedder.dimension:
        raise RuntimeError("Query embedding has the wrong dimension")
    t1 = time.perf_counter()
    limit = k * settings.candidate_multiplier
    candidates = repository.search_chunks(owner_id, selected, query_vector, limit=limit)
    t2 = time.perf_counter()
    timings = {"embed_query": (t1 - t0) * 1000, "vector_search": (t2 - t1) * 1000}
    vector_ranks = {h.chunk_id: i for i, h in enumerate(candidates, start=1)}
    keyword_ranks: dict[UUID, int] = {}
    fused: dict[UUID, float] = {}
    if settings.hybrid:
        keyword = repository.keyword_search_chunks(
            owner_id, selected, question, query_vector, limit=limit
        )
        timings["keyword_search"] = (time.perf_counter() - t2) * 1000
        keyword_ranks = {h.chunk_id: i for i, h in enumerate(keyword, start=1)}
        fused = rrf_scores([candidates, keyword], settings.rrf_k)
        candidates = reciprocal_rank_fusion([candidates, keyword], settings.rrf_k)

    within = [
        h
        for h in candidates
        if settings.max_distance is None or h.distance <= settings.max_distance
    ]
    rerank_ranks: dict[UUID, int] = {}
    rerank_scores: dict[UUID, float] = {}
    rerank_truncated = 0
    if reranker is not None and within:
        t3 = time.perf_counter()
        head = within[: max(settings.rerank_candidates, k)]
        scored = reranker.score(question, [h.text for h in head])
        order = sorted(range(len(head)), key=lambda i: (-scored.scores[i], i))
        head = [head[i] for i in order]
        rerank_scores = {h.chunk_id: scored.scores[i] for h, i in zip(head, order, strict=True)}
        rerank_ranks = {h.chunk_id: n for n, h in enumerate(head, start=1)}
        rerank_truncated = scored.truncated
        within = head + within[len(head) :]
        timings["rerank"] = (time.perf_counter() - t3) * 1000
        if rerank_truncated:
            logger.info(
                "Reranker: %d of %d passages cut at the length limit",
                rerank_truncated,
                len(head),
            )
    if cover_every_document and len(selected) > 1:
        # A fair share for each document: they take turns adding their next-best passage
        # (in rank order) until k, so one long document cannot fill every slot.
        ordered, redundant = remove_redundant(within, len(within), settings.overlap_threshold)
        kept = _take_turns(ordered, selected, k)
        first_reason = "fair_share"
    else:
        kept, redundant = remove_redundant(within, k, settings.overlap_threshold)
        first_reason = "ranked"
    reasons = {h.chunk_id: first_reason for h in kept}
    if len(selected) > 1:

        def best_in(doc_id: UUID, clause: str) -> ChunkHit | None:
            # Search that one document with the part of the question that names it:
            # the whole question is often mostly about the other document.
            vector = query_vector if clause == question else embedder.embed_query(clause)
            ranked = [repository.search_chunks(owner_id, [doc_id], vector, limit=3)]
            if settings.hybrid:
                ranked.append(
                    repository.keyword_search_chunks(owner_id, [doc_id], clause, vector, limit=3)
                )
            fused = reciprocal_rank_fusion(ranked, settings.rrf_k)
            return fused[0] if fused else None

        kept = _include_named_documents(
            kept, question, repository.filenames(owner_id, selected), best_in
        )
        for h in kept:
            reasons.setdefault(h.chunk_id, "named_document")
        if cover_every_document:
            kept = _include_every_document(kept, selected, question, best_in)
            for h in kept:
                reasons.setdefault(h.chunk_id, "every_document")

    kept_ids = {h.chunk_id for h in kept}
    within_ids = {h.chunk_id for h in within}
    # Best first in the final order (after reranking), then any cut by distance.
    in_order = within + [h for h in candidates if h.chunk_id not in within_ids]
    shown = in_order[:TRACE_CANDIDATES]
    shown_ids = {h.chunk_id for h in shown}
    shown += [h for h in kept if h.chunk_id not in shown_ids]
    trace = RetrievalTrace(
        hybrid=settings.hybrid,
        documents_searched=len(selected),
        top_k=k,
        every_document=cover_every_document and len(selected) > 1,
        vector_candidates=len(vector_ranks),
        keyword_candidates=len(keyword_ranks),
        reranker=reranker.model_name if reranker is not None else None,
        reranked=len(rerank_ranks),
        rerank_truncated=rerank_truncated,
        rerank_ms=timings.get("rerank"),
        candidates=[
            TraceCandidate(
                hit=h,
                vector_rank=vector_ranks.get(h.chunk_id),
                keyword_rank=keyword_ranks.get(h.chunk_id),
                fused_score=fused.get(h.chunk_id),
                rerank_rank=rerank_ranks.get(h.chunk_id),
                rerank_score=rerank_scores.get(h.chunk_id),
                selected=h.chunk_id in kept_ids,
                reason=reasons.get(h.chunk_id) if h.chunk_id in kept_ids else None,
            )
            for h in shown
        ],
    )

    return RetrievalResult(
        results=[RankedHit(rank=i + 1, hit=h) for i, h in enumerate(kept)],
        embedding_model=embedder.model_name,
        candidates_considered=len(candidates),
        removed_as_redundant=redundant,
        removed_by_distance=len(candidates) - len(within),
        duration_ms=(time.perf_counter() - started) * 1000,
        timings_ms=timings,
        trace=trace,
    )


# Filename words too generic to show that a question is about one specific document.
_GENERIC_NAME_WORDS = {
    "pdf",
    "the",
    "and",
    "for",
    "with",
    "from",
    "final",
    "draft",
    "copy",
    "version",
    "new",
    "document",
    "documents",
    "file",
    "report",
    "paper",
    "notes",
    "slides",
    "chapter",
    "part",
}


def name_words(filename: str) -> set[str]:
    """Distinctive words of a filename: "ragas-2309.15217v2.pdf" -> {"ragas"}."""
    stem = filename.rsplit(".", 1)[0].lower()
    words = {re.sub(r"\d+$", "", w) for w in re.split(r"[^a-z0-9]+", stem)}
    return {w for w in words if len(w) >= 3 and w.isalpha() and w not in _GENERIC_NAME_WORDS}


def _include_named_documents(
    kept: list[ChunkHit],
    question: str,
    filenames: dict[UUID, str],
    best_in: Callable[[UUID, str], ChunkHit | None],
) -> list[ChunkHit]:
    """Make sure every selected document the question names has a passage.

    A question such as "What does Ragas call X, and what does NIST say about Y?" needs
    both documents, but one of them can fill the whole top k. For each named document,
    the best passage for the part of the question that names it ("what does NIST say
    about Y") is searched within that document; if it is not already included, it
    replaces the lowest-ranked passage of a document that has more than one. For a
    single-part question, any passage from the named document is enough (requiring
    its best passage measured no gain). Questions naming no selected document are
    unchanged.
    """
    named = {
        d: words
        for d, name in filenames.items()
        if (words := name_words(name) & _words_of(question))
    }
    result = list(kept)
    for doc_id, words in named.items():
        clause = _clause_naming(question, words)
        if clause == question and any(h.document_id == doc_id for h in result):
            continue  # single-part question: any passage from the document will do
        counts: dict[UUID, int] = {}
        for h in result:
            counts[h.document_id] = counts.get(h.document_id, 0) + 1
        best = best_in(doc_id, clause)
        if best is None or any(h.chunk_id == best.chunk_id for h in result):
            continue
        removable = [i for i, h in enumerate(result) if counts[h.document_id] > 1]
        if not removable:
            continue
        result.pop(removable[-1])
        result.append(best)
    return result


def _take_turns(ordered: list[ChunkHit], selected: list[UUID], k: int) -> list[ChunkHit]:
    """Round-robin by document over a ranked list; the documents' order is that of their
    best passage, so the best passage overall stays first."""
    queues: dict[UUID, list[ChunkHit]] = {}
    for hit in ordered:
        queues.setdefault(hit.document_id, []).append(hit)
    turn_order = list(queues)  # first appearance = best passage first
    result: list[ChunkHit] = []
    while len(result) < k and any(queues.values()):
        for doc_id in turn_order:
            if queues[doc_id] and len(result) < k:
                result.append(queues[doc_id].pop(0))
    return result


def _include_every_document(
    kept: list[ChunkHit],
    selected: list[UUID],
    question: str,
    best_in: Callable[[UUID, str], ChunkHit | None],
) -> list[ChunkHit]:
    """Give each selected document without a passage its best one for the question,
    replacing the lowest-ranked passage of a document that has more than one."""
    result = list(kept)
    for doc_id in selected:
        if any(h.document_id == doc_id for h in result):
            continue
        best = best_in(doc_id, question)
        if best is None:
            continue
        counts: dict[UUID, int] = {}
        for h in result:
            counts[h.document_id] = counts.get(h.document_id, 0) + 1
        removable = [i for i, h in enumerate(result) if counts[h.document_id] > 1]
        if not removable:
            result.append(best)  # every document already has just one: make room
            continue
        result.pop(removable[-1])
        result.append(best)
    return result


def _words_of(text: str) -> set[str]:
    return {re.sub(r"\d+$", "", w) for w in re.findall(r"[a-z0-9]+", text.lower())}


_CLAUSE_BREAK = re.compile(
    r"\s*(?:[;?]|,?\s+and\s+(?=(?:what|which|who|how|when|where|why)\b))\s*", re.I
)


def _clause_naming(question: str, words: set[str]) -> str:
    """The part of a multi-part question that names the document, else the question."""
    for clause in _CLAUSE_BREAK.split(question):
        if clause and _words_of(clause) & words:
            return clause
    return question


def rrf_scores(rankings: list[list[ChunkHit]], k: int = 60) -> dict[UUID, float]:
    """Each chunk's reciprocal rank fusion score (shown in the retrieval trace)."""
    scores: dict[UUID, float] = {}
    for ranking in rankings:
        for rank, hit in enumerate(ranking, start=1):
            scores[hit.chunk_id] = scores.get(hit.chunk_id, 0.0) + 1.0 / (k + rank)
    return scores


def reciprocal_rank_fusion(rankings: list[list[ChunkHit]], k: int = 60) -> list[ChunkHit]:
    """Merge rankings: each list adds 1 / (k + rank) for every chunk it contains.

    Rank-based, so vector distances and keyword scores need no common scale. A chunk
    found by both searches rises above one found by only one of them.
    """
    scores: dict[UUID, float] = {}
    first_seen: dict[UUID, ChunkHit] = {}
    for ranking in rankings:
        for rank, hit in enumerate(ranking, start=1):
            scores[hit.chunk_id] = scores.get(hit.chunk_id, 0.0) + 1.0 / (k + rank)
            first_seen.setdefault(hit.chunk_id, hit)
    # Ties broken by distance, then by file and position (never by the random chunk id),
    # so the same documents give the same order on every run.
    order = sorted(
        scores,
        key=lambda cid: (
            -scores[cid],
            first_seen[cid].distance,
            first_seen[cid].filename,
            first_seen[cid].chunk_index,
        ),
    )
    return [first_seen[cid] for cid in order]


def remove_redundant(
    hits: list[ChunkHit], limit: int, threshold: float
) -> tuple[list[ChunkHit], int]:
    """Walk hits best-first; skip one that mostly repeats an already kept chunk
    of the SAME document. Lower-ranked hits refill the freed slots.

    Sharing a page, or the normal overlap between neighbouring chunks, is not
    redundancy: only a large share of identical word sequences is.
    """
    kept: list[ChunkHit] = []
    kept_shingles: list[set[tuple[str, ...]]] = []
    skipped = 0
    for hit in hits:
        if len(kept) == limit:
            break
        shingles = _shingles(hit.text)
        if any(
            other.document_id == hit.document_id and overlap_ratio(shingles, other_sh) >= threshold
            for other, other_sh in zip(kept, kept_shingles, strict=True)
        ):
            skipped += 1
            continue
        kept.append(hit)
        kept_shingles.append(shingles)
    return kept, skipped


def overlap_ratio(a: set[tuple[str, ...]], b: set[tuple[str, ...]]) -> float:
    """Share of the smaller chunk's word 5-grams that also appear in the other."""
    if not a or not b:
        return 0.0
    return len(a & b) / min(len(a), len(b))


def _shingles(text: str) -> set[tuple[str, ...]]:
    words = _WORD.findall(text.lower())
    if len(words) < SHINGLE_SIZE:
        return {tuple(words)} if words else set()
    return {tuple(words[i : i + SHINGLE_SIZE]) for i in range(len(words) - SHINGLE_SIZE + 1)}
