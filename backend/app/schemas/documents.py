from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.db.documents import DocumentRecord

# User-facing explanations for processing failures (stable codes -> plain language).
ERROR_MESSAGES: dict[str, str] = {
    "invalid_pdf": "The PDF could not be read. It may be damaged or password-protected.",
    "invalid_pptx": "The presentation could not be read. It may be damaged or password-protected.",
    "no_extractable_text": (
        "No text could be extracted. Scanned PDFs and slides with only pictures are not "
        "supported yet."
    ),
    "file_missing": "The uploaded file could not be found. Please upload it again.",
    "processing_interrupted": "Processing was interrupted. Please upload the file again.",
    "embedding_error": "The document could not be indexed for search. Please try again.",
    "processing_error": "Something went wrong while processing this file. Please try again.",
}


class DocumentOut(BaseModel):
    """What the API exposes. Storage keys, hashes and owner IDs stay internal."""

    id: UUID
    filename: str
    status: Literal["uploaded", "processing", "ready", "failed"]
    error_code: str | None
    error_message: str | None
    page_count: int | None
    chunk_count: int | None
    size_bytes: int
    title: str | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_record(cls, doc: DocumentRecord) -> DocumentOut:
        return cls(
            id=doc.id,
            filename=doc.filename,
            status=doc.status,  # type: ignore[arg-type]
            error_code=doc.error_code,
            error_message=ERROR_MESSAGES.get(doc.error_code) if doc.error_code else None,
            page_count=doc.page_count,
            chunk_count=doc.chunk_count,
            size_bytes=doc.size_bytes,
            title=doc.title,
            created_at=doc.created_at,
            updated_at=doc.updated_at,
        )


class DocumentList(BaseModel):
    documents: list[DocumentOut]
