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
    # Small-to-big context (Milestone 10, step 3): after the passages are chosen, the
    # chunks just before and after the best `neighbour_passages` of them are added (in
    # reading order) while the context budget allows. 0 = off.
    neighbours: int = 0
    neighbour_passages: int = 2
    # Corrective search (Milestone 10, step 4): "partial" searches once more for what a
    # partial answer says is missing and answers once more; "all" also retries refusals
    # (measured 2026-12-21: no gain on refusals, +8.8 s each); "off".
    corrective: str = "off"
