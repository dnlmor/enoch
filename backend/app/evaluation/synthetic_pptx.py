"""Synthetic PowerPoint decks with planted facts (Milestones 9a, 9b). Fictional throughout.

Harbour Swim Club - Season Plan 2027 (7 slides) plants:
  - bullets in content placeholders (slides 2, 3, 7);
  - a hidden draft slide (slide 4) whose figure must never appear in an answer;
  - free text boxes side by side and a group of shapes (slide 5): reading order;
  - a fact that is only in the speaker notes (slide 6);
  - a percentage of a total, for a calculation (slide 3).

Harbour Swim Club - Results Review 2026 (7 slides, Milestone 9b) plants facts that are
only inside slide objects, never in plain text:
  - a native table (slide 2);
  - a native column chart: values only in the chart data (slide 3);
  - a SmartArt diagram: text only in the diagram's data part (slide 4);
  - a pie chart stored as fractions with a percent format (slide 5);
  - a picture of a bar chart, values only in the pixels, plus a small logo that must be
    skipped as too small (slide 6, 9b-2);
  - a slide that is only a picture: a poster with no slide text at all (slide 7, 9b-2).
"""

import io

from lxml import etree
from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.opc.constants import RELATIONSHIP_TYPE
from pptx.opc.package import Part
from pptx.opc.packuri import PackURI
from pptx.util import Inches, Pt

DECK_FILE = "harbour-swim-season-plan-2027.pptx"
RESULTS_DECK_FILE = "harbour-swim-results-review-2026.pptx"

_DGM = "http://schemas.openxmlformats.org/drawingml/2006/diagram"
_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_DIAGRAM_DATA_TYPE = "application/vnd.openxmlformats-officedocument.drawingml.diagramData+xml"

TITLE_SLIDE, TITLE_AND_CONTENT, TITLE_ONLY, BLANK = 0, 1, 5, 6


def _bullets(prs, title: str, lines: list[str]):
    slide = prs.slides.add_slide(prs.slide_layouts[TITLE_AND_CONTENT])
    slide.shapes.title.text = title
    body = slide.placeholders[1].text_frame
    body.text = lines[0]
    for line in lines[1:]:
        body.add_paragraph().text = line
    return slide


def _box(shapes, left: float, top: float, text: str):
    box = shapes.add_textbox(Inches(left), Inches(top), Inches(3.5), Inches(0.8))
    box.text_frame.text = text
    box.text_frame.paragraphs[0].runs[0].font.size = Pt(20)
    return box


def deck_pptx() -> bytes:
    prs = Presentation()
    prs.core_properties.title = "Harbour Swim Club - Season Plan 2027"
    prs.core_properties.author = "Harbour Swim Club board (fictional)"

    first = prs.slides.add_slide(prs.slide_layouts[TITLE_SLIDE])
    first.shapes.title.text = "Harbour Swim Club - Season Plan 2027"
    first.placeholders[1].text = "Board meeting, 12 January 2027"

    _bullets(
        prs,
        "Membership",
        [
            "412 members at the end of 2026",
            "Target: 480 members by December 2027",
            "Youth squad: 96 swimmers aged 9 to 17",
        ],
    )
    _bullets(
        prs,
        "Budget 2027",
        [
            "Total budget: 186,000 euros",
            "Pool hire: 41 percent of the budget",
            "Coaching: 33 percent",
            "Equipment and travel: 26 percent",
        ],
    )
    draft = _bullets(
        prs,
        "Draft - not for presentation",
        ["Proposed coach salary: 3,000 euros per month"],
    )
    draft._element.set("show", "0")  # hidden slide

    camp = prs.slides.add_slide(prs.slide_layouts[TITLE_ONLY])
    camp.shapes.title.text = "Training camp"
    # Added right box first: reading order must still be left, then right.
    _box(camp.shapes, 5.2, 2.0, "Dates: 14 to 21 April 2027")
    _box(camp.shapes, 1.0, 2.0, "Location: Font-Romeu, France")
    group = camp.shapes.add_group_shape()
    _box(group.shapes, 1.0, 4.0, "Altitude: 1,850 metres")
    _box(group.shapes, 5.2, 4.0, "Squad: 24 swimmers")

    coaching = _bullets(
        prs,
        "Coaching team",
        ["Three assistant coaches", "Video analysis every second week"],
    )
    coaching.notes_slide.notes_text_frame.text = (
        "Head coach Lina Moreau has agreed to renew her contract for two more seasons; "
        "the board votes on it in February."
    )

    _bullets(
        prs,
        "Risks",
        [
            "Pool closure for maintenance in August",
            "Rising entry fees for national meets",
            "Volunteer shortage at home meets",
        ],
    )

    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


def _titled(prs, title: str):
    slide = prs.slides.add_slide(prs.slide_layouts[TITLE_ONLY])
    slide.shapes.title.text = title
    return slide


def _add_smartart(slide, items: list[str]) -> None:
    """A minimal SmartArt frame: the diagram's data part holds the text, as in PowerPoint.

    Real files also carry layout, style and a drawing cache; the reader uses only the data
    part, which is where PowerPoint keeps the diagram's text.
    """
    points = "".join(
        f'<dgm:pt modelId="{i}"><dgm:t><a:bodyPr/><a:p><a:r><a:t>{text}</a:t></a:r></a:p>'
        "</dgm:t></dgm:pt>"
        for i, text in enumerate(items, start=1)
    )
    points += '<dgm:pt modelId="99" type="pres"><dgm:prSet/></dgm:pt>'
    blob = (
        f'<dgm:dataModel xmlns:dgm="{_DGM}" xmlns:a="{_A}"><dgm:ptLst>{points}</dgm:ptLst>'
        "<dgm:cxnLst/></dgm:dataModel>"
    ).encode()
    number = len(slide.part.package.presentation_part.presentation.slides)
    part = Part(
        PackURI(f"/ppt/diagrams/data{number}.xml"), _DIAGRAM_DATA_TYPE, slide.part.package, blob
    )
    rel_id = slide.part.relate_to(part, RELATIONSHIP_TYPE.DIAGRAM_DATA)
    frame = (
        f'<p:graphicFrame xmlns:p="{_P}" xmlns:a="{_A}" xmlns:r="{_R}" xmlns:dgm="{_DGM}">'
        '<p:nvGraphicFramePr><p:cNvPr id="50" name="Diagram 1"/><p:cNvGraphicFramePr/>'
        '<p:nvPr/></p:nvGraphicFramePr><p:xfrm><a:off x="914400" y="1828800"/>'
        '<a:ext cx="7315200" cy="3200400"/></p:xfrm><a:graphic>'
        f'<a:graphicData uri="{_DGM}"><dgm:relIds r:dm="{rel_id}" r:lo="" r:qs="" r:cs=""/>'
        "</a:graphicData></a:graphic></p:graphicFrame>"
    )
    slide.shapes._spTree.append(etree.fromstring(frame))


def _png(draw, size=(960, 540)) -> io.BytesIO:
    image = Image.new("RGB", size, "white")
    draw(ImageDraw.Draw(image))
    out = io.BytesIO()
    image.save(out, format="PNG")
    out.seek(0)
    return out


def _font(size: int):
    return ImageFont.load_default(size=size)


def bookings_picture() -> io.BytesIO:
    """A bar chart drawn as pixels: Mon 18, Tue 25, Wed 31 lane bookings."""

    def draw(d):
        d.text((40, 30), "Lane bookings per day", fill="black", font=_font(40))
        for i, (day, value) in enumerate([("Mon", 18), ("Tue", 25), ("Wed", 31)]):
            x, h = 140 + i * 240, value * 10
            d.rectangle([x, 460 - h, x + 120, 460], fill=(40, 90, 160))
            d.text((x + 30, 470), day, fill="black", font=_font(28))
            d.text((x + 35, 460 - h - 40), str(value), fill="black", font=_font(28))

    return _png(draw)


def logo_picture() -> io.BytesIO:
    return _png(lambda d: d.text((10, 30), "HSC-77", fill="black", font=_font(40)), (200, 120))


def poster_picture() -> io.BytesIO:
    def draw(d):
        d.rectangle([20, 20, 940, 520], outline=(40, 90, 160), width=8)
        d.text((80, 80), "Club open day", fill="black", font=_font(64))
        d.text((80, 200), "Saturday 13 March 2027", fill="black", font=_font(44))
        d.text((80, 270), "10:00 to 14:00", fill="black", font=_font(44))
        d.text((80, 340), "Free trial swims for all ages", fill="black", font=_font(36))

    return _png(draw)


def results_deck_pptx() -> bytes:
    prs = Presentation()
    prs.core_properties.title = "Harbour Swim Club - Results Review 2026"
    prs.core_properties.author = "Harbour Swim Club coaches (fictional)"

    first = prs.slides.add_slide(prs.slide_layouts[TITLE_SLIDE])
    first.shapes.title.text = "Harbour Swim Club - Results Review 2026"
    first.placeholders[1].text = "Coaches' review, November 2026"

    results = _titled(prs, "County championships: best results")
    rows = [
        ["Event", "Swimmer", "Time", "Place"],
        ["100 m freestyle", "Mia Kerr", "57.84", "2nd"],
        ["200 m backstroke", "Nora Field", "2:21.65", "3rd"],
        ["400 m individual medley", "Tom Ashby", "4:49.10", "1st"],
        ["50 m breaststroke", "Sam Okoro", "31.92", "5th"],
    ]
    table = results.shapes.add_table(5, 4, Inches(0.5), Inches(1.8), Inches(9), Inches(2.5)).table
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            table.cell(r, c).text = value

    attendance = _titled(prs, "Pool attendance")
    data = CategoryChartData()
    data.categories = ["January", "February", "March", "April", "May", "June"]
    data.add_series("Swims per month", (1240, 1310, 1580, 1455, 1720, 1905))
    chart = attendance.shapes.add_chart(
        XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(1.8), Inches(8), Inches(4.5), data
    ).chart
    chart.has_title = True
    chart.chart_title.text_frame.text = "Swims per month, first half of 2026"

    pathway = _titled(prs, "Swimmer pathway")
    _add_smartart(
        pathway, ["Splash group", "Development squad", "Performance squad", "Regional team"]
    )

    spend = _titled(prs, "Where the 2026 grant went")
    shares = CategoryChartData(number_format="0%")
    shares.categories = ["Lane hire", "Coach education", "Kit", "Competition travel"]
    shares.add_series("Share of grant", (0.45, 0.25, 0.18, 0.12))
    spend.shapes.add_chart(
        XL_CHART_TYPE.PIE, Inches(2), Inches(1.8), Inches(6), Inches(4.5), shares
    )

    bookings = _titled(prs, "Lane bookings")
    bookings.shapes.add_picture(bookings_picture(), Inches(1), Inches(1.8), Inches(8))
    # A small logo in the corner: below the size threshold, never described.
    bookings.shapes.add_picture(logo_picture(), Inches(8.6), Inches(6.8), Inches(1))

    poster = prs.slides.add_slide(prs.slide_layouts[BLANK])
    poster.shapes.add_picture(poster_picture(), Inches(0.5), Inches(0.5), Inches(9))

    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()
