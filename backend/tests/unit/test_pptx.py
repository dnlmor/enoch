"""PowerPoint (.pptx) support, Milestone 9a: slide text in reading order, speaker notes,
hidden slides skipped, real slide numbers, and archive checks before parsing."""

import io
import zipfile
from uuid import uuid4

import pytest

from app.core.errors import InvalidPptxError, UnsupportedFileTypeError
from app.evaluation.synthetic_pptx import deck_pptx
from app.ingestion import validation
from app.ingestion.pptx_parser import InvalidPptxDocument, parse_pptx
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
