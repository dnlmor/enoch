"""Upload validation. Uploaded files are untrusted: check the bytes, not the name."""

import hashlib
import unicodedata
from dataclasses import dataclass
from pathlib import PurePosixPath, PureWindowsPath

import pypdfium2 as pdfium

from app.core.errors import (
    FileTooLargeError,
    InvalidPdfError,
    TooManyPagesError,
    UnsupportedFileTypeError,
)
from app.ingestion.pdfium_lock import PDFIUM_LOCK

PDF_MAGIC = b"%PDF-"
ALLOWED_CONTENT_TYPES = {"application/pdf", "application/x-pdf", "application/octet-stream"}


@dataclass(frozen=True)
class ValidatedPdf:
    sha256: str
    size_bytes: int
    page_count: int


def sanitize_filename(raw: str | None) -> str:
    """A display-safe name. Never used to build a path."""
    name = raw or ""
    # Drop any directory part, whichever OS style the client used.
    name = PureWindowsPath(PurePosixPath(name).name).name
    name = unicodedata.normalize("NFC", name)
    name = "".join(ch for ch in name if unicodedata.category(ch)[0] != "C").strip()
    if not name or name in {".", ".."}:
        name = "document.pdf"
    if len(name) > 255:
        stem, dot, ext = name.rpartition(".")
        name = (stem[: 250 - len(ext)] + dot + ext) if dot else name[:255]
    return name


def validate_pdf(
    data: bytes,
    *,
    filename: str,
    content_type: str | None,
    max_bytes: int,
    max_pages: int,
) -> ValidatedPdf:
    if len(data) > max_bytes:
        raise FileTooLargeError(max_mb=max_bytes // (1024 * 1024))
    if not filename.lower().endswith(".pdf"):
        raise UnsupportedFileTypeError()
    if content_type and content_type.split(";")[0].strip().lower() not in ALLOWED_CONTENT_TYPES:
        raise UnsupportedFileTypeError()
    # The real check: the bytes must start like a PDF and actually parse.
    if not data.startswith(PDF_MAGIC):
        raise UnsupportedFileTypeError()

    with PDFIUM_LOCK:
        try:
            pdf = pdfium.PdfDocument(data)
        except pdfium.PdfiumError as exc:
            raise InvalidPdfError() from exc
        try:
            page_count = len(pdf)
        finally:
            pdf.close()

    if page_count == 0:
        raise InvalidPdfError("The PDF has no pages.")
    if page_count > max_pages:
        raise TooManyPagesError(max_pages=max_pages, page_count=page_count)

    return ValidatedPdf(
        sha256=hashlib.sha256(data).hexdigest(),
        size_bytes=len(data),
        page_count=page_count,
    )
