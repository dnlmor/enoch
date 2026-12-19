"""Slide text from PowerPoint (.pptx) files (Milestone 9a), with python-pptx (MIT).

Each visible slide becomes one "page" numbered like the slide in PowerPoint, so a
citation says "slide 6" for the sixth slide even when an earlier slide is hidden.
Text comes from the title, text boxes and placeholders (including grouped shapes) in
reading order (top to bottom, then left to right), followed by the speaker notes.
Hidden slides are skipped: they are not part of the presentation. Tables (every cell),
charts (their underlying data: categories, series, values) and SmartArt diagrams (their
text) are read exactly, without a model (Milestone 9b-1). Pictures are found by
`slide_pictures` and described by the model during ingestion (Milestone 9b-2).

The file is untrusted. Validation checks the archive before this runs (entry count,
expanded size, no macros); python-pptx parses XML with entity resolution turned off.
"""

import io
import logging

from lxml import etree
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from app.ingestion.pdf_parser import PageText, ParsedPdf
from app.ingestion.pictures import SlidePicture, large_enough

logger = logging.getLogger(__name__)

NOTES_LABEL = "Speaker notes:"

_DGM = "http://schemas.openxmlformats.org/drawingml/2006/diagram"
_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_C = "http://schemas.openxmlformats.org/drawingml/2006/chart"
# SmartArt text is in a separate XML part; parsed as safely as python-pptx parses its own.
_SAFE_XML = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)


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
        lines = _shape_lines(slide.shapes, slide.part, title=slide.shapes.title)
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


def slide_pictures(data: bytes, min_share: float) -> list[SlidePicture]:
    """Pictures on visible slides shown at least `min_share` of the slide's width and
    height, in slide order, then top to bottom and left to right (groups included)."""
    try:
        presentation = Presentation(io.BytesIO(data))
    except Exception as exc:
        raise InvalidPptxDocument() from exc
    width, height = presentation.slide_width or 0, presentation.slide_height or 0
    found: list[SlidePicture] = []
    for number, slide in enumerate(presentation.slides, start=1):
        if is_hidden(slide):
            continue
        on_slide = [
            SlidePicture(number, top, left, blob)
            for top, left, w, h, blob in _pictures(slide.shapes)
            if large_enough(w, h, width, height, min_share)
        ]
        found.extend(sorted(on_slide, key=lambda p: (p.top, p.left)))
    return found


def _pictures(shapes):
    """(top, left, width, height, image bytes) for every picture, inside groups too."""
    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from _pictures(shape.shapes)
            continue
        if not hasattr(type(shape), "image"):
            continue  # text, tables, charts, media without a poster image, ...
        try:
            blob = shape.image.blob  # pictures and filled picture placeholders
        except Exception:  # an empty placeholder, a broken or external image link
            logger.info("Skipped a picture whose image could not be read")
            continue
        yield (shape.top or 0, shape.left or 0, shape.width or 0, shape.height or 0, blob)


def count_slides(data: bytes) -> int:
    try:
        return len(Presentation(io.BytesIO(data)).slides)
    except Exception as exc:
        raise InvalidPptxDocument() from exc


def _shape_lines(shapes, part, title=None) -> list[str]:
    """Text of the shapes in reading order; the slide title first."""
    found: list[tuple[int, int, list[str]]] = []
    title_lines: list[str] = []
    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            lines = _shape_lines(shape.shapes, part)
        elif getattr(shape, "has_table", False):
            lines = _table_lines(shape.table)
        elif getattr(shape, "has_chart", False):
            lines = _chart_lines(shape.chart)
        elif shape.has_text_frame:
            lines = _paragraphs(shape.text_frame)
        else:
            lines = _smartart_lines(shape, part)  # empty for pictures (9b-2), media, ...
        if not lines:
            continue
        if title is not None and shape.shape_id == title.shape_id:
            title_lines = lines
            continue
        found.append((shape.top if shape.top is not None else 10**12, shape.left or 0, lines))
    found.sort(key=lambda item: (item[0], item[1]))
    return title_lines + [line for _, _, lines in found for line in lines]


def _cell(text: str) -> str:
    return " ".join(text.replace("\v", " ").split())


def _table_lines(table) -> list[str]:
    """ "Table:" then one line per row, cells separated by " | "."""
    rows = [" | ".join(_cell(cell.text) for cell in row.cells) for row in table.rows]
    rows = [r for r in rows if r.strip(" |")]
    return ["Table:", *rows] if rows else []


def _number(value, percent: bool = False) -> str:
    if percent and isinstance(value, int | float):
        return f"{_number(round(value * 100, 6))} percent"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return f"{value:.10g}" if isinstance(value, float) else str(value)


def _is_percent(series) -> bool:
    """True when the series' values are stored as fractions shown as percentages."""
    values = series._element.find(f"{{{_C}}}val")
    code = None if values is None else next(values.iter(f"{{{_C}}}formatCode"), None)
    return code is not None and "%" in (code.text or "")


def _chart_lines(chart) -> list[str]:
    """The chart's own data (not its picture): title, then each series with its values."""
    try:
        title = chart.chart_title.text_frame.text.strip() if chart.has_title else ""
    except Exception:
        title = ""
    lines = [f"Chart: {title}" if title else "Chart:"]
    try:
        for plot in chart.plots:
            try:
                categories = [str(c) for c in plot.categories]
            except Exception:
                categories = []
            for series in plot.series:
                values = list(series.values)
                pct = _is_percent(series)
                if categories and len(categories) == len(values):
                    named = zip(categories, values, strict=True)
                    pairs = [f"{c} = {_number(v, pct)}" for c, v in named if v is not None]
                else:
                    pairs = [_number(v, pct) for v in values if v is not None]
                if pairs:
                    lines.append(f"{series.name or 'Series'}: {'; '.join(pairs)}")
    except Exception:  # an unusual chart type: keep whatever was read
        logger.info("Chart data partly unreadable; kept %d line(s)", len(lines) - 1)
    return lines if len(lines) > 1 else []


def _smartart_lines(shape, part) -> list[str]:
    """Text of a SmartArt diagram, from its data part, in the diagram's own order."""
    rel_ids = next(iter(shape._element.iter(f"{{{_DGM}}}relIds")), None)
    if rel_ids is None or part is None:
        return []
    try:
        data = part.related_part(rel_ids.get(f"{{{_R}}}dm")).blob
        root = etree.fromstring(data, _SAFE_XML)
    except Exception:
        return []
    items = []
    for point in root.iter(f"{{{_DGM}}}pt"):
        if point.get("type") not in (None, "node"):
            continue  # connectors and layout points carry no content
        text = _cell(" ".join(t.text or "" for t in point.iter(f"{{{_A}}}t")))
        if text:
            items.append(text)
    return [f"Diagram: {'; '.join(items)}"] if items else []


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
