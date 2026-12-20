"""Retrieval knobs. Kept dependency-free so configuration can import it."""

from dataclasses import dataclass


@dataclass(frozen=True)
class RetrievalSettings:
    top_k: int = 5
    candidate_multiplier: int = 4
    overlap_threshold: float = 0.5
    max_distance: float | None = None
    max_documents: int = 50
    # Hybrid search: merge vector and keyword rankings with reciprocal rank fusion.
    hybrid: bool = False
    rrf_k: int = 60
    # Cross-encoder reranking (on when a reranker is passed to retrieve()): how many of
    # the merged candidates to re-score; never fewer than top_k.
    rerank_candidates: int = 20
