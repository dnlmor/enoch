"""Upload use case: validate -> deduplicate -> store original -> record metadata."""

import logging
from uuid import UUID

from app.core.errors import DuplicateDocumentError
from app.db.documents import DocumentRecord, DocumentRepository
from app.ingestion.validation import sanitize_filename, validate_pdf
from app.storage.base import FileStorage, new_storage_key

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
) -> DocumentRecord:
    filename = sanitize_filename(raw_filename)
    validated = validate_pdf(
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

    key = new_storage_key(owner_id)
    storage.save(key, data)
    try:
        document = repository.create(
            owner_id=owner_id,
            filename=filename,
            storage_key=key,
            sha256=validated.sha256,
            size_bytes=validated.size_bytes,
            page_count=validated.page_count,
        )
    except Exception:
        storage.delete(key)  # never leave an orphaned file behind
        raise

    logger.info("Document %s uploaded (%d pages)", document.id, validated.page_count)
    return document
