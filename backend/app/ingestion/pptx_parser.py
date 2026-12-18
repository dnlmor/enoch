"""Slide text from PowerPoint (.pptx) files (Milestone 9a), with python-pptx (MIT).

Each visible slide becomes one "page" numbered like the slide in PowerPoint, so a
citation says "slide 6" for the sixth slide even when an earlier slide is hidden.
Text comes from the title, text boxes and placeholders (including grouped shapes) in
reading order (top to bottom, then left to right), followed by the speaker notes.
Hidden slides are skipped: they are not part of the presentation. Tables, charts and
pictures are not read yet (Milestone 9b).

The file is untrusted. Validation checks the archive before this runs (entry count,
expanded size, no macros); python-pptx parses XML with entity resolution turned off.
"""

import io

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from app.ingestion.pdf_parser import PageText, ParsedPdf

NOTES_LABEL = "Speaker notes:"


class InvalidPptxDocument(ValueError):
    """The file could not be read as a PowerPoint presentation."""


def parse_pptx(data: bytes) -> ParsedPdf:
    try:
        presentation = Presentation(io.BytesIO(data))
    except Exception as exc:  # python-pptx raises several types for broken files
        raise InvalidPptxDocument() from exc

    pages: list[PageText] = []
    for number, slide in enumerate(presentation.slides, start=1):
        if is_hidden(slide):
            continue
        lines = _shape_lines(slide.shapes, title=slide.shapes.title)
        notes = _notes(slide)
        if notes:
            lines.append(f"{NOTES_LABEL} {notes}")
        pages.append(PageText(page_number=number, text="\n".join(lines)))

    core = presentation.core_properties
    return ParsedPdf(
        pages=pages,
        title=(core.title or "").strip() or None,
        author=(core.author or "").strip() or None,
    )


def is_hidden(slide) -> bool:
    return slide._element.get("show") == "0"


def count_slides(data: bytes) -> int:
    try:
        return len(Presentation(io.BytesIO(data)).slides)
    except Exception as exc:
        raise InvalidPptxDocument() from exc


def _shape_lines(shapes, title=None) -> list[str]:
    """Text of the shapes in reading order; the slide title first."""
    found: list[tuple[int, int, list[str]]] = []
    title_lines: list[str] = []
    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            lines = _shape_lines(shape.shapes)
        elif shape.has_text_frame:
            lines = _paragraphs(shape.text_frame)
        else:
            continue  # pictures, tables, charts: Milestone 9b
        if not lines:
            continue
        if title is not None and shape.shape_id == title.shape_id:
            title_lines = lines
            continue
        found.append((shape.top if shape.top is not None else 10**12, shape.left or 0, lines))
    found.sort(key=lambda item: (item[0], item[1]))
    return title_lines + [line for _, _, lines in found for line in lines]


def _paragraphs(text_frame) -> list[str]:
    lines = []
    for paragraph in text_frame.paragraphs:
        # A soft line break inside a paragraph arrives as a vertical tab.
        text = " ".join(paragraph.text.replace("\v", " ").split())
        if text:
            lines.append(text)
    return lines


def _notes(slide) -> str:
    if not slide.has_notes_slide:
        return ""
    frame = slide.notes_slide.notes_text_frame
    if frame is None:
        return ""
    return " ".join(" ".join(_paragraphs(frame)).split())
