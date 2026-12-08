from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import (
    get_document_repository,
    get_embedder,
    get_owner_id,
    get_storage,
)
from app.main import app
from tests.fakes import FailingDeleteStorage, InMemoryDocumentRepository, KeywordEmbedder
from tests.fixtures.pdf_factory import make_pdf

OWNER = uuid4()


@pytest.fixture
def ctx():
    repo, storage = InMemoryDocumentRepository(), FailingDeleteStorage()
    storage.fail_deletes = False
    app.dependency_overrides[get_document_repository] = lambda: repo
    app.dependency_overrides[get_storage] = lambda: storage
    app.dependency_overrides[get_owner_id] = lambda: OWNER
    app.dependency_overrides[get_embedder] = lambda: KeywordEmbedder()
    yield TestClient(app), repo, storage
    app.dependency_overrides.clear()


def upload(client, pages):
    response = client.post(
        "/api/v1/documents", files={"file": ("doc.pdf", make_pdf(pages), "application/pdf")}
    )
    assert response.status_code == 202
    return response.json()["id"]


def search(client, question, ids, **extra):
    return client.post("/api/v1/search", json={"question": question, "document_ids": ids, **extra})


def test_search_returns_ranked_chunks_with_debug_metadata(ctx):
    client, _, _ = ctx
    doc_id = upload(client, ["Photosynthesis converts sunlight into chemical energy in plants."])

    body = search(client, "How do plants use sunlight?", [doc_id]).json()

    assert body["results"][0]["rank"] == 1
    assert "Photosynthesis" in body["results"][0]["content"]
    assert body["results"][0]["page_numbers"] == [1]
    assert {"embedding_model", "candidates_considered", "duration_ms", "timings_ms"} <= set(body)
    assert body["returned"] == len(body["results"])


def test_search_with_empty_selection_returns_a_clear_error(ctx):
    client, _, _ = ctx
    upload(client, ["Some searchable content for the owner."])
    response = search(client, "anything", [])
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "no_documents_selected"


def test_search_rejects_documents_of_other_owners(ctx):
    client, repo, _ = ctx
    foreign = repo.create(
        owner_id=uuid4(),
        filename="secret.pdf",
        storage_key=f"{uuid4()}/{uuid4()}.pdf",
        sha256="f" * 64,
        size_bytes=1,
        page_count=1,
    )
    response = search(client, "secret", [str(foreign.id)])
    assert response.status_code == 404


def test_blank_question_uses_the_standard_error_shape(ctx):
    client, _, _ = ctx
    response = search(client, "   ", [str(uuid4())])
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_owner_id_in_the_request_body_is_ignored(ctx):
    client, repo, _ = ctx
    foreign = repo.create(
        owner_id=uuid4(),
        filename="secret.pdf",
        storage_key=f"{uuid4()}/{uuid4()}.pdf",
        sha256="e" * 64,
        size_bytes=1,
        page_count=1,
    )
    response = client.post(
        "/api/v1/search",
        json={
            "question": "x",
            "document_ids": [str(foreign.id)],
            "owner_id": str(foreign.owner_id),
        },
    )
    assert response.status_code == 404


def test_delete_removes_file_and_all_records(ctx):
    client, repo, storage = ctx
    doc_id = upload(client, ["Text that will be deleted together with its chunks."])
    assert storage.files and repo.get_chunks(OWNER, repo.list(OWNER)[0].id)

    response = client.delete(f"/api/v1/documents/{doc_id}")

    assert response.status_code == 204
    assert storage.files == {}
    assert repo.list(OWNER) == [] and repo.chunks == {} and repo.pages == {}
    assert client.get(f"/api/v1/documents/{doc_id}").status_code == 404
    assert client.delete(f"/api/v1/documents/{doc_id}").status_code == 404


def test_delete_of_another_owners_document_changes_nothing(ctx):
    client, repo, storage = ctx
    key = f"{(other := uuid4())}/{uuid4()}.pdf"
    storage.save(key, b"%PDF-")
    foreign = repo.create(
        owner_id=other,
        filename="x.pdf",
        storage_key=key,
        sha256="d" * 64,
        size_bytes=1,
        page_count=1,
    )

    assert client.delete(f"/api/v1/documents/{foreign.id}").status_code == 404
    assert repo.get(other, foreign.id) is not None and storage.exists(key)


def test_failed_file_deletion_keeps_everything_and_can_be_retried(ctx):
    client, repo, storage = ctx
    doc_id = upload(client, ["Content of a document whose file cannot be deleted yet."])
    storage.fail_deletes = True

    failed = client.delete(f"/api/v1/documents/{doc_id}")

    assert failed.status_code == 503
    assert failed.json()["error"]["code"] == "storage_unavailable"
    assert client.get(f"/api/v1/documents/{doc_id}").status_code == 200
    assert len(storage.files) == 1

    storage.fail_deletes = False
    assert client.delete(f"/api/v1/documents/{doc_id}").status_code == 204
    assert storage.files == {} and repo.list(OWNER) == []
