"""Background processing: stored file -> page (or slide) text -> chunks -> embeddings.

Runs after the upload response has been sent. Any failure ends in status
'failed' with a stable error_code; the document is never left 'processing'
by an exception.
"""

import logging
import time
from uuid import UUID

import pypdfium2 as pdfium

from app.core.metrics import metrics
from app.db.documents import DocumentRepository
from app.ingestion.chunker import ChunkingConfig, chunk_pages, chunk_slides
from app.ingestion.cleaner import clean_text
from app.ingestion.embedder import Embedder
from app.ingestion.pdf_parser import PageText, parse_pdf
from app.ingestion.pptx_parser import InvalidPptxDocument, parse_pptx
from app.storage.base import FileStorage, StorageObjectNotFoundError, kind_of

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

    started = time.perf_counter()
    timings: dict[str, float] = {}

    def lap(stage: str, since: float) -> float:
        now = time.perf_counter()
        timings[stage] = (now - since) * 1000
        return now

    try:
        data = storage.read(document.storage_key)
        slides = kind_of(document.storage_key) == "pptx"
        parsed = parse_pptx(data) if slides else parse_pdf(data)
        pages = [PageText(p.page_number, clean_text(p.text)) for p in parsed.pages]
        mark = lap("parse", started)

        if sum(len(p.text) for p in pages) < MIN_DOCUMENT_CHARS:
            repository.mark_failed(owner_id, document_id, "no_extractable_text")
            metrics.count("ingest.failed.no_extractable_text")
            logger.info("Document %s has no extractable text", document_id)
            return

        # A presentation is chunked slide by slide: citations then name one slide.
        chunks = (chunk_slides if slides else chunk_pages)(pages, embedder.count_tokens, chunking)
        mark = lap("chunk", mark)
        try:
            embeddings = embedder.embed_documents([c.text for c in chunks])
        except Exception as exc:
            raise EmbeddingError from exc
        mark = lap("embed", mark)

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
        lap("store", mark)
        timings["total"] = (time.perf_counter() - started) * 1000
        for stage, ms in timings.items():
            metrics.observe(f"ingest.{stage}", ms)
        metrics.count("ingest.ready")
        logger.info(
            "Document %s ready: %d pages, %d chunks, %.0f ms",
            document_id,
            len(pages),
            len(chunks),
            timings["total"],
            extra={
                "fields": {
                    "document_id": str(document_id),
                    "pages": len(pages),
                    "chunks": len(chunks),
                    "timings_ms": {k: round(v) for k, v in timings.items()},
                }
            },
        )
    except StorageObjectNotFoundError:
        repository.mark_failed(owner_id, document_id, "file_missing")
        metrics.count("ingest.failed.file_missing")
        logger.error("Stored file missing for document %s", document_id)
    except EmbeddingError:
        repository.mark_failed(owner_id, document_id, "embedding_error")
        metrics.count("ingest.failed.embedding_error")
        logger.exception("Embedding failed for document %s", document_id)
    except InvalidPptxDocument:
        repository.mark_failed(owner_id, document_id, "invalid_pptx")
        metrics.count("ingest.failed.invalid_pptx")
        logger.warning("Document %s could not be parsed as a presentation", document_id)
    except pdfium.PdfiumError:
        repository.mark_failed(owner_id, document_id, "invalid_pdf")
        metrics.count("ingest.failed.invalid_pdf")
        logger.warning("Document %s could not be parsed", document_id)
    except Exception:
        repository.mark_failed(owner_id, document_id, "processing_error")
        metrics.count("ingest.failed.processing_error")
        # Logs the stack trace for debugging, but never the document text.
        logger.exception("Unexpected error while processing document %s", document_id)
