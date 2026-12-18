"""Paragraph- and sentence-aware chunking, measured in embedding-model tokens.

Pages are joined into one text so a chunk can cross a page break; every
chunk keeps the 1-based numbers of all pages it covers. Chunks never exceed
`max_tokens` as counted by the embedding model's own tokenizer, so nothing is
silently truncated at embedding time.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass

from app.ingestion.pdf_parser import PageText

TokenCounter = Callable[[str], int]

PAGE_SEPARATOR = "\n\n"
_PARAGRAPH_BREAK = re.compile(r"\n\s*\n")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


@dataclass(frozen=True)
class ChunkingConfig:
    target_tokens: int = 350
    overlap_tokens: int = 60
    max_tokens: int = 510  # 512 for bge-small minus the [CLS] and [SEP] tokens
    min_tokens: int = 40  # a smaller final chunk is merged into the previous one

    def __post_init__(self) -> None:
        if not 0 <= self.overlap_tokens < self.target_tokens <= self.max_tokens:
            raise ValueError("Need 0 <= overlap_tokens < target_tokens <= max_tokens")


@dataclass(frozen=True)
class Chunk:
    chunk_index: int
    text: str
    page_numbers: list[int]
    token_count: int


@dataclass(frozen=True)
class _Unit:
    """A sentence (or a token window of an over-long sentence) with its position."""

    start: int
    end: int
    page_number: int
    tokens: int
    starts_paragraph: bool


def chunk_pages(
    pages: list[PageText], count_tokens: TokenCounter, config: ChunkingConfig
) -> list[Chunk]:
    text, page_spans = _join_pages(pages)
    units = _split_units(text, page_spans, count_tokens, config.max_tokens)
    groups = _pack(units, config)
    return _build_chunks(text, groups, count_tokens, config)


def chunk_slides(
    slides: list[PageText], count_tokens: TokenCounter, config: ChunkingConfig
) -> list[Chunk]:
    """Presentations (9a): each slide is its own passage, so a citation names one slide.
    A slide longer than `max_tokens` is split as usual; passages never span two slides,
    and a short slide is never merged into its neighbour."""
    chunks: list[Chunk] = []
    for slide in slides:
        if not slide.text.strip():
            continue
        for chunk in chunk_pages([slide], count_tokens, config):
            chunks.append(Chunk(len(chunks), chunk.text, chunk.page_numbers, chunk.token_count))
    return chunks


def _join_pages(pages: list[PageText]) -> tuple[str, list[tuple[int, int, int]]]:
    parts: list[str] = []
    spans: list[tuple[int, int, int]] = []  # (start, end, page_number)
    offset = 0
    for page in pages:
        if not page.text.strip():
            continue
        if parts:
            parts.append(PAGE_SEPARATOR)
            offset += len(PAGE_SEPARATOR)
        parts.append(page.text)
        spans.append((offset, offset + len(page.text), page.page_number))
        offset += len(page.text)
    return "".join(parts), spans


def _page_at(position: int, spans: list[tuple[int, int, int]]) -> int:
    for start, end, page_number in spans:
        if start <= position < end:
            return page_number
    return spans[-1][2]


def _split_units(
    text: str, spans: list[tuple[int, int, int]], count_tokens: TokenCounter, max_tokens: int
) -> list[_Unit]:
    units: list[_Unit] = []
    for p_start, p_end in _segments(text, 0, len(text), _PARAGRAPH_BREAK):
        first = True
        for s_start, s_end in _segments(text, p_start, p_end, _SENTENCE_END):
            for w_start, w_end in _windows(text, s_start, s_end, count_tokens, max_tokens):
                units.append(
                    _Unit(
                        start=w_start,
                        end=w_end,
                        page_number=_page_at(w_start, spans),
                        tokens=count_tokens(text[w_start:w_end]),
                        starts_paragraph=first,
                    )
                )
                first = False
    return units


def _segments(text: str, start: int, end: int, separator: re.Pattern[str]) -> list[tuple[int, int]]:
    """Non-empty (start, end) spans of text[start:end] between separator matches."""
    result: list[tuple[int, int]] = []
    cursor = start
    for match in separator.finditer(text, start, end):
        result.extend(_trimmed(text, cursor, match.start()))
        cursor = match.end()
    result.extend(_trimmed(text, cursor, end))
    return result


def _trimmed(text: str, start: int, end: int) -> list[tuple[int, int]]:
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return [(start, end)] if start < end else []


def _windows(
    text: str, start: int, end: int, count_tokens: TokenCounter, max_tokens: int
) -> list[tuple[int, int]]:
    """Split an over-long sentence at word boundaries so each piece fits max_tokens."""
    if count_tokens(text[start:end]) <= max_tokens:
        return [(start, end)]
    words = [(m.start(), m.end()) for m in re.finditer(r"\S+", text[start:end])]
    pieces: list[tuple[int, int]] = []
    i = 0
    while i < len(words):
        j = i + 1
        while (
            j < len(words)
            and count_tokens(text[start + words[i][0] : start + words[j][1]]) <= max_tokens
        ):
            j += 1
        piece_start, piece_end = start + words[i][0], start + words[j - 1][1]
        if count_tokens(text[piece_start:piece_end]) > max_tokens:
            # A single "word" longer than the limit (e.g. a huge URL): cut by characters.
            piece_end = _cut_to_fit(text, piece_start, piece_end, count_tokens, max_tokens)
            words[i] = (piece_end - start, words[i][1])
            pieces.append((piece_start, piece_end))
            continue
        pieces.append((piece_start, piece_end))
        i = j
    return pieces


def _cut_to_fit(
    text: str, start: int, end: int, count_tokens: TokenCounter, max_tokens: int
) -> int:
    lo, hi = start + 1, end
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if count_tokens(text[start:mid]) <= max_tokens:
            lo = mid
        else:
            hi = mid - 1
    return lo


def _pack(units: list[_Unit], config: ChunkingConfig) -> list[list[_Unit]]:
    groups: list[list[_Unit]] = []
    current: list[_Unit] = []
    tokens = 0
    for unit in units:
        if current:
            over_target = tokens + unit.tokens > config.target_tokens
            # Prefer to end a chunk at a paragraph break once it is reasonably full.
            good_break = unit.starts_paragraph and tokens >= 0.75 * config.target_tokens
            if over_target or good_break:
                groups.append(current)
                current = _overlap_tail(current, config.overlap_tokens)
                tokens = sum(u.tokens for u in current)
                # The overlap must never push the next chunk past the hard limit.
                while current and tokens + unit.tokens > config.max_tokens:
                    tokens -= current.pop(0).tokens
        current.append(unit)
        tokens += unit.tokens
    if current:
        groups.append(current)
    return groups


def _overlap_tail(group: list[_Unit], overlap_tokens: int) -> list[_Unit]:
    tail: list[_Unit] = []
    total = 0
    for unit in reversed(group[1:]):  # never repeat the whole previous chunk
        if total + unit.tokens > overlap_tokens:
            break
        tail.insert(0, unit)
        total += unit.tokens
    return tail


def _build_chunks(
    text: str, groups: list[list[_Unit]], count_tokens: TokenCounter, config: ChunkingConfig
) -> list[Chunk]:
    spans = [(g[0].start, g[-1].end, sorted({u.page_number for u in g})) for g in groups]

    # Merge a tiny trailing chunk into its predecessor when the result still fits.
    if len(spans) > 1:
        last_start, last_end, last_pages = spans[-1]
        prev_start, _, prev_pages = spans[-2]
        if count_tokens(text[last_start:last_end]) < config.min_tokens:
            merged = (prev_start, last_end, sorted(set(prev_pages) | set(last_pages)))
            if count_tokens(text[merged[0] : merged[1]]) <= config.max_tokens:
                spans[-2:] = [merged]

    chunks: list[Chunk] = []
    for start, end, pages in spans:
        chunk_text = text[start:end]
        token_count = count_tokens(chunk_text)
        if token_count > config.max_tokens:  # pragma: no cover — guarded by construction
            raise ValueError("Chunk exceeds max_tokens")
        chunks.append(Chunk(len(chunks), chunk_text, pages, token_count))
    return chunks
