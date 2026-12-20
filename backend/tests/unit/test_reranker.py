"""Cross-encoder reranking (Milestone 10, step 1), with a fake reranker: no model."""

from dataclasses import replace
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.retrieval.reranker import RERANKER_ALIASES, resolve_reranker_name
from app.retrieval.retriever import RetrievalSettings, retrieve
from tests.fakes import FakeReranker, InMemoryDocumentRepository, KeywordEmbedder
from tests.unit.test_retrieval import ready_document

EMBEDDER = KeywordEmbedder()
PASSAGES = [
    "Supervised learning trains models on labelled examples with known answers.",
    "Learning rate schedules change how fast models learn during training.",
    "Unsupervised learning finds structure in examples without labels.",
    "Learning curves plot training and validation loss over time.",
]
SETTINGS = RetrievalSettings(top_k=2, candidate_multiplier=2, rerank_candidates=4)


@pytest.fixture
def repo():
    return InMemoryDocumentRepository()


def search(repo, owner, doc_ids, question, settings=SETTINGS, reranker=None, **kwargs):
    return retrieve(
        repository=repo,
        embedder=EMBEDDER,
        owner_id=owner,
        document_ids=doc_ids,
        question=question,
        settings=settings,
        reranker=reranker,
        **kwargs,
    )


def texts(result):
    return [r.hit.text for r in result.results]


def test_without_a_reranker_results_and_trace_are_unchanged(repo):
    owner = uuid4()
    doc = ready_document(repo, owner, PASSAGES)
    result = search(repo, owner, [doc.id], "learning")
    assert result.trace.reranker is None and result.trace.reranked == 0
    assert "rerank" not in result.timings_ms
    assert all(c.rerank_rank is None and c.rerank_score is None for c in result.trace.candidates)


def test_the_reranker_reorders_the_candidates_before_the_top_k_cut(repo):
    owner = uuid4()
    doc = ready_document(repo, owner, PASSAGES)
    before = texts(search(repo, owner, [doc.id], "learning"))
    reranker = FakeReranker(preferred=("curves", "validation"))

    result = search(repo, owner, [doc.id], "learning", reranker=reranker)

    assert texts(result)[0] == PASSAGES[3]  # the reranker's favourite is now first
    assert PASSAGES[3] not in before or before[0] != PASSAGES[3]
    ((question, scored),) = reranker.calls
    assert question == "learning" and PASSAGES[3] in scored
    trace = result.trace
    assert trace.reranker == "fake-reranker" and trace.reranked == len(scored)
    first = next(c for c in trace.candidates if c.hit.text == PASSAGES[3])
    assert first.rerank_rank == 1 and first.rerank_score == 2.0 and first.selected
    assert "rerank" in result.timings_ms and trace.rerank_ms is not None


def test_only_the_best_candidates_are_rescored_and_never_fewer_than_k(repo):
    owner = uuid4()
    doc = ready_document(repo, owner, PASSAGES)
    reranker = FakeReranker(preferred=("curves",))
    settings = replace(SETTINGS, top_k=1, candidate_multiplier=4, rerank_candidates=2)

    result = search(repo, owner, [doc.id], "learning", settings, reranker)
    ((_, scored),) = reranker.calls
    assert len(scored) == 2  # 4 candidates, 2 re-scored
    unscored = [c for c in result.trace.candidates if c.rerank_rank is None]
    assert len(unscored) == len(result.trace.candidates) - 2

    reranker = FakeReranker()
    settings = replace(settings, top_k=3, rerank_candidates=1)
    search(repo, owner, [doc.id], "learning", settings, reranker)
    ((_, scored),) = reranker.calls
    assert len(scored) == 3  # at least top_k


def test_equal_scores_keep_the_merged_order(repo):
    owner = uuid4()
    doc = ready_document(repo, owner, PASSAGES)
    plain = search(repo, owner, [doc.id], "learning")
    tied = search(repo, owner, [doc.id], "learning", reranker=FakeReranker())  # all 0
    assert texts(tied) == texts(plain)


def test_truncated_pairs_are_reported_in_the_trace(repo):
    owner = uuid4()
    doc = ready_document(repo, owner, PASSAGES)
    result = search(repo, owner, [doc.id], "learning", reranker=FakeReranker(truncated=1))
    assert result.trace.rerank_truncated == 1


def test_reranker_names_and_settings():
    assert resolve_reranker_name("") == "" and resolve_reranker_name("none") == ""
    assert resolve_reranker_name("MiniLM") == RERANKER_ALIASES["minilm"]
    assert resolve_reranker_name("bge") == "BAAI/bge-reranker-base"
    assert resolve_reranker_name("org/other-model") == "org/other-model"
    base = {"database_url": "postgresql://u:p@127.0.0.1:5432/x"}
    assert Settings(**base).reranker_name == ""  # off by default
    on = Settings(**base, reranker_model="minilm", retrieval_rerank_candidates=30)
    assert on.reranker_name == "cross-encoder/ms-marco-MiniLM-L6-v2"
    assert on.retrieval.rerank_candidates == 30
