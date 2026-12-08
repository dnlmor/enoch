"""Background processing: stored PDF -> page text -> chunks -> embeddings.

Runs after the upload response has been sent. Any failure ends in status
'failed' with a stable error_code; the document is never left 'processing'
by an exception.
"""

import logging
from uuid import UUID

import pypdfium2 as pdfium

from app.db.documents import DocumentRepository
from app.ingestion.chunker import ChunkingConfig, chunk_pages
from app.ingestion.cleaner import clean_text
from app.ingestion.embedder import Embedder
from app.ingestion.pdf_parser import PageText, parse_pdf
from app.storage.base import FileStorage, StorageObjectNotFoundError

logger = logging.getLogger(__name__)

# Below this many characters in the whole document, treat it as scanned/image-only.
MIN_DOCUMENT_CHARS = 20


class EmbeddingError(RuntimeError):
    pass


def process_document(
    *,
    repository: DocumentRepository,
    storage: FileStorage,
    embedder: Embedder,
    chunking: ChunkingConfig,
    owner_id: UUID,
    document_id: UUID,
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

        chunks = chunk_pages(pages, embedder.count_tokens, chunking)
        try:
            embeddings = embedder.embed_documents([c.text for c in chunks])
        except Exception as exc:
            raise EmbeddingError from exc

        repository.mark_ready(
            owner_id,
            document_id,
            pages=pages,
            chunks=chunks,
            embeddings=embeddings,
            embedding_model=embedder.model_name,
            title=parsed.title,
            author=parsed.author,
        )
        logger.info("Document %s ready: %d pages, %d chunks", document_id, len(pages), len(chunks))
    except StorageObjectNotFoundError:
        repository.mark_failed(owner_id, document_id, "file_missing")
        logger.error("Stored file missing for document %s", document_id)
    except EmbeddingError:
        repository.mark_failed(owner_id, document_id, "embedding_error")
        logger.exception("Embedding failed for document %s", document_id)
    except pdfium.PdfiumError:
        repository.mark_failed(owner_id, document_id, "invalid_pdf")
        logger.warning("Document %s could not be parsed", document_id)
    except Exception:
        repository.mark_failed(owner_id, document_id, "processing_error")
        # Logs the stack trace for debugging, but never the document text.
        logger.exception("Unexpected error while processing document %s", document_id)
