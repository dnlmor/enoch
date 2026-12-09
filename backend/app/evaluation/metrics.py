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


@dataclass(frozen=True)
class Passage:
    """A retrieved or cited chunk, reduced to what scoring needs."""

    document: str
    pages: tuple[int, ...]


@dataclass(frozen=True)
class Evidence:
    document: str
    pages: tuple[int, ...]


def normalise(text: str) -> str:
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
    return passage.document == evidence.document and bool(set(passage.pages) & set(evidence.pages))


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
