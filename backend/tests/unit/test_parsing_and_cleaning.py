import pytest

from app.ingestion.cleaner import clean_text
from app.ingestion.pdf_parser import parse_pdf
from tests.fixtures.pdf_factory import make_pdf


def test_parse_keeps_text_on_its_own_1_based_page():
    parsed = parse_pdf(make_pdf(["Alpha first page", "Beta second page"], title="Report"))
    assert [p.page_number for p in parsed.pages] == [1, 2]
    assert "Alpha" in parsed.pages[0].text and "Beta" not in parsed.pages[0].text
    assert "Beta" in parsed.pages[1].text
    assert parsed.title == "Report"


def test_parse_empty_page_gives_empty_text():
    parsed = parse_pdf(make_pdf([""]))
    assert parsed.pages[0].text.strip() == ""


def test_clean_removes_nul_and_control_characters():
    assert clean_text("a\x00b\x07c") == "abc"


def test_clean_normalises_whitespace_but_keeps_paragraphs():
    raw = "Line  one\r\n  Line\ttwo\n\n\n\nNext   paragraph  "
    assert clean_text(raw) == "Line one\nLine two\n\nNext paragraph"


def test_clean_keeps_numbers_symbols_and_hyphens():
    raw = "Revenue: €1,250.50 (+3.2%) — well-\nknown"
    assert clean_text(raw) == "Revenue: €1,250.50 (+3.2%) — well-\nknown"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Retrieval Aug\ufffe\nmented Generation", "Retrieval Augmented Generation"),
        ("mem\ufffe bership inference", "membership inference"),
        (
            "long- or short-term, high\ufffe\nor low-probability",
            "long- or short-term, high- or low-probability",
        ),
        ("third-party data; third\ufffe\nparty systems", "third-party data; third-party systems"),
        ("stray \ufffe marker", "stray marker"),
    ],
)
def test_clean_rejoins_words_split_at_a_line_end(raw, expected):
    assert clean_text(raw) == expected


def test_pdfium_is_safe_under_concurrent_validation_and_parsing():
    """Regression: simultaneous uploads crashed the process (PDFium is not thread-safe)."""
    from concurrent.futures import ThreadPoolExecutor

    from app.ingestion.validation import validate_pdf

    pdfs = [make_pdf([f"Document {i} page one.", f"Document {i} page two."]) for i in range(8)]

    def work(data: bytes) -> int:
        for _ in range(15):
            validate_pdf(
                data,
                filename="d.pdf",
                content_type="application/pdf",
                max_bytes=10**7,
                max_pages=10,
            )
            parse_pdf(data)
        return len(parse_pdf(data).pages)

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert list(pool.map(work, pdfs)) == [2] * 8
