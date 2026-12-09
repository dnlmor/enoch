from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Response, UploadFile, status

from app.api.dependencies import AppSettings, EmbedderDep, OwnerId, Repository, Storage
from app.core.errors import FileTooLargeError, NotFoundError
from app.schemas.documents import DocumentList, DocumentOut
from app.services.document_service import delete_document, upload_document
from app.services.ingestion_service import process_document

router = APIRouter(prefix="/documents", tags=["documents"])


@router.post("", status_code=status.HTTP_202_ACCEPTED, response_model=DocumentOut)
async def upload(
    file: UploadFile,
    background: BackgroundTasks,
    owner_id: OwnerId,
    repository: Repository,
    storage: Storage,
    embedder: EmbedderDep,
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


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete(
    document_id: UUID, owner_id: OwnerId, repository: Repository, storage: Storage
) -> Response:
    """Deletes the PDF, its metadata, pages and chunks. Safe to retry."""
    delete_document(
        repository=repository, storage=storage, owner_id=owner_id, document_id=document_id
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
