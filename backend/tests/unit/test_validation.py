import pytest

from app.core.errors import (
    FileTooLargeError,
    InvalidPdfError,
    TooManyPagesError,
    UnsupportedFileTypeError,
)
from app.ingestion.validation import sanitize_filename, validate_pdf
from tests.fixtures.pdf_factory import make_pdf

MB = 1024 * 1024


def check(data: bytes, **overrides):
    kwargs = {
        "filename": "doc.pdf",
        "content_type": "application/pdf",
        "max_bytes": 20 * MB,
        "max_pages": 300,
    }
    kwargs.update(overrides)
    return validate_pdf(data, **kwargs)


def test_valid_pdf_returns_hash_size_and_page_count():
    data = make_pdf(["one", "two"])
    result = check(data)
    assert result.page_count == 2
    assert result.size_bytes == len(data)
    assert len(result.sha256) == 64


def test_rejects_file_over_size_limit():
    with pytest.raises(FileTooLargeError):
        check(make_pdf(["x"]), max_bytes=10)


def test_rejects_non_pdf_extension():
    with pytest.raises(UnsupportedFileTypeError):
        check(make_pdf(["x"]), filename="doc.txt")


def test_rejects_wrong_declared_content_type():
    with pytest.raises(UnsupportedFileTypeError):
        check(make_pdf(["x"]), content_type="text/html")


def test_rejects_disguised_file_by_its_bytes():
    with pytest.raises(UnsupportedFileTypeError):
        check(b"<html>not a pdf</html>", filename="evil.pdf")


def test_rejects_corrupt_pdf():
    with pytest.raises(InvalidPdfError):
        check(b"%PDF-1.4\nthis is not really a pdf")


def test_rejects_too_many_pages():
    with pytest.raises(TooManyPagesError):
        check(make_pdf(["a", "b", "c"]), max_pages=2)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("report.pdf", "report.pdf"),
        ("../../etc/passwd.pdf", "passwd.pdf"),
        ("C:\\Users\\me\\notes.pdf", "notes.pdf"),
        ("bad\x00name\n.pdf", "badname.pdf"),
        ("", "document.pdf"),
        (None, "document.pdf"),
        ("..", "document.pdf"),
    ],
)
def test_sanitize_filename_strips_paths_and_control_characters(raw, expected):
    assert sanitize_filename(raw) == expected


def test_sanitize_filename_caps_length_and_keeps_extension():
    name = sanitize_filename("a" * 400 + ".pdf")
    assert len(name) <= 255
    assert name.endswith(".pdf")
