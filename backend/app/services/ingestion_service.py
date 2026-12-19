"""Background processing: stored file -> page (or slide) text -> chunks -> embeddings.

Runs after the upload response has been sent. Any failure ends in status
'failed' with a stable error_code; the document is never left 'processing'
by an exception.
"""

import logging
import time
from dataclasses import dataclass
from uuid import UUID

import pypdfium2 as pdfium

from app.core.metrics import metrics
from app.db.documents import DocumentRepository
from app.generation.llm_client import LLMUnavailableError
from app.generation.pictures import PictureDescriber
from app.ingestion.chunker import ChunkingConfig, chunk_pages, chunk_slides
from app.ingestion.cleaner import clean_text
from app.ingestion.embedder import Embedder
from app.ingestion.pdf_parser import PageText, parse_pdf
from app.ingestion.pictures import PICTURE_LABEL, choose, prepare_image
from app.ingestion.pptx_parser import NOTES_LABEL, InvalidPptxDocument, parse_pptx, slide_pictures
from app.storage.base import FileStorage, StorageObjectNotFoundError, kind_of

logger = logging.getLogger(__name__)

# Below this many characters in the whole document, treat it as scanned/image-only.
MIN_DOCUMENT_CHARS = 20


@dataclass(frozen=True)
class PictureSettings:
    """Slide pictures (9b-2): which to describe. None/limit 0 turns descriptions off."""

    describer: PictureDescriber | None = None
    max_per_document: int = 20
    min_share: float = 0.15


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
    pictures: PictureSettings | None = None,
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
        if slides and pictures and pictures.describer and pictures.max_per_document > 0:
            pages = _add_picture_descriptions(data, pages, pictures, document_id)
            mark = lap("pictures", mark)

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


def _add_picture_descriptions(
    data: bytes, pages: list[PageText], settings: PictureSettings, document_id: UUID
) -> list[PageText]:
    """Each chosen picture's description, labelled, added to its slide before the notes.

    If the model is unreachable the remaining pictures are skipped and the document is
    still made ready with its text; the counts are logged.
    """
    describer = settings.describer
    if describer is None:
        return pages
    found = slide_pictures(data, settings.min_share)
    chosen, over_limit = choose(found, settings.max_per_document)
    described: dict[int, list[str]] = {}
    done = unreadable = 0
    for index, picture in enumerate(chosen):
        png = prepare_image(picture.blob)
        if png is None:
            unreadable += 1
            continue
        try:
            text = describer.describe(png)
        except LLMUnavailableError:
            logger.warning(
                "Model unavailable: %d of %d pictures not described for document %s",
                len(chosen) - index,
                len(chosen),
                document_id,
            )
            metrics.count("ingest.pictures.model_unavailable")
            break
        if text:
            described.setdefault(picture.slide_number, []).append(f"{PICTURE_LABEL} {text}")
            done += 1
    metrics.count("ingest.pictures.described", done)
    logger.info(
        "Document %s pictures: %d found, %d described, %d unreadable, %d over the limit",
        document_id,
        len(found),
        done,
        unreadable,
        over_limit,
    )
    return [_with_pictures(page, described.get(page.page_number, [])) for page in pages]


def _with_pictures(page: PageText, descriptions: list[str]) -> PageText:
    if not descriptions:
        return page
    lines = page.text.split("\n") if page.text else []
    notes = [i for i, line in enumerate(lines) if line.startswith(NOTES_LABEL)]
    at = notes[0] if notes else len(lines)
    lines[at:at] = descriptions
    return PageText(page.page_number, "\n".join(lines))
