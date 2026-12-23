from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import (
    get_document_repository,
    get_embedder,
    get_owner_id,
    get_picture_settings,
    get_storage,
)
from app.core.config import get_settings
from app.generation.llm_client import GenerationOptions
from app.generation.pictures import PictureDescriber
from app.main import app
from app.services.ingestion_service import PictureSettings
from tests.fakes import FakeEmbedder, FakeLLM, InMemoryDocumentRepository, InMemoryStorage
from tests.fixtures.pdf_factory import make_pdf

OWNER = uuid4()


@pytest.fixture
def ctx():
    repo, storage = InMemoryDocumentRepository(), InMemoryStorage()
    app.dependency_overrides[get_document_repository] = lambda: repo
    app.dependency_overrides[get_storage] = lambda: storage
    app.dependency_overrides[get_owner_id] = lambda: OWNER
    app.dependency_overrides[get_embedder] = lambda: FakeEmbedder()
    llm = FakeLLM(reply=lambda messages: f"Text in the picture: picture {len(llm.calls)}")
    describer = PictureDescriber(llm, GenerationOptions())
    app.dependency_overrides[get_picture_settings] = lambda: PictureSettings(describer=describer)
    # No lifespan: unit tests never open a database pool.
    client = TestClient(app)
    yield client, repo, storage
    app.dependency_overrides.clear()


def upload(client, data, name="report.pdf", content_type="application/pdf"):
    return client.post("/api/v1/documents", files={"file": (name, data, content_type)})


def test_upload_accepts_pdf_and_processes_it(ctx):
    client, repo, storage = ctx
    response = upload(client, make_pdf(["Hello Enoch, this is page one."]))

    assert response.status_code == 202
    body = response.json()
    assert body["filename"] == "report.pdf"
    assert body["status"] == "uploaded"
    # Internal details never leak through the API.
    assert not {"storage_key", "owner_id", "content_sha256"} & body.keys()

    # TestClient runs background tasks before returning.
    detail = client.get(f"/api/v1/documents/{body['id']}").json()
    assert detail["status"] == "ready"
    assert detail["page_count"] == 1
    assert detail["chunk_count"] == 1

    (key,) = storage.files
    assert key.startswith(f"{OWNER}/") and "report" not in key


def test_upload_accepts_a_presentation_and_processes_it_by_slide(ctx):
    from app.evaluation.synthetic_pptx import deck_pptx

    client, repo, storage = ctx
    response = upload(
        client,
        deck_pptx(),
        "season-plan.pptx",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    )
    assert response.status_code == 202
    doc = response.json()
    detail = client.get(f"/api/v1/documents/{doc['id']}").json()
    assert detail["status"] == "ready" and detail["page_count"] == 7
    (key,) = storage.files
    assert key.endswith(".pptx")
    pages = [p.page_number for p in repo.get_pages(OWNER, repo.list(OWNER)[0].id)]
    assert pages == [1, 2, 3, 5, 6, 7]  # slide 4 is hidden
    assert detail["chunk_count"] == 6  # one passage per visible slide


def test_slide_pictures_are_described_labelled_and_placed_on_their_slide(ctx):
    from app.evaluation.synthetic_pptx import results_deck_pptx
    from app.ingestion.pictures import PICTURE_LABEL

    client, repo, _ = ctx
    response = upload(
        client,
        results_deck_pptx(),
        "results.pptx",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    )
    detail = client.get(f"/api/v1/documents/{response.json()['id']}").json()
    assert detail["status"] == "ready" and detail["chunk_count"] == 7
    pages = {p.page_number: p.text for p in repo.get_pages(OWNER, repo.list(OWNER)[0].id)}
    # Two pictures are large enough (slide 6 chart, slide 7 poster); the logo is not.
    assert pages[6] == f"Lane bookings\n{PICTURE_LABEL} Text in the picture: picture 1"
    assert pages[7] == f"{PICTURE_LABEL} Text in the picture: picture 2"
    assert all(PICTURE_LABEL not in pages[n] for n in range(1, 6))


def test_duplicate_upload_is_rejected_with_existing_id(ctx):
    client, _, _ = ctx
    data = make_pdf(["Same content uploaded twice."])
    first = upload(client, data).json()

    second = upload(client, data)

    assert second.status_code == 409
    assert second.json()["error"]["code"] == "duplicate_document"
    assert second.json()["error"]["details"]["document_id"] == first["id"]


def test_failed_document_can_be_uploaded_again(ctx):
    client, _, storage = ctx
    data = make_pdf([""])  # textless -> fails during processing
    first = upload(client, data).json()
    assert client.get(f"/api/v1/documents/{first['id']}").json()["status"] == "failed"

    retry = upload(client, data)

    assert retry.status_code == 202
    assert len(storage.files) == 1  # the failed attempt's file was removed


def test_textless_pdf_reports_a_readable_reason(ctx):
    client, _, _ = ctx
    doc = upload(client, make_pdf([""])).json()

    detail = client.get(f"/api/v1/documents/{doc['id']}").json()

    assert detail["error_code"] == "no_extractable_text"
    assert "Scanned" in detail["error_message"]


@pytest.mark.parametrize(
    ("data", "name", "ctype", "status", "code"),
    [
        (b"<html></html>", "page.pdf", "application/pdf", 415, "unsupported_file_type"),
        (b"%PDF-1.4 x", "notes.txt", "text/plain", 415, "unsupported_file_type"),
        (b"%PDF-1.4 broken", "broken.pdf", "application/pdf", 422, "invalid_pdf"),
    ],
)
def test_upload_rejects_bad_files(ctx, data, name, ctype, status, code):
    client, _, storage = ctx
    response = upload(client, data, name, ctype)
    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert storage.files == {}  # nothing is stored for rejected uploads


def test_upload_over_limit_is_rejected_before_reading(ctx, monkeypatch):
    client, _, _ = ctx
    big = b"%PDF-" + b"0" * (get_settings().max_upload_bytes + 1024 * 1024)
    response = upload(client, big)
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "file_too_large"


def test_documents_of_other_owners_are_invisible(ctx):
    client, repo, _ = ctx
    other = repo.create(
        owner_id=uuid4(),
        filename="secret.pdf",
        storage_key=f"{uuid4()}/{uuid4()}.pdf",
        sha256="f" * 64,
        size_bytes=10,
        page_count=1,
    )

    assert client.get(f"/api/v1/documents/{other.id}").status_code == 404
    assert client.get("/api/v1/documents").json()["documents"] == []


def test_unknown_and_malformed_ids(ctx):
    client, _, _ = ctx
    assert client.get(f"/api/v1/documents/{uuid4()}").status_code == 404
    assert client.get("/api/v1/documents/not-a-uuid").status_code == 422


def test_upload_that_would_overfill_the_library_is_refused(ctx):
    client, repo, storage = ctx
    limit = get_settings().max_library_bytes
    repo.create(
        owner_id=OWNER,
        filename="big.pdf",
        storage_key=f"{OWNER}/{uuid4()}.pdf",
        sha256="9" * 64,
        size_bytes=limit - 100,
        page_count=1,
    )

    response = upload(client, make_pdf(["This file does not fit in the library."]))

    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "library_full"
    assert error["details"]["limit_bytes"] == limit
    assert "Delete a document" in error["message"]
    assert storage.files == {}  # nothing was written for the refused file
    assert len(repo.docs) == 1


def test_deleting_a_document_frees_library_space(ctx):
    client, repo, _ = ctx
    limit = get_settings().max_library_bytes
    big = repo.create(
        owner_id=OWNER,
        filename="big.pdf",
        storage_key=f"{OWNER}/{uuid4()}.pdf",
        sha256="9" * 64,
        size_bytes=limit,
        page_count=1,
    )
    data = make_pdf(["Room is made by deleting a document."])
    assert upload(client, data).status_code == 409

    repo.delete(OWNER, big.id)
    assert upload(client, data).status_code == 202


def test_the_original_file_opens_for_a_cited_page(ctx):
    client, repo, storage = ctx
    pdf = make_pdf(["Hello Enoch, this is page one."])
    doc = upload(client, pdf, "Q3 report é.pdf").json()
    response = client.get(f"/api/v1/documents/{doc['id']}/file")
    assert response.status_code == 200 and response.content == pdf
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"] == (
        "inline; filename*=UTF-8''Q3%20report%20%C3%A9.pdf"
    )
    assert response.headers["x-content-type-options"] == "nosniff"


def test_a_presentation_is_downloaded(ctx):
    from app.evaluation.synthetic_pptx import deck_pptx

    client, _, _ = ctx
    ctype = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    doc = upload(client, deck_pptx(), "plan.pptx", ctype).json()
    response = client.get(f"/api/v1/documents/{doc['id']}/file")
    assert response.status_code == 200 and response.headers["content-type"] == ctype
    assert response.headers["content-disposition"].startswith("attachment;")


def test_other_owners_files_and_missing_files_are_not_found(ctx):
    client, repo, storage = ctx
    other = repo.create(
        owner_id=uuid4(),
        filename="secret.pdf",
        storage_key=f"{uuid4()}/{uuid4()}.pdf",
        sha256="f" * 64,
        size_bytes=10,
        page_count=1,
    )
    assert client.get(f"/api/v1/documents/{other.id}/file").status_code == 404
    doc = upload(client, make_pdf(["Page one."])).json()
    storage.files.clear()  # the file is gone from storage
    assert client.get(f"/api/v1/documents/{doc['id']}/file").status_code == 404
