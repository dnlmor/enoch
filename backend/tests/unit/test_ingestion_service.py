from uuid import uuid4

import pytest

from app.ingestion.chunker import ChunkingConfig
from app.services.ingestion_service import process_document
from app.storage.base import new_storage_key
from tests.fakes import FakeEmbedder, InMemoryDocumentRepository, InMemoryStorage
from tests.fixtures.pdf_factory import make_pdf


@pytest.fixture
def env():
    return InMemoryDocumentRepository(), InMemoryStorage(), uuid4()


def add_document(repo, storage, owner, data):
    key = new_storage_key(owner)
    storage.save(key, data)
    return repo.create(
        owner_id=owner,
        filename="d.pdf",
        storage_key=key,
        sha256="0" * 64,
        size_bytes=len(data),
        page_count=1,
    )


CHUNKING = ChunkingConfig(target_tokens=20, overlap_tokens=5, max_tokens=30, min_tokens=3)


def run(repo, storage, owner, doc, embedder=None):
    process_document(
        repository=repo,
        storage=storage,
        embedder=embedder or FakeEmbedder(),
        chunking=CHUNKING,
        owner_id=owner,
        document_id=doc.id,
    )
    return repo.get(owner, doc.id)


def test_text_pdf_becomes_ready_with_page_text(env):
    repo, storage, owner = env
    doc = add_document(repo, storage, owner, make_pdf(["First page text", "Second page text"]))

    result = run(repo, storage, owner, doc)

    assert result.status == "ready"
    pages = repo.get_pages(owner, doc.id)
    assert [p.page_number for p in pages] == [1, 2]
    assert pages[1].text == "Second page text"


def test_textless_pdf_fails_with_clear_code(env):
    repo, storage, owner = env
    doc = add_document(repo, storage, owner, make_pdf(["", ""]))

    result = run(repo, storage, owner, doc)

    assert (result.status, result.error_code) == ("failed", "no_extractable_text")
    assert repo.get_pages(owner, doc.id) == []


def test_corrupt_file_fails_as_invalid_pdf(env):
    repo, storage, owner = env
    doc = add_document(repo, storage, owner, b"%PDF-1.4 garbage")

    result = run(repo, storage, owner, doc)

    assert (result.status, result.error_code) == ("failed", "invalid_pdf")


def test_missing_file_fails_as_file_missing(env):
    repo, storage, owner = env
    doc = add_document(repo, storage, owner, make_pdf(["text here please"]))
    storage.delete(doc.storage_key)

    result = run(repo, storage, owner, doc)

    assert (result.status, result.error_code) == ("failed", "file_missing")


def test_another_owner_cannot_trigger_processing(env):
    repo, storage, owner = env
    doc = add_document(repo, storage, owner, make_pdf(["text here please"]))

    process_document(
        repository=repo,
        storage=storage,
        embedder=FakeEmbedder(),
        chunking=CHUNKING,
        owner_id=uuid4(),
        document_id=doc.id,
    )

    assert repo.get(owner, doc.id).status == "uploaded"


def test_ready_document_has_embedded_chunks_with_pages(env):
    repo, storage, owner = env
    page_one = "Enoch reads documents. " * 6
    page_two = "It answers with citations. " * 6
    doc = add_document(repo, storage, owner, make_pdf([page_one, page_two]))

    result = run(repo, storage, owner, doc)

    chunks = repo.get_chunks(owner, doc.id)
    assert result.chunk_count == len(chunks) >= 2
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))
    assert {p for c in chunks for p in c.page_numbers} == {1, 2}
    assert all(c.token_count <= CHUNKING.max_tokens for c in chunks)
    assert all(len(v) == 384 for v in repo.embeddings[doc.id])


def test_embedding_failure_fails_the_document(env):
    repo, storage, owner = env
    doc = add_document(repo, storage, owner, make_pdf(["Some readable text for the test."]))

    result = run(repo, storage, owner, doc, embedder=FakeEmbedder(fail=True))

    assert (result.status, result.error_code) == ("failed", "embedding_error")
    assert repo.get_chunks(owner, doc.id) == []
