from dataclasses import replace
from uuid import uuid4

import pytest

from app.core.errors import DocumentNotReadyError, NoDocumentsSelectedError, NotFoundError
from app.db.documents import ChunkHit
from app.ingestion.chunker import Chunk
from app.ingestion.pdf_parser import PageText
from app.retrieval.retriever import (
    RetrievalSettings,
    name_words,
    reciprocal_rank_fusion,
    remove_redundant,
    retrieve,
)
from tests.fakes import InMemoryDocumentRepository, KeywordEmbedder

SETTINGS = RetrievalSettings(top_k=3, candidate_multiplier=4, overlap_threshold=0.5)
EMBEDDER = KeywordEmbedder()

PASSAGES = [
    "Supervised learning trains models on labelled examples with known answers.",
    "Photosynthesis converts sunlight into chemical energy inside plant leaves.",
    "The invoice payment deadline is thirty days after delivery of goods.",
    "Gradient descent minimises the loss function by following negative gradients.",
]


def ready_document(repo, owner, passages=PASSAGES, filename="notes.pdf"):
    doc = repo.create(
        owner_id=owner,
        filename=filename,
        storage_key=f"{owner}/{uuid4()}.pdf",
        sha256=uuid4().hex * 2,
        size_bytes=1,
        page_count=len(passages),
    )
    chunks = [Chunk(i, text, [i + 1], len(text.split())) for i, text in enumerate(passages)]
    repo.mark_ready(
        owner,
        doc.id,
        pages=[PageText(i + 1, t) for i, t in enumerate(passages)],
        chunks=chunks,
        embeddings=EMBEDDER.embed_documents(passages),
        embedding_model=EMBEDDER.model_name,
        title=None,
        author=None,
    )
    return doc


def search(repo, owner, doc_ids, question, settings=SETTINGS):
    return retrieve(
        repository=repo,
        embedder=EMBEDDER,
        owner_id=owner,
        document_ids=doc_ids,
        question=question,
        settings=settings,
    )


@pytest.fixture
def repo():
    return InMemoryDocumentRepository()


def test_relevant_chunk_ranks_first_with_page_and_metadata(repo):
    owner = uuid4()
    doc = ready_document(repo, owner)

    result = search(repo, owner, [doc.id], "How does photosynthesis turn sunlight into energy?")

    top = result.results[0]
    assert top.rank == 1
    assert "Photosynthesis" in top.hit.text
    assert top.hit.page_numbers == [2]
    assert top.hit.filename == "notes.pdf"
    assert 0 <= top.hit.distance < 1 and top.similarity == pytest.approx(1 - top.hit.distance)
    assert [r.rank for r in result.results] == [1, 2, 3]
    assert result.embedding_model == "keyword-embedder"
    assert result.candidates_considered == 4


def test_empty_selection_is_rejected_not_treated_as_everything(repo):
    owner = uuid4()
    ready_document(repo, owner)
    with pytest.raises(NoDocumentsSelectedError):
        search(repo, owner, [], "photosynthesis")


def test_documents_of_another_owner_are_rejected(repo):
    owner, intruder = uuid4(), uuid4()
    doc = ready_document(repo, owner)
    with pytest.raises(NotFoundError):
        search(repo, intruder, [doc.id], "photosynthesis")


def test_mixing_own_and_foreign_documents_is_rejected(repo):
    owner = uuid4()
    mine = ready_document(repo, owner)
    theirs = ready_document(repo, uuid4())
    with pytest.raises(NotFoundError):
        search(repo, owner, [mine.id, theirs.id], "photosynthesis")


def test_unselected_documents_never_appear(repo):
    owner = uuid4()
    selected = ready_document(repo, owner, PASSAGES[:2], "a.pdf")
    ready_document(repo, owner, PASSAGES[2:], "b.pdf")

    result = search(repo, owner, [selected.id], "invoice payment deadline")

    assert {r.hit.document_id for r in result.results} == {selected.id}


def test_documents_still_processing_cannot_be_searched(repo):
    owner = uuid4()
    doc = repo.create(
        owner_id=owner,
        filename="x.pdf",
        storage_key=f"{owner}/{uuid4()}.pdf",
        sha256="1" * 64,
        size_bytes=1,
        page_count=1,
    )
    with pytest.raises(DocumentNotReadyError):
        search(repo, owner, [doc.id], "anything")


def test_distance_cut_off_can_return_no_results(repo):
    owner = uuid4()
    doc = ready_document(repo, owner)
    strict = RetrievalSettings(top_k=3, max_distance=0.05)

    result = search(repo, owner, [doc.id], "medieval castle architecture", strict)

    assert result.results == []
    assert result.removed_by_distance == result.candidates_considered == 4


def test_query_embedding_has_model_dimension(repo):
    assert len(EMBEDDER.embed_query("question")) == 384


def test_duplicate_selection_ids_are_searched_once(repo):
    owner = uuid4()
    doc = ready_document(repo, owner)
    result = search(repo, owner, [doc.id, doc.id], "photosynthesis sunlight")
    assert len({r.hit.text for r in result.results}) == len(result.results)


# --- overlap removal ------------------------------------------------------------

DOC_A, DOC_B = uuid4(), uuid4()


def hit(text, doc=DOC_A, distance=0.1, pages=(1,)):
    return ChunkHit(uuid4(), doc, "f.pdf", 0, list(pages), text, distance)


BASE = " ".join(f"word{i}" for i in range(100))


def test_highly_redundant_same_document_chunk_is_removed_and_slot_refilled():
    near_copy = BASE + " extra tail words here"
    other = "completely different content about another topic entirely here"
    hits = [hit(BASE, distance=0.1), hit(near_copy, distance=0.2), hit(other, distance=0.3)]

    kept, removed = remove_redundant(hits, limit=2, threshold=0.5)

    assert [h.text for h in kept] == [BASE, other]  # refilled from a lower rank
    assert removed == 1


def test_normal_neighbour_overlap_is_kept():
    words = BASE.split()
    first = " ".join(words[:80])
    second = " ".join(words[65:])  # ~15 shared words, like a 60-token chunk overlap
    kept, removed = remove_redundant([hit(first), hit(second, distance=0.2)], 5, 0.5)
    assert len(kept) == 2 and removed == 0


def test_same_text_in_different_documents_is_kept():
    kept, removed = remove_redundant([hit(BASE, DOC_A), hit(BASE, DOC_B, 0.2)], 5, 0.5)
    assert len(kept) == 2 and removed == 0


def test_sharing_a_page_is_not_redundancy():
    a = hit("Definitions of supervised learning and labelled data.", pages=(4,))
    b = hit("A worked example computing gradient descent updates.", distance=0.2, pages=(4,))
    kept, _ = remove_redundant([a, b], 5, 0.5)
    assert len(kept) == 2


def test_reciprocal_rank_fusion_rewards_agreement():
    def hit(i):
        return ChunkHit(uuid4(), uuid4(), "f.pdf", i, [1], f"text {i}", 0.1 * i)

    a, b, c = hit(1), hit(2), hit(3)
    fused = reciprocal_rank_fusion([[a, b, c], [c, b]], k=60)
    # b and c appear in both lists and beat a (one list only, even at rank 1).
    # c (ranks 3 and 1) edges out b (2 and 2): 1/63 + 1/61 > 2/62.
    assert [h.chunk_id for h in fused] == [c.chunk_id, b.chunk_id, a.chunk_id]


CODES = [
    "GOVERN 2.1: roles and responsibilities are documented for teams.",
    "GOVERN 2.2: personnel receive training for their duties.",
    "GOVERN 2.3: executive leadership takes responsibility for decisions.",
    "Each subcategory of the govern function is described in a table.",
    "A subcategory groups related outcomes within the govern function.",
]


def test_hybrid_search_lifts_an_exact_code_match(repo):
    owner = uuid4()
    doc = ready_document(repo, owner, CODES)
    question = "What does subcategory GOVERN 2.3 state?"
    settings = RetrievalSettings(top_k=5, candidate_multiplier=2)

    def rank_of_code(result):
        texts = [r.hit.text for r in result.results]
        return texts.index(CODES[2]) + 1

    vector_only = search(repo, owner, [doc.id], question, settings)
    hybrid = search(repo, owner, [doc.id], question, replace(settings, hybrid=True))

    assert rank_of_code(hybrid) < rank_of_code(vector_only)
    assert "keyword_search" in hybrid.timings_ms
    assert "keyword_search" not in vector_only.timings_ms


def test_hybrid_search_stays_within_owner_and_selection(repo):
    owner, other = uuid4(), uuid4()
    mine = ready_document(repo, owner, CODES[:2])
    ready_document(repo, other, CODES[2:])
    hybrid = RetrievalSettings(top_k=5, hybrid=True)
    result = search(repo, owner, [mine.id], "GOVERN 2.3 executive leadership", hybrid)
    assert {r.hit.document_id for r in result.results} == {mine.id}


def test_name_words_keep_distinctive_filename_words():
    assert name_words("ragas-2309.15217v2.pdf") == {"ragas"}
    assert name_words("nist-ai-rmf-1.0.pdf") == {"nist", "rmf"}
    assert name_words("mkt512-lecture4-consumer-behaviour.pdf") == {
        "mkt",
        "lecture",
        "consumer",
        "behaviour",
    }
    assert name_words("final report (copy).pdf") == set()


RAGAS = [
    "Ragas measures faithfulness of an answer to its retrieved context.",
    "Ragas faithfulness counts statements supported by the context.",
    "Ragas answer relevance compares generated questions with the original question.",
    "Ragas context relevance extracts sentences from the context.",
]
NIST = ["Valid and reliable is a necessary condition of trustworthiness."]


def test_a_document_named_in_the_question_gets_a_passage(repo):
    owner = uuid4()
    ragas = ready_document(repo, owner, RAGAS, filename="ragas-2309.15217v2.pdf")
    nist = ready_document(repo, owner, NIST, filename="nist-ai-rmf-1.0.pdf")
    question = "What does Ragas call faithfulness, and what does NIST name first?"
    settings = RetrievalSettings(top_k=3, candidate_multiplier=1)

    result = search(repo, owner, [ragas.id, nist.id], question, settings)

    docs = [r.hit.document_id for r in result.results]
    assert nist.id in docs and len(docs) == 3
    assert docs[:2] == [ragas.id, ragas.id]  # the best Ragas passages stay first


def test_questions_naming_no_document_are_unchanged(repo):
    owner = uuid4()
    ragas = ready_document(repo, owner, RAGAS, filename="ragas-2309.15217v2.pdf")
    nist = ready_document(repo, owner, NIST, filename="nist-ai-rmf-1.0.pdf")
    settings = RetrievalSettings(top_k=3, candidate_multiplier=1)
    result = search(repo, owner, [ragas.id, nist.id], "How is faithfulness measured?", settings)
    assert {r.hit.document_id for r in result.results} == {ragas.id}


def test_cover_every_document_gives_each_selected_document_a_passage(repo):
    # 8c: "What do these documents say about X?" names no document, but each one
    # should be heard; without the option one document fills the whole top k.
    owner = uuid4()
    ragas = ready_document(repo, owner, RAGAS, filename="ragas-2309.15217v2.pdf")
    nist = ready_document(repo, owner, NIST, filename="nist-ai-rmf-1.0.pdf")
    settings = RetrievalSettings(top_k=3, candidate_multiplier=1)
    question = "How is faithfulness measured?"
    result = retrieve(
        repository=repo,
        embedder=EMBEDDER,
        owner_id=owner,
        document_ids=[ragas.id, nist.id],
        question=question,
        settings=settings,
        cover_every_document=True,
    )
    docs = [r.hit.document_id for r in result.results]
    assert nist.id in docs and len(docs) == 3
    assert docs[0] == ragas.id  # the best passage overall stays first


def test_cover_every_document_shares_the_passages_fairly(repo):
    # md-03: with one long and one short document, the long one took 4 of 5 slots.
    owner = uuid4()
    long_doc = ready_document(repo, owner, RAGAS, filename="ragas-2309.15217v2.pdf")
    other = ready_document(
        repo,
        owner,
        [
            "Faithfulness of answers is measured with tests in the framework.",
            "The framework measures faithfulness and reliability over time.",
        ],
        filename="nist-ai-rmf-1.0.pdf",
    )
    settings = RetrievalSettings(top_k=4, candidate_multiplier=4)
    result = retrieve(
        repository=repo,
        embedder=EMBEDDER,
        owner_id=owner,
        document_ids=[long_doc.id, other.id],
        question="How is faithfulness measured?",
        settings=settings,
        cover_every_document=True,
    )
    docs = [r.hit.document_id for r in result.results]
    assert docs.count(long_doc.id) == 2 and docs.count(other.id) == 2
    assert docs[0] == docs[2] and docs[1] == docs[3]  # they take turns


def test_the_trace_shows_each_search_rank_and_why_a_passage_was_chosen(repo):
    # Feature 7 ("How Enoch found this answer"): ranks from both searches, the fused
    # score, and the reason each returned passage is there.
    owner = uuid4()
    ragas = ready_document(repo, owner, RAGAS, filename="ragas-2309.15217v2.pdf")
    nist = ready_document(repo, owner, NIST, filename="nist-ai-rmf-1.0.pdf")
    question = "What does Ragas call faithfulness, and what does NIST name first?"
    settings = RetrievalSettings(top_k=3, candidate_multiplier=1)

    result = search(repo, owner, [ragas.id, nist.id], question, settings)
    trace = result.trace

    assert not trace.hybrid and trace.documents_searched == 2 and trace.top_k == 3
    selected = [c for c in trace.candidates if c.selected]
    assert {c.hit.chunk_id for c in selected} == {r.hit.chunk_id for r in result.results}
    reasons = {c.hit.document_id: c.reason for c in selected}
    assert reasons[nist.id] == "named_document" and reasons[ragas.id] == "ranked"
    assert all(c.reason is None for c in trace.candidates if not c.selected)
    assert all(c.keyword_rank is None and c.fused_score is None for c in trace.candidates)

    hybrid = search(repo, owner, [ragas.id], question, replace(settings, hybrid=True)).trace
    first = next(c for c in hybrid.candidates if c.vector_rank == 1)
    assert hybrid.hybrid and first.fused_score is not None and first.fused_score > 0


def test_fusion_ties_are_broken_by_file_and_position_not_by_random_ids():
    from app.db.documents import ChunkHit
    from app.retrieval.retriever import reciprocal_rank_fusion

    def hit(index):
        return ChunkHit(uuid4(), uuid4(), "r.pdf", index, [index + 1], f"t{index}", 0.3)

    a, b = hit(1), hit(2)
    # Each found by one search at rank 1: equal scores and equal distances.
    for _ in range(5):
        assert [h.chunk_index for h in reciprocal_rank_fusion([[b], [a]])] == [1, 2]
