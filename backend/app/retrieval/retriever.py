"""Vector retrieval over the owner's selected documents.

Security rules enforced here (and again in SQL):
- the owner comes from the backend identity, never from the request body;
- an empty selection is rejected, never treated as "search everything";
- every selected ID must belong to the owner (otherwise: not found);
- only 'ready' documents can be searched.
"""

import re
import time
from dataclasses import dataclass, field
from uuid import UUID

from app.core.errors import DocumentNotReadyError, NoDocumentsSelectedError, NotFoundError
from app.db.documents import ChunkHit, DocumentRepository
from app.ingestion.embedder import Embedder
from app.retrieval.settings import RetrievalSettings

__all__ = ["RetrievalSettings", "reciprocal_rank_fusion", "remove_redundant", "retrieve"]

_WORD = re.compile(r"\w+")
SHINGLE_SIZE = 5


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


def retrieve(
    *,
    repository: DocumentRepository,
    embedder: Embedder,
    owner_id: UUID,
    document_ids: list[UUID],
    question: str,
    settings: RetrievalSettings,
    top_k: int | None = None,
) -> RetrievalResult:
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
    if settings.hybrid:
        keyword = repository.keyword_search_chunks(
            owner_id, selected, question, query_vector, limit=limit
        )
        timings["keyword_search"] = (time.perf_counter() - t2) * 1000
        candidates = reciprocal_rank_fusion([candidates, keyword], settings.rrf_k)

    within = [
        h
        for h in candidates
        if settings.max_distance is None or h.distance <= settings.max_distance
    ]
    kept, redundant = remove_redundant(within, k, settings.overlap_threshold)

    return RetrievalResult(
        results=[RankedHit(rank=i + 1, hit=h) for i, h in enumerate(kept)],
        embedding_model=embedder.model_name,
        candidates_considered=len(candidates),
        removed_as_redundant=redundant,
        removed_by_distance=len(candidates) - len(within),
        duration_ms=(time.perf_counter() - started) * 1000,
        timings_ms=timings,
    )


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
    order = sorted(scores, key=lambda cid: (-scores[cid], first_seen[cid].distance))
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
