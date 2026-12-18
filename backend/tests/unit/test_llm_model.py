"""End-to-end with the real Ollama model and embedder.
Run with ENOCH_RUN_LLM_TESTS=1 (make test-llm); needs Ollama + qwen3.5:9b (or OLLAMA_MODEL)."""

import os
from uuid import uuid4

import httpx2
import pytest

from app.generation.llm_client import GenerationOptions, OllamaClient
from app.ingestion.chunker import Chunk
from app.ingestion.embedder import SentenceTransformerEmbedder
from app.retrieval.retriever import RetrievalSettings
from app.services.chat_service import answer_question
from tests.fakes import InMemoryDocumentRepository

pytestmark = [
    pytest.mark.llm,
    pytest.mark.skipif(
        os.environ.get("ENOCH_RUN_LLM_TESTS") != "1",
        reason="set ENOCH_RUN_LLM_TESTS=1 to call the real Ollama model",
    ),
]

PASSAGES = [
    "The Enoch Research Grant is awarded every March to two students in the robotics lab.",
    "Applications for the grant must include a two-page project proposal and a budget.",
    "The robotics lab is located on the third floor of the Turing building.",
]


def require_ollama(base_url: str, model: str) -> None:
    """Fail with one actionable line instead of a long connection traceback."""
    try:
        tags = httpx2.get(f"{base_url}/api/tags", timeout=3).json()
    except httpx2.HTTPError:
        pytest.fail(
            f"Ollama is not reachable at {base_url}. Start it with "
            "`brew services restart ollama` (or open Ollama.app), then retry.",
            pytrace=False,
        )
    if model not in {m.get("name") for m in tags.get("models", [])}:
        pytest.fail(f"Model {model} is not pulled. Run `ollama pull {model}`.", pytrace=False)


@pytest.fixture(scope="module")
def setup():
    # Not OLLAMA_BASE_URL: conftest points that at a closed port for unit tests.
    base_url = os.environ["ENOCH_REAL_OLLAMA_BASE_URL"]
    model = os.environ.get("OLLAMA_MODEL", "qwen3.5:9b")
    require_ollama(base_url, model)
    embedder = SentenceTransformerEmbedder("BAAI/bge-small-en-v1.5")
    llm = OllamaClient(base_url, model)
    repo, owner = InMemoryDocumentRepository(), uuid4()
    doc = repo.create(
        owner_id=owner,
        filename="grant.pdf",
        storage_key=f"{owner}/{uuid4()}.pdf",
        sha256="0" * 64,
        size_bytes=1,
        page_count=3,
    )
    repo.mark_ready(
        owner,
        doc.id,
        pages=[],
        chunks=[Chunk(i, t, [i + 1], 20) for i, t in enumerate(PASSAGES)],
        embeddings=embedder.embed_documents(PASSAGES),
        embedding_model=embedder.model_name,
        title=None,
        author=None,
    )
    return embedder, llm, repo, owner, doc.id


def ask(setup, question):
    embedder, llm, repo, owner, doc_id = setup
    return answer_question(
        repository=repo,
        embedder=embedder,
        llm=llm,
        owner_id=owner,
        document_ids=[doc_id],
        question=question,
        retrieval_settings=RetrievalSettings(top_k=3),
        # qwen3.5 thinks by default (turned off); qwen3:4b-instruct has no thinking.
        options=GenerationOptions(think=None if llm.model_name == "qwen3:4b-instruct" else False),
    )


def test_answerable_question_is_answered_with_the_right_citation(setup):
    result = ask(setup, "When is the Enoch Research Grant awarded?")
    assert not result.abstained, result.abstention_reason
    assert "march" in result.answer.lower()
    assert any("every March" in c.hit.text for c in result.citations)


def test_unanswerable_question_abstains(setup):
    result = ask(setup, "How much money does the grant winner receive?")
    assert result.abstained
