"""Page-aware text extraction with pypdfium2 (Apache-2.0 / BSD-3-Clause)."""

from dataclasses import dataclass

import pypdfium2 as pdfium

from app.ingestion.pdfium_lock import PDFIUM_LOCK


@dataclass(frozen=True)
class PageText:
    page_number: int  # 1-based, as shown to users in citations
    text: str


@dataclass(frozen=True)
class ParsedPdf:
    pages: list[PageText]
    title: str | None
    author: str | None


def parse_pdf(data: bytes) -> ParsedPdf:
    with PDFIUM_LOCK:
        return _parse(data)


def _parse(data: bytes) -> ParsedPdf:
    pdf = pdfium.PdfDocument(data)
    try:
        pages: list[PageText] = []
        for index in range(len(pdf)):
            page = pdf[index]
            textpage = page.get_textpage()
            try:
                text = textpage.get_text_range()
            finally:
                textpage.close()
                page.close()
            pages.append(PageText(page_number=index + 1, text=text))

        metadata = pdf.get_metadata_dict(skip_empty=True)
        return ParsedPdf(
            pages=pages,
            title=(metadata.get("Title") or "").strip() or None,
            author=(metadata.get("Author") or "").strip() or None,
        )
    finally:
        pdf.close()
