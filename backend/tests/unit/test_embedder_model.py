"""Loads the real bge-small model. Run with ENOCH_RUN_MODEL_TESTS=1 (make test-model)."""

import math
import os

import pytest

from app.ingestion.chunker import ChunkingConfig, chunk_pages
from app.ingestion.embedder import SentenceTransformerEmbedder
from app.ingestion.pdf_parser import PageText

pytestmark = [
    pytest.mark.model,
    pytest.mark.skipif(
        os.environ.get("ENOCH_RUN_MODEL_TESTS") != "1",
        reason="set ENOCH_RUN_MODEL_TESTS=1 to load the real embedding model",
    ),
]


@pytest.fixture(scope="module")
def embedder():
    return SentenceTransformerEmbedder("BAAI/bge-small-en-v1.5")


def test_vectors_are_384_dimensional_and_normalised(embedder):
    (vector,) = embedder.embed_documents(["Enoch answers questions about documents."])
    assert len(vector) == 384
    assert math.isclose(math.sqrt(sum(v * v for v in vector)), 1.0, abs_tol=1e-4)


def test_query_is_closest_to_the_relevant_passage(embedder):
    passages = [
        "The invoice is due within thirty days of delivery.",
        "Photosynthesis converts light energy into chemical energy in plants.",
    ]
    p_vectors = embedder.embed_documents(passages)
    q = embedder.embed_query("How do plants turn sunlight into energy?")
    scores = [sum(a * b for a, b in zip(q, p, strict=True)) for p in p_vectors]
    assert scores[1] > scores[0]


def test_real_tokenizer_chunks_never_exceed_the_model_limit(embedder):
    text = " ".join(f"Sentence number {i} talks about retrieval and grounding." for i in range(400))
    chunks = chunk_pages([PageText(1, text)], embedder.count_tokens, ChunkingConfig())
    assert len(chunks) > 3
    assert all(c.token_count <= 510 for c in chunks)


def test_retrieval_ranks_the_relevant_passage_first(embedder):
    from uuid import uuid4

    from app.ingestion.chunker import Chunk
    from app.retrieval.retriever import RetrievalSettings, retrieve
    from tests.fakes import InMemoryDocumentRepository

    passages = {
        "supervised": "Supervised learning fits a model to labelled examples, "
        "where each input comes with the correct output.",
        "photosynthesis": "Photosynthesis lets plants convert light energy, water and carbon "
        "dioxide into glucose and oxygen.",
        "invoice": "Invoices must be paid within thirty days of the delivery date, "
        "otherwise late fees apply.",
        "gradient": "Gradient descent updates parameters step by step in the direction "
        "that most reduces the loss.",
    }
    questions = {
        "What is supervised learning?": "supervised",
        "How do plants make glucose?": "photosynthesis",
        "When is payment due?": "invoice",
        "How are model parameters optimised?": "gradient",
    }
    repo, owner = InMemoryDocumentRepository(), uuid4()
    doc = repo.create(
        owner_id=owner,
        filename="fixture.pdf",
        storage_key=f"{owner}/{uuid4()}.pdf",
        sha256="0" * 64,
        size_bytes=1,
        page_count=4,
    )
    texts = list(passages.values())
    repo.mark_ready(
        owner,
        doc.id,
        pages=[],
        chunks=[Chunk(i, t, [i + 1], 1) for i, t in enumerate(texts)],
        embeddings=embedder.embed_documents(texts),
        embedding_model=embedder.model_name,
        title=None,
        author=None,
    )

    for question, expected in questions.items():
        result = retrieve(
            repository=repo,
            embedder=embedder,
            owner_id=owner,
            document_ids=[doc.id],
            question=question,
            settings=RetrievalSettings(top_k=3),
        )
        assert result.results[0].hit.text == passages[expected], question
