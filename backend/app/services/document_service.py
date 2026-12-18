"""Upload use case: validate -> deduplicate -> store original -> record metadata."""

import logging
from uuid import UUID

from app.core.errors import (
    DuplicateDocumentError,
    LibraryFullError,
    NotFoundError,
    StorageDeletionError,
)
from app.db.documents import DocumentRecord, DocumentRepository
from app.ingestion.validation import sanitize_filename, validate_upload
from app.storage.base import FileStorage, key_belongs_to, new_storage_key

logger = logging.getLogger(__name__)


def upload_document(
    *,
    repository: DocumentRepository,
    storage: FileStorage,
    owner_id: UUID,
    data: bytes,
    raw_filename: str | None,
    content_type: str | None,
    max_bytes: int,
    max_pages: int,
    max_library_bytes: int | None = None,
) -> DocumentRecord:
    filename = sanitize_filename(raw_filename)
    validated = validate_upload(
        data,
        filename=filename,
        content_type=content_type,
        max_bytes=max_bytes,
        max_pages=max_pages,
    )

    existing = repository.get_by_hash(owner_id, validated.sha256)
    if existing is not None:
        if existing.status != "failed":
            raise DuplicateDocumentError(document_id=str(existing.id))
        # A previous attempt failed: replace it so the user can try again.
        repository.delete(owner_id, existing.id)
        storage.delete(existing.storage_key)

    # Cheap early check so a file that cannot fit is never written to storage.
    # The authoritative, race-free check happens inside repository.create.
    if max_library_bytes is not None:
        used = repository.library_size(owner_id)
        if used + validated.size_bytes > max_library_bytes:
            raise LibraryFullError(
                used_bytes=used, file_bytes=validated.size_bytes, limit_bytes=max_library_bytes
            )

    key = new_storage_key(owner_id, validated.kind)
    storage.save(key, data)
    try:
        document = repository.create(
            owner_id=owner_id,
            filename=filename,
            storage_key=key,
            sha256=validated.sha256,
            size_bytes=validated.size_bytes,
            page_count=validated.page_count,
            max_library_bytes=max_library_bytes,
        )
    except Exception:
        storage.delete(key)  # never leave an orphaned file behind
        raise

    logger.info("Document %s uploaded (%d pages)", document.id, validated.page_count)
    return document


def delete_document(
    *, repository: DocumentRepository, storage: FileStorage, owner_id: UUID, document_id: UUID
) -> None:
    """Owner-checked, retryable deletion.

    A file delete and a database delete cannot share one transaction, so the
    order makes any failure safe to retry:
      1. delete the stored PDF (idempotent: a missing file is fine);
      2. delete the database row; pages and chunks go with it (ON DELETE CASCADE).
    If step 1 fails, nothing has changed. If step 2 fails, the row remains and a
    retry completes the deletion. A stored file is never left without its row.
    """
    document = repository.get(owner_id, document_id)
    if document is None:
        raise NotFoundError()
    if not key_belongs_to(document.storage_key, owner_id):  # defence in depth
        logger.error("Storage key of document %s does not match its owner", document_id)
        raise NotFoundError()

    try:
        storage.delete(document.storage_key)
    except Exception as exc:
        logger.warning("Deleting file of document %s failed: %s", document_id, type(exc).__name__)
        raise StorageDeletionError() from exc

    repository.delete(owner_id, document_id)
    logger.info("Document %s deleted", document_id)
