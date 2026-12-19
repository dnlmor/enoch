"""PowerPoint (.pptx) support. Milestone 9a: slide text in reading order, speaker notes,
hidden slides skipped, real slide numbers, and archive checks before parsing. Milestone 9b:
tables, chart data and SmartArt text read exactly, without a model."""

import io
import zipfile
from uuid import uuid4

import pytest

from app.core.errors import InvalidPptxError, UnsupportedFileTypeError
from app.evaluation.synthetic_pptx import deck_pptx, results_deck_pptx
from app.ingestion import validation
from app.ingestion.pptx_parser import InvalidPptxDocument, parse_pptx, slide_pictures
from app.ingestion.validation import validate_upload
from app.storage.base import kind_of, new_storage_key, validate_storage_key

PPTX_TYPE = "application/vnd.openxmlformats-officedocument.presentationml.presentation"


@pytest.fixture(scope="module")
def deck():
    return deck_pptx()


def check(data, name="plan.pptx", content_type=PPTX_TYPE, max_pages=300):
    return validate_upload(
        data, filename=name, content_type=content_type, max_bytes=50 * 2**20, max_pages=max_pages
    )


def test_slides_keep_their_numbers_and_hidden_slides_are_skipped(deck):
    parsed = parse_pptx(deck)
    assert [p.page_number for p in parsed.pages] == [1, 2, 3, 5, 6, 7]
    everything = "\n".join(p.text for p in parsed.pages)
    assert "3,000" not in everything and "Draft" not in everything
    assert parsed.title == "Harbour Swim Club - Season Plan 2027"


def test_text_is_read_title_first_then_top_to_bottom_left_to_right(deck):
    camp = {p.page_number: p.text for p in parse_pptx(deck).pages}[5]
    lines = camp.split("\n")
    assert lines == [
        "Training camp",
        "Location: Font-Romeu, France",  # left box, though it was added second
        "Dates: 14 to 21 April 2027",
        "Altitude: 1,850 metres",  # inside a group of shapes
        "Squad: 24 swimmers",
    ]


def test_speaker_notes_follow_the_slide_text(deck):
    coaching = {p.page_number: p.text for p in parse_pptx(deck).pages}[6]
    assert coaching.startswith("Coaching team\nThree assistant coaches")
    assert "Speaker notes: Head coach Lina Moreau" in coaching


@pytest.fixture(scope="module")
def results_slides():
    return {p.page_number: p.text for p in parse_pptx(results_deck_pptx()).pages}


def test_a_table_is_read_row_by_row_with_every_cell(results_slides):
    lines = results_slides[2].split("\n")
    assert lines[:3] == [
        "County championships: best results",
        "Table:",
        "Event | Swimmer | Time | Place",
    ]
    assert "200 m backstroke | Nora Field | 2:21.65 | 3rd" in lines


def test_a_chart_is_read_from_its_data_not_its_picture(results_slides):
    lines = results_slides[3].split("\n")
    assert lines[1] == "Chart: Swims per month, first half of 2026"
    assert lines[2] == (
        "Swims per month: January = 1240; February = 1310; March = 1580; "
        "April = 1455; May = 1720; June = 1905"
    )


def test_percent_formatted_chart_values_are_written_as_percentages(results_slides):
    assert "Lane hire = 45 percent" in results_slides[5]
    assert "0.45" not in results_slides[5]


def test_smartart_text_is_read_in_the_diagram_order(results_slides):
    assert results_slides[4].split("\n")[1] == (
        "Diagram: Splash group; Development squad; Performance squad; Regional team"
    )


def test_only_pictures_shown_large_enough_are_found_in_slide_order():
    found = slide_pictures(results_deck_pptx(), min_share=0.15)
    assert [p.slide_number for p in found] == [6, 7]  # the small logo on slide 6 is skipped
    assert slide_pictures(results_deck_pptx(), min_share=0.05)[1].slide_number == 6  # logo
    assert slide_pictures(deck_pptx(), min_share=0.15) == []


def test_a_picture_only_slide_is_still_a_page(results_slides):
    assert results_slides[7] == ""  # filled by the picture description at ingestion


def test_a_broken_file_is_reported_as_invalid():
    with pytest.raises(InvalidPptxDocument):
        parse_pptx(b"PK\x03\x04 not really a zip")


def test_valid_presentation_counts_all_slides(deck):
    validated = check(deck)
    assert (validated.kind, validated.page_count) == ("pptx", 7)


def _zip(entries: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return out.getvalue()


def test_presentations_with_macros_are_rejected(deck):
    with zipfile.ZipFile(io.BytesIO(deck)) as source:
        entries = {i.filename: source.read(i) for i in source.infolist()}
    entries["ppt/vbaProject.bin"] = b"macro"
    with pytest.raises(UnsupportedFileTypeError):
        check(_zip(entries))


def test_a_zip_that_is_not_a_presentation_is_invalid():
    with pytest.raises(InvalidPptxError):
        check(_zip({"word/document.xml": b"<x/>"}))


def test_archive_limits_are_checked_before_parsing(deck, monkeypatch):
    monkeypatch.setattr(validation, "MAX_PPTX_EXPANDED_BYTES", 1000)
    with pytest.raises(InvalidPptxError, match="expands"):
        check(deck)
    monkeypatch.setattr(validation, "MAX_PPTX_EXPANDED_BYTES", 300 * 2**20)
    monkeypatch.setattr(validation, "MAX_PPTX_ENTRIES", 3)
    with pytest.raises(InvalidPptxError, match="too many parts"):
        check(deck)


def test_old_or_password_protected_office_files_are_explained():
    with pytest.raises(InvalidPptxError):
        check(validation.OLE_MAGIC + b"\x00" * 100)


def test_disguised_files_and_wrong_types_are_rejected(deck):
    with pytest.raises(UnsupportedFileTypeError):
        check(b"%PDF-1.4 hello")  # a PDF renamed .pptx
    with pytest.raises(UnsupportedFileTypeError):
        check(deck, content_type="text/plain")


def test_too_many_slides(deck):
    from app.core.errors import TooManyPagesError

    with pytest.raises(TooManyPagesError):
        check(deck, max_pages=5)


def test_storage_keys_record_the_file_kind():
    key = new_storage_key(uuid4(), "pptx")
    assert key.endswith(".pptx") and kind_of(key) == "pptx"
    assert validate_storage_key(key) == key
    with pytest.raises(ValueError):
        new_storage_key(uuid4(), "exe")


def test_each_slide_is_its_own_passage(deck):
    from app.ingestion.chunker import ChunkingConfig, chunk_slides

    def words(text: str) -> int:
        return len(text.split())

    chunks = chunk_slides(parse_pptx(deck).pages, words, ChunkingConfig())
    assert [c.page_numbers for c in chunks] == [[1], [2], [3], [5], [6], [7]]
    assert [c.chunk_index for c in chunks] == list(range(6))


def test_a_long_slide_is_still_split_within_that_slide():
    from app.ingestion.chunker import ChunkingConfig, chunk_slides
    from app.ingestion.pdf_parser import PageText

    long_text = " ".join(f"Sentence number {i} about the plan." for i in range(200))
    chunks = chunk_slides(
        [PageText(3, long_text), PageText(4, "Short slide.")],
        lambda t: len(t.split()),
        ChunkingConfig(target_tokens=120, overlap_tokens=20, max_tokens=150, min_tokens=10),
    )
    assert len(chunks) > 2
    assert all(c.page_numbers == [3] for c in chunks[:-1]) and chunks[-1].page_numbers == [4]
