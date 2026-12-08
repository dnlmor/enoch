"""Background processing: stored PDF -> page text in Postgres.

Runs after the upload response has been sent. Any failure ends in status
'failed' with a stable error_code; the document is never left 'processing'
by an exception.
"""

import logging
from uuid import UUID

import pypdfium2 as pdfium

from app.db.documents import DocumentRepository
from app.ingestion.cleaner import clean_text
from app.ingestion.pdf_parser import PageText, parse_pdf
from app.storage.base import FileStorage, StorageObjectNotFoundError

logger = logging.getLogger(__name__)

# Below this many characters in the whole document, treat it as scanned/image-only.
MIN_DOCUMENT_CHARS = 20


def process_document(
    *, repository: DocumentRepository, storage: FileStorage, owner_id: UUID, document_id: UUID
) -> None:
    if not repository.mark_processing(owner_id, document_id):
        logger.info("Document %s not claimable (missing or already processed)", document_id)
        return

    document = repository.get(owner_id, document_id)
    if document is None:  # deleted between claim and read
        return

    try:
        data = storage.read(document.storage_key)
        parsed = parse_pdf(data)
        pages = [PageText(p.page_number, clean_text(p.text)) for p in parsed.pages]

        if sum(len(p.text) for p in pages) < MIN_DOCUMENT_CHARS:
            repository.mark_failed(owner_id, document_id, "no_extractable_text")
            logger.info("Document %s has no extractable text", document_id)
            return

        repository.mark_ready(
            owner_id, document_id, pages=pages, title=parsed.title, author=parsed.author
        )
        logger.info("Document %s ready: %d pages", document_id, len(pages))
    except StorageObjectNotFoundError:
        repository.mark_failed(owner_id, document_id, "file_missing")
        logger.error("Stored file missing for document %s", document_id)
    except pdfium.PdfiumError:
        repository.mark_failed(owner_id, document_id, "invalid_pdf")
        logger.warning("Document %s could not be parsed", document_id)
    except Exception:
        repository.mark_failed(owner_id, document_id, "processing_error")
        # Logs the stack trace for debugging, but never the document text.
        logger.exception("Unexpected error while processing document %s", document_id)
