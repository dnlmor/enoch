"""Conservative text cleaning: normalise whitespace, keep content and paragraph breaks."""

import re
import unicodedata

_CONTROL_EXCEPT_NEWLINE_TAB = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_SPACES = re.compile(r"[ \t ]+")
_MANY_BLANK_LINES = re.compile(r"\n{3,}")
# PDFium writes U+FFFE where a word was hyphenated at the end of a line.
_LINE_END_HYPHEN = re.compile(r"(\w+)\ufffe\s*(\w+)")
_SUSPENDED_HYPHEN_NEXT = {"or", "and", "nor", "to"}  # "high- or low-impact"


def clean_text(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    # Postgres text cannot store NUL; other control characters are noise.
    text = _CONTROL_EXCEPT_NEWLINE_TAB.sub("", text)
    text = _join_line_end_hyphens(text)
    text = _SPACES.sub(" ", text)
    text = "\n".join(line.strip() for line in text.split("\n"))
    text = _MANY_BLANK_LINES.sub("\n\n", text)
    return text.strip()


def _join_line_end_hyphens(text: str) -> str:
    """Rejoin words split at a line end ("recommenda-/tion" -> "recommendation").

    Keeps the hyphen for a suspended compound ("high- or low-probability") and for a
    compound the same text also writes with a hyphen elsewhere ("third-party").
    """
    if "\ufffe" not in text:
        return text
    lowered = text.lower()

    def join(match: re.Match[str]) -> str:
        first, second = match.group(1), match.group(2)
        if second.lower() in _SUSPENDED_HYPHEN_NEXT:
            return f"{first}- {second}"
        if f"{first}-{second}".lower() in lowered:
            return f"{first}-{second}"
        return first + second

    text = _LINE_END_HYPHEN.sub(join, text)
    return text.replace("\ufffe", "")  # any marker not between two word characters
