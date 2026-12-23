from datetime import datetime
from typing import Any
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Response, UploadFile, status
from pydantic import BaseModel

from app.api.dependencies import (
    LLM,
    AppSettings,
    Conversations,
    EmbedderDep,
    ModelCallLimit,
    OwnerId,
    Pictures,
    Repository,
    Storage,
    UploadLimit,
)
from app.core.errors import FileTooLargeError, LLMUnavailableAPIError, NotFoundError
from app.db.conversations import SummaryRecord
from app.generation.llm_client import LLMUnavailableError
from app.schemas.documents import DocumentList, DocumentOut
from app.services.document_service import delete_document, upload_document
from app.services.ingestion_service import process_document
from app.services.summary_service import summarize_document
from app.storage.base import StorageObjectNotFoundError, key_belongs_to, kind_of

router = APIRouter(prefix="/documents", tags=["documents"])


@router.post(
    "",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=DocumentOut,
    dependencies=[UploadLimit],
)
async def upload(
    file: UploadFile,
    background: BackgroundTasks,
    owner_id: OwnerId,
    repository: Repository,
    storage: Storage,
    embedder: EmbedderDep,
    pictures: Pictures,
    settings: AppSettings,
) -> DocumentOut:
    # Read at most one byte past the limit: enough to know it's too big
    # without holding an arbitrarily large file in memory.
    data = await file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise FileTooLargeError(max_mb=settings.max_upload_mb)

    document = upload_document(
        repository=repository,
        storage=storage,
        owner_id=owner_id,
        data=data,
        raw_filename=file.filename,
        content_type=file.content_type,
        max_bytes=settings.max_upload_bytes,
        max_pages=settings.max_pdf_pages,
        max_library_bytes=settings.max_library_bytes,
    )
    background.add_task(
        process_document,
        repository=repository,
        storage=storage,
        embedder=embedder,
        chunking=settings.chunking,
        owner_id=owner_id,
        document_id=document.id,
        pictures=pictures,
    )
    return DocumentOut.from_record(document)


@router.get("", response_model=DocumentList)
def list_documents(owner_id: OwnerId, repository: Repository) -> DocumentList:
    return DocumentList(documents=[DocumentOut.from_record(d) for d in repository.list(owner_id)])


@router.get("/{document_id}", response_model=DocumentOut)
def get_document(document_id: UUID, owner_id: OwnerId, repository: Repository) -> DocumentOut:
    document = repository.get(owner_id, document_id)
    if document is None:
        # Same answer whether it doesn't exist or belongs to someone else.
        raise NotFoundError()
    return DocumentOut.from_record(document)


_MEDIA_TYPES = {
    "pdf": "application/pdf",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}


@router.get("/{document_id}/file")
def get_file(
    document_id: UUID, owner_id: OwnerId, repository: Repository, storage: Storage
) -> Response:
    """The original file, to open a cited page: a PDF opens in the browser's viewer
    (``#page=N`` in the link), a presentation is downloaded (browsers can't show one)."""
    document = repository.get(owner_id, document_id)
    if document is None or not key_belongs_to(document.storage_key, owner_id):
        raise NotFoundError()
    try:
        data = storage.read(document.storage_key)
    except StorageObjectNotFoundError:
        raise NotFoundError() from None
    kind = kind_of(document.storage_key)
    disposition = "inline" if kind == "pdf" else "attachment"
    return Response(
        content=data,
        media_type=_MEDIA_TYPES[kind],
        headers={
            # The uploaded name, encoded (RFC 6266): never used as a path anywhere.
            "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(document.filename)}",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete(
    document_id: UUID, owner_id: OwnerId, repository: Repository, storage: Storage
) -> Response:
    """Deletes the PDF, its metadata, pages and chunks. Safe to retry."""
    delete_document(
        repository=repository, storage=storage, owner_id=owner_id, document_id=document_id
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


class SummaryOut(BaseModel):
    document_id: UUID
    summary: str
    citations: list[dict[str, Any]]
    model: str
    created_at: datetime
    # The summary was written from this many of the document's passages.
    passages_used: int
    passages_total: int


def _summary_out(record: SummaryRecord) -> SummaryOut:
    return SummaryOut(
        document_id=record.document_id,
        summary=record.summary,
        citations=record.citations,
        model=record.model,
        created_at=record.created_at,
        passages_used=record.passages_used,
        passages_total=record.passages_total,
    )


@router.get("/{document_id}/summary", response_model=SummaryOut)
def get_summary(
    document_id: UUID, owner_id: OwnerId, repository: Repository, conversations: Conversations
) -> SummaryOut:
    """The saved summary, or 404 if none has been created yet."""
    if repository.get(owner_id, document_id) is None:
        raise NotFoundError("Document not found.")
    record = conversations.get_summary(owner_id, document_id)
    if record is None:
        raise NotFoundError("No summary yet.")
    return _summary_out(record)


@router.post("/{document_id}/summary", response_model=SummaryOut, dependencies=[ModelCallLimit])
def create_summary(
    document_id: UUID,
    owner_id: OwnerId,
    repository: Repository,
    conversations: Conversations,
    embedder: EmbedderDep,
    llm: LLM,
    settings: AppSettings,
) -> SummaryOut:
    """Write (or rewrite) the document's summary with the language model, then save it."""
    try:
        record = summarize_document(
            documents=repository,
            conversations=conversations,
            embedder=embedder,
            llm=llm,
            owner_id=owner_id,
            document_id=document_id,
            options=settings.generation,
        )
    except LLMUnavailableError as exc:
        raise LLMUnavailableAPIError(str(exc)) from exc
    return _summary_out(record)
