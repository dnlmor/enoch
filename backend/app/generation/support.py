"""Claim-level support (Milestone 10, step 2): does a cited passage back its sentence?

The citation checks prove that every [S#] names a passage the model was given and that
every number is grounded; they don't prove that the cited passage says what the sentence
says. This module splits a verified answer into claims (sentences or list lines with
their markers) and scores each claim against its cited passages.

Scorers (compared on data/evaluation/support_pairs.json before any is used):
- OverlapScorer: share of the claim's content words found in the cited passages;
- NLIScorer: entailment probability from an NLI cross-encoder, over the whole passage or
  the best single sentence of it, each cited passage alone or all of them joined;
- RelevanceScorer: a reranker's relevance score (relevance, not support: a comparison).

Models load lazily, like the embedder, so importing this module never loads PyTorch.
"""

import math
import re
import threading
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from app.generation.prompts import REASONING_HEADING

_MARKER = re.compile(r"\[\s*S\d+(?:\s*[,;]\s*S\d+)*\s*\]", re.IGNORECASE)
_ID = re.compile(r"S\d+", re.IGNORECASE)
_SENTENCE = re.compile(r"[^\n]+?(?:[.!?](?=\s|$)|(?=\n)|$)")
_LIST_ITEM = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")
# PDF text wraps mid-sentence: a line break joins the next line unless that line starts
# a list item or the previous line ended a sentence or heading.
_WRAP = re.compile(r"(?<![.!?:])\n(?![ \t]*(?:[-*•]|\d+[.)])[ \t])")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n+")
_WORD = re.compile(r"[A-Za-z][A-Za-z'-]+|\d+(?:[.,]\d+)*%?")

# Small English stop-word list for the overlap baseline (function words only).
_STOP = frozenset(
    [
        "a",
        "an",
        "the",
        "and",
        "or",
        "but",
        "if",
        "of",
        "to",
        "in",
        "on",
        "at",
        "by",
        "for",
        "with",
        "from",
        "as",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "being",
        "it",
        "its",
        "this",
        "that",
        "these",
        "those",
        "which",
        "who",
        "whom",
        "whose",
        "what",
        "when",
        "where",
        "why",
        "how",
        "not",
        "no",
        "than",
        "then",
        "so",
        "such",
        "can",
        "could",
        "may",
        "might",
        "must",
        "shall",
        "should",
        "will",
        "would",
        "do",
        "does",
        "did",
        "has",
        "have",
        "had",
        "their",
        "there",
        "they",
        "them",
        "he",
        "she",
        "his",
        "her",
        "we",
        "our",
        "you",
        "your",
        "i",
        "me",
        "my",
        "about",
        "into",
        "over",
        "under",
        "also",
        "more",
        "most",
        "other",
        "some",
        "any",
        "each",
        "both",
        "all",
        "only",
        "very",
        "just",
        "per",
    ]
)


@dataclass(frozen=True)
class Claim:
    text: str  # the sentence without its markers, with a list's lead-in line prefixed
    source_ids: tuple[str, ...]  # e.g. ("S1", "S3"), in the order written
    lead_in: str = ""  # the lead-in prefixed to a list line ("" otherwise)

    @property
    def own_text(self) -> str:
        """The sentence or list line itself, without the lead-in."""
        return self.text.removeprefix(self.lead_in).strip() if self.lead_in else self.text


def extract_claims(answer: str) -> list[Claim]:
    """Cited sentences and list lines of the direct answer (the Reasoning section, which
    is labelled as inference, is left out). A list line inherits its lead-in line
    ("The characteristics include:") so it is a whole statement."""
    direct = answer.split(REASONING_HEADING, 1)[0]
    claims: list[Claim] = []
    lead_in = ""
    for line in direct.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        is_item = bool(_LIST_ITEM.match(stripped))
        if not is_item:
            plain = _clean(stripped)
            lead_in = plain if plain.endswith(":") else ""
        for match in _SENTENCE.finditer(stripped):
            sentence = match.group(0)
            ids = tuple(
                dict.fromkeys(i.upper() for m in _MARKER.findall(sentence) for i in _ID.findall(m))
            )
            if not ids:
                continue
            text = _clean(_LIST_ITEM.sub("", sentence) if is_item else sentence)
            if not text:
                continue
            if is_item and lead_in:
                claims.append(Claim(f"{lead_in} {text}", ids, lead_in))
            else:
                claims.append(Claim(text, ids))
    return claims


def _clean(text: str) -> str:
    text = _MARKER.sub("", text).replace("**", "")
    text = re.sub(r"\s+([.,;:!?])", r"\1", text)
    return re.sub(r"\s{2,}", " ", text).strip()


def passage_sentences(passage: str) -> list[str]:
    """Sentences (and list lines) of a passage, with wrapped PDF lines joined; a decimal
    point is not a sentence end (no space follows it)."""
    joined = _WRAP.sub(" ", passage)
    sentences = [s.strip() for s in _SENTENCE_END.split(joined)]
    return [s for s in sentences if len(s.split()) >= 3] or [passage]


# Runtime check (Option A, 2026-12-20): word overlap only, shown in the answer trace.
# Below this share of content words found in the cited passages, a sentence is marked
# as possibly unsupported: at 0.5, 2% of the supported claims in the 2026-12-20 pairs were
# marked (3 of 160), and 98% of claims cited to another passage of the same answer.
LOW_SUPPORT = 0.5

_FROM_DOCUMENTS = re.compile(r"^\W*from the documents\W*:\s*", re.IGNORECASE)


def _is_card_fact(claim: str, card_facts: str) -> bool:
    core = _FROM_DOCUMENTS.sub("", claim).strip()
    return bool(card_facts and core and core[:60] in card_facts)


_ABSENCE = re.compile(
    r"\b(?:does not|do not|doesn't|don't|did not|not (?:mention|specify|describe|state|say|"
    r"include|give|provide)|no (?:mention|information|details?|data)|only (?:specify|specifies|"
    r"mention|mentions|give|gives|state|states|note|notes)|nothing (?:on|about))\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ClaimSupport:
    text: str
    source_ids: tuple[str, ...]
    score: float | None  # share of content words in the cited passages; None if skipped
    # Why a sentence was not checked: "absence" (says what the documents lack),
    # "calculation" (a number in none of the answer's passages: computed, and checked by
    # the arithmetic and number checks; a number found only in another passage than the
    # cited one is scored, as it points to a wrong citation),
    # "idea" (brainstorm answers), "heading" (a list's lead-in line), "unknown_source".
    skipped: str | None = None

    @property
    def low(self) -> bool:
        return self.score is not None and self.score < LOW_SUPPORT


def check_claims(answer: str, passages: dict[str, str], mode: str) -> list[ClaimSupport]:
    """Word-overlap support for each cited sentence of a verified answer. A list line is
    scored on its own words: its lead-in ("The framework lists seven ... as follows:")
    would dilute the share."""
    from app.generation.calc import numbers_in  # noqa: PLC0415 — keep module light

    results: list[ClaimSupport] = []
    scorer = OverlapScorer()
    in_passages = set().union(*(numbers_in(p) for p in passages.values())) if passages else set()
    card_facts = ""
    if mode == "brainstorm":
        from app.generation.ideas import parse_idea_cards  # noqa: PLC0415

        parsed = parse_idea_cards(answer)
        if parsed:
            card_facts = " ".join(_clean(c.evidence) for c in parsed.cards)
    for claim in extract_claims(answer):
        cited = [passages[i] for i in claim.source_ids if i in passages]
        skipped = None
        if mode == "brainstorm" and not _is_card_fact(claim.text, card_facts):
            # Ideas are Enoch's own; an idea card's "From the documents" line is a fact.
            skipped = "idea"
        elif len(cited) != len(claim.source_ids):
            skipped = "unknown_source"
        elif claim.text.endswith(":"):
            skipped = "heading"
        elif _ABSENCE.search(claim.text):
            skipped = "absence"
        elif numbers_in(claim.own_text) - in_passages:
            skipped = "calculation"
        own = _FROM_DOCUMENTS.sub("", claim.own_text)
        score = None if skipped else scorer.score(own, cited)
        results.append(ClaimSupport(claim.text, claim.source_ids, score, skipped))
    return results


class SupportScorer(Protocol):
    name: str

    def score(self, claim: str, passages: list[str]) -> float:
        """0..1, higher = better supported by the passages."""
        ...


def content_words(text: str) -> set[str]:
    return {w.lower().strip("'-") for w in _WORD.findall(text)} - _STOP


class OverlapScorer:
    name = "overlap"

    def score(self, claim: str, passages: list[str]) -> float:
        words = content_words(claim)
        if not words:
            return 1.0
        available = set().union(*(content_words(p) for p in passages)) if passages else set()
        return len(words & available) / len(words)


Premise = Literal["passage", "sentence", "window"]
Combine = Literal["each", "joined"]


class NLIScorer:
    """Entailment probability of the claim given the cited passage(s).

    `premise`: the whole passage; the best single sentence of it (NLI models were trained
    on short premises); or a "window": the passage's first sentence (it often names the
    company or document) and its sentences sharing the most words with the claim, joined
    in their original order. `combine`: each cited passage alone (the best one counts)
    or all cited passages joined (a sentence may combine facts from two passages)."""

    def __init__(
        self,
        model_name: str,
        premise: Premise = "passage",
        combine: Combine = "each",
        max_length: int = 512,
        max_sentences: int = 5,
    ) -> None:
        self.model_name = model_name
        self.premise = premise
        self.combine = combine
        self.name = f"nli:{model_name.split('/')[-1]}:{premise}:{combine}"
        self._max_length = max_length
        self._max_sentences = max_sentences
        self._model: Any = None
        self._entail = -1
        self._lock = threading.RLock()

    def _load(self) -> Any:
        with self._lock:
            if self._model is None:
                import torch  # noqa: PLC0415 — heavy import, deferred on purpose
                from sentence_transformers import CrossEncoder  # noqa: PLC0415

                device = "mps" if torch.backends.mps.is_available() else "cpu"
                model = CrossEncoder(self.model_name, device=device, max_length=self._max_length)
                labels = {v.lower(): int(k) for k, v in model.config.id2label.items()}
                if "entailment" not in labels:
                    raise RuntimeError(f"{self.model_name} has no 'entailment' label: {labels}")
                self._entail = labels["entailment"]
                self._model = model
        return self._model

    def score(self, claim: str, passages: list[str]) -> float:
        if not passages:
            return 0.0
        groups = ["\n\n".join(passages)] if self.combine == "joined" else list(passages)
        premises: list[str] = []
        for group in groups:
            if self.premise == "passage":
                premises.append(group)
                continue
            # Only the sentences sharing the most words with the claim (cost, focus).
            words = content_words(claim)
            sentences = passage_sentences(group)
            ranked = sorted(sentences, key=lambda t: -len(words & content_words(t)))
            best = ranked[: self._max_sentences]
            if self.premise == "sentence":
                premises += best
            else:
                keep = {sentences[0], *best}
                premises.append(" ".join(t for t in sentences if t in keep))
        model = self._load()
        with self._lock:
            logits = model.predict(
                [(p, claim) for p in premises],
                batch_size=32,
                show_progress_bar=False,
                convert_to_numpy=True,
            )  # raw scores (the models' default activation is the identity)
        return max(_softmax(row)[self._entail] for row in logits)

    def warm_up(self) -> None:
        self.score("warm-up", ["warm-up"])


class RelevanceScorer:
    """A reranker's relevance (sigmoid of its raw score), best cited passage."""

    def __init__(self, reranker: Any) -> None:
        self._reranker = reranker
        self.name = f"relevance:{reranker.model_name.split('/')[-1]}"

    def score(self, claim: str, passages: list[str]) -> float:
        if not passages:
            return 0.0
        raw = self._reranker.score(claim, passages).scores
        return max(1 / (1 + math.exp(-s)) for s in raw)


class MeanScorer:
    """The average of several scorers (word overlap catches a wrong or unrelated passage,
    NLI a changed name or a wrong verdict; on the 2026-12-20 pairs their mean beat both)."""

    def __init__(self, *scorers: SupportScorer) -> None:
        self._scorers = scorers
        self.name = "mean(" + ", ".join(s.name for s in scorers) + ")"

    def score(self, claim: str, passages: list[str]) -> float:
        return sum(s.score(claim, passages) for s in self._scorers) / len(self._scorers)

    def warm_up(self) -> None:
        for s in self._scorers:
            if hasattr(s, "warm_up"):
                s.warm_up()


def _softmax(row: Any) -> list[float]:
    values = [float(v) for v in row]
    top = max(values)
    exps = [math.exp(v - top) for v in values]
    total = sum(exps)
    return [e / total for e in exps]
