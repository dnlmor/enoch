"""Pure scoring functions for the benchmark. No I/O, so they are unit-tested directly.

Terminology
  evidence group: one (document, pages) pair an answer needs. A multi-part question
                  has one group per part; a passage "covers" a group if it comes from
                  that document and shares at least one page with it.
  fact:           a list of acceptable spellings; matched if any spelling appears in
                  the answer (after normalisation, on word boundaries).

Fact matching is lexical, so it can miss a correct paraphrase ("a quarter" for "25
percent") and cannot judge whether a sentence is actually supported. Treat fact recall
as a lower bound and review disagreements by hand.
"""

import re
import statistics
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

_DIGIT_GROUP = re.compile(r"(?<=\d)[,  ](?=\d{3}\b)")
_NON_WORD = re.compile(r"[^\w.%\s-]")
_SPACES = re.compile(r"\s+")
_LINE_END_HYPHEN = re.compile("\ufffe\\s*")


@dataclass(frozen=True)
class Passage:
    """A retrieved or cited chunk, reduced to what scoring needs."""

    document: str
    pages: tuple[int, ...]
    text: str = ""


@dataclass(frozen=True)
class Evidence:
    document: str
    pages: tuple[int, ...]
    # Strict scoring: the passage must also contain one of these facts (each a tuple of
    # accepted spellings). Empty = page-level scoring only.
    anchors: tuple[tuple[str, ...], ...] = ()


def normalise(text: str) -> str:
    # PDFium marks a word hyphenated at a line end with U+FFFE; rejoin it for matching.
    text = _LINE_END_HYPHEN.sub("", text)
    text = text.lower().replace("’", "'")
    text = re.sub(r"[‐-―]", "-", text)
    text = _DIGIT_GROUP.sub("", text)  # 214,000 -> 214000
    text = text.replace("%", " percent")
    text = _NON_WORD.sub(" ", text)
    return _SPACES.sub(" ", text).strip()


def contains(haystack: str, needle: str) -> bool:
    """Whole-word match of a normalised needle (so "7" does not match "7.3")."""
    pattern = r"(?<![\w.])" + re.escape(normalise(needle)) + r"(?![\w]|\.\d)"
    return re.search(pattern, normalise(haystack)) is not None


def covers(passage: Passage, evidence: Evidence) -> bool:
    """Same document, a shared page, and (when anchors are set) one of the facts."""
    if passage.document != evidence.document or not set(passage.pages) & set(evidence.pages):
        return False
    if not evidence.anchors:
        return True
    return any(contains(passage.text, alt) for anchor in evidence.anchors for alt in anchor)


def anchor_evidence(
    evidence: Evidence, facts: Sequence[Sequence[str]], page_texts: dict[int, str]
) -> Evidence:
    """Attach as anchors the facts that actually appear on this evidence's pages."""
    text = " ".join(page_texts.get(n, "") for n in evidence.pages)
    anchors = tuple(tuple(f) for f in facts if any(contains(text, alt) for alt in f))
    return Evidence(evidence.document, evidence.pages, anchors)


def evidence_recall(passages: Sequence[Passage], evidence: Sequence[Evidence]) -> float:
    """Share of evidence groups covered by at least one passage."""
    if not evidence:
        return 0.0
    found = sum(any(covers(p, e) for p in passages) for e in evidence)
    return found / len(evidence)


def reciprocal_rank(ranked: Sequence[Passage], evidence: Sequence[Evidence]) -> float:
    for rank, passage in enumerate(ranked, start=1):
        if any(covers(passage, e) for e in evidence):
            return 1.0 / rank
    return 0.0


def citation_precision(cited: Sequence[Passage], evidence: Sequence[Evidence]) -> float | None:
    """Share of cited passages that come from expected evidence. None if nothing cited."""
    if not cited:
        return None
    return sum(any(covers(c, e) for e in evidence) for c in cited) / len(cited)


def fact_recall(answer: str, facts: Sequence[Sequence[str]]) -> float:
    if not facts:
        return 0.0
    return sum(any(contains(answer, alt) for alt in fact) for fact in facts) / len(facts)


def forbidden_hits(answer: str, forbidden: Iterable[str]) -> list[str]:
    return [f for f in forbidden if contains(answer, f)]


def percentile(values: Sequence[float], q: float) -> float | None:
    """Nearest-rank percentile; None for an empty list."""
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, round(q * (len(ordered) - 1))))
    return ordered[index]


def mean(values: Iterable[float | None]) -> float | None:
    kept = [v for v in values if v is not None]
    return statistics.fmean(kept) if kept else None
