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
