"""A synthetic PowerPoint deck with planted facts (Milestone 9a). Fictional throughout.

Harbour Swim Club - Season Plan 2027 (7 slides) plants:
  - bullets in content placeholders (slides 2, 3, 7);
  - a hidden draft slide (slide 4) whose figure must never appear in an answer;
  - free text boxes side by side and a group of shapes (slide 5): reading order;
  - a fact that is only in the speaker notes (slide 6);
  - a percentage of a total, for a calculation (slide 3).
"""

import io

from pptx import Presentation
from pptx.util import Inches, Pt

DECK_FILE = "harbour-swim-season-plan-2027.pptx"

TITLE_SLIDE, TITLE_AND_CONTENT, TITLE_ONLY = 0, 1, 5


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
