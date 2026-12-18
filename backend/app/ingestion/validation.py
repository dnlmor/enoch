"""Upload validation. Uploaded files are untrusted: check the bytes, not the name."""

import hashlib
import io
import unicodedata
import zipfile
from dataclasses import dataclass
from pathlib import PurePosixPath, PureWindowsPath

import pypdfium2 as pdfium

from app.core.errors import (
    FileTooLargeError,
    InvalidPdfError,
    InvalidPptxError,
    TooManyPagesError,
    UnsupportedFileTypeError,
)
from app.ingestion.pdfium_lock import PDFIUM_LOCK
from app.ingestion.pptx_parser import InvalidPptxDocument, count_slides

PDF_MAGIC = b"%PDF-"
ALLOWED_CONTENT_TYPES = {"application/pdf", "application/x-pdf", "application/octet-stream"}

# .pptx is a zip archive. Old binary Office files (.ppt) and password-protected .pptx
# files are OLE compound files instead.
ZIP_MAGIC = b"PK\x03\x04"
OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
PPTX_CONTENT_TYPES = {
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/zip",
    "application/x-zip-compressed",
    "application/octet-stream",
}
# A zip can expand far beyond its size ("zip bomb"): checked before anything parses it.
MAX_PPTX_ENTRIES = 5000
MAX_PPTX_EXPANDED_BYTES = 300 * 1024 * 1024


@dataclass(frozen=True)
class ValidatedPdf:
    sha256: str
    size_bytes: int
    page_count: int  # pages, or slides for a presentation
    kind: str = "pdf"  # "pdf" or "pptx"


def validate_upload(
    data: bytes,
    *,
    filename: str,
    content_type: str | None,
    max_bytes: int,
    max_pages: int,
) -> ValidatedPdf:
    """Dispatch on the extension; each check then looks at the bytes themselves."""
    if filename.lower().endswith(".pptx"):
        return validate_pptx(
            data,
            filename=filename,
            content_type=content_type,
            max_bytes=max_bytes,
            max_pages=max_pages,
        )
    return validate_pdf(
        data,
        filename=filename,
        content_type=content_type,
        max_bytes=max_bytes,
        max_pages=max_pages,
    )


def validate_pptx(
    data: bytes,
    *,
    filename: str,
    content_type: str | None,
    max_bytes: int,
    max_pages: int,
) -> ValidatedPdf:
    if len(data) > max_bytes:
        raise FileTooLargeError(max_mb=max_bytes // (1024 * 1024))
    if not filename.lower().endswith(".pptx"):
        raise UnsupportedFileTypeError()
    if content_type and content_type.split(";")[0].strip().lower() not in PPTX_CONTENT_TYPES:
        raise UnsupportedFileTypeError()
    if data.startswith(OLE_MAGIC):
        raise InvalidPptxError()  # password-protected, or an old .ppt renamed
    if not data.startswith(ZIP_MAGIC):
        raise UnsupportedFileTypeError()
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
        entries = archive.infolist()
    except (zipfile.BadZipFile, OSError) as exc:
        raise InvalidPptxError() from exc
    names = {e.filename for e in entries}
    if len(entries) > MAX_PPTX_ENTRIES:
        raise InvalidPptxError("The presentation has too many parts to be processed safely.")
    if sum(e.file_size for e in entries) > MAX_PPTX_EXPANDED_BYTES:
        raise InvalidPptxError("The presentation expands to more than can be processed safely.")
    if any(e.flag_bits & 0x1 for e in entries):
        raise InvalidPptxError()  # encrypted entries
    if "ppt/presentation.xml" not in names:
        raise InvalidPptxError()
    if any(n.lower().endswith("vbaproject.bin") for n in names):
        raise UnsupportedFileTypeError("Presentations with macros are not accepted.")
    try:
        slide_count = count_slides(data)
    except InvalidPptxDocument as exc:
        raise InvalidPptxError() from exc
    if slide_count == 0:
        raise InvalidPptxError("The presentation has no slides.")
    if slide_count > max_pages:
        raise TooManyPagesError(max_pages=max_pages, page_count=slide_count)
    return ValidatedPdf(
        sha256=hashlib.sha256(data).hexdigest(),
        size_bytes=len(data),
        page_count=slide_count,
        kind="pptx",
    )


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
