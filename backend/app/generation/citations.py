"""Strict citation validation: an answer must be supported by real retrieved sources.

The model only ever cites source IDs ([S1]..[Sn]); file names and page numbers
are attached by the backend from retrieval, so the model cannot invent them.
"""

import re
from dataclasses import dataclass

from app.generation.prompts import ABSTENTION_MESSAGE, NOT_COVERED_PREFIX, Source

# [S1], [S1, S2], [S1; S3] ...
_CITATION_GROUP = re.compile(r"\[\s*(S\d+(?:\s*[,;]\s*S\d+)*)\s*\]", re.IGNORECASE)
_ID = re.compile(r"S\d+", re.IGNORECASE)


@dataclass(frozen=True)
class ValidatedAnswer:
    text: str
    cited: list[Source]  # in order of first citation
    abstained: bool
    reason: str | None  # why the answer was replaced or withheld
    partial: bool = False  # some parts of the question are not covered by the sources
    not_covered: str | None = None  # the model's description of the missing parts


def validate_answer(raw: str, sources: list[Source]) -> ValidatedAnswer:
    text = raw.strip()
    by_id = {s.source_id: s for s in sources}

    if not text:
        return _abstain("empty_answer")

    # Strict: any unknown source anywhere in the output withholds the answer.
    if any(c not in by_id for c in _cited_ids(text)):
        return _abstain("invalid_citation")

    answered, partial, not_covered = _split_partial(text)
    cited_ids = _cited_ids(answered)
    if not cited_ids:
        # Nothing supported remains (e.g. "I couldn't find X or Y"): full abstention.
        reason = "model_abstained" if partial or _is_abstention(text) else "uncited_answer"
        return _abstain(reason)
    text = answered

    # Normalise "[s1, S2]" to "[S1][S2]" so the UI can link each marker.
    normalised = _CITATION_GROUP.sub(
        lambda m: "".join(f"[{i.upper()}]" for i in _ID.findall(m.group(1))), text
    )
    ordered = list(dict.fromkeys(cited_ids))
    return ValidatedAnswer(
        text=normalised,
        cited=[by_id[i] for i in ordered],
        abstained=False,
        reason=None,
        partial=partial,
        not_covered=not_covered,
    )


# The "not covered" note, wherever the model puts it: on its own line (as asked) or at
# the end of a sentence. It runs to the end of its line.
_NOT_COVERED_NOTE = re.compile(rf"{re.escape(NOT_COVERED_PREFIX)}[ \t]*([^\n]*)", re.IGNORECASE)
# A note that says nothing is missing ("none", "N/A", "all parts are covered").
_EMPTY_NOTE = re.compile(
    r"^\W*(?:none|nothing|n/?a|not applicable|no parts?|"
    r"(?:all|every) parts? (?:is|are|was|were) (?:covered|answered))?\W*$",
    re.IGNORECASE,
)
_INLINE_ABSTENTION = re.compile(
    r"\bI couldn['’]t find this in the selected documents\.?", re.IGNORECASE
)
# Plain-language admissions that part of the question is not in the sources, e.g.
# "The group size is not specified in the provided sources."
_GAP_VERB = (
    r"(?:specified|mentioned|stated|given|provided|reported|included|available|"
    r"described|listed|covered|found|indicated)"
)
_SOURCE_WORD = r"(?:sources?|documents?|context|provided (?:text|material|information))"
_GAP_SENTENCE = re.compile(
    rf"\b(?:is|are|was|were)\s+not\s+{_GAP_VERB}\b[^.!?\n]*\b{_SOURCE_WORD}\b"
    rf"|\b(?:the\s+)?{_SOURCE_WORD}\s+(?:do|does|did)\s+not\s+"
    r"(?:mention|specify|state|say|provide|include|contain|give|report|list|describe|cover)\b",
    re.IGNORECASE,
)
# A sentence ends at . ! or ? followed by whitespace or the end, so "0.95" stays whole.
_SENTENCE = re.compile(r"[^\n]+?(?:[.!?](?=\s|$)|(?=\n)|$)")


def _split_partial(text: str) -> tuple[str, bool, str | None]:
    """Separate the answered part from what the sources do not cover.

    Recognises the requested "Not covered by the documents:" note (on its own line or
    mid-line), the abstention sentence dropped into an answer, and uncited sentences
    saying something is not in the sources. A note that names nothing is ignored.
    """
    notes = [m.group(1).strip() for m in _NOT_COVERED_NOTE.finditer(text)]
    notes = [n for n in notes if not _EMPTY_NOTE.match(n)]
    text = _NOT_COVERED_NOTE.sub("", text)
    partial = bool(notes) or bool(_INLINE_ABSTENTION.search(text))
    text = _INLINE_ABSTENTION.sub("", text)

    gaps: list[str] = []

    def drop_gap(match: re.Match[str]) -> str:
        sentence = match.group(0)
        if _GAP_SENTENCE.search(sentence) and not _cited_ids(sentence):
            gaps.append(sentence.strip())
            return ""
        return sentence

    text = _SENTENCE.sub(drop_gap, text)
    partial = partial or bool(gaps)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    not_covered = "; ".join(notes or gaps) or None
    return text, partial, not_covered


def _cited_ids(text: str) -> list[str]:
    return [
        source_id.upper()
        for group in _CITATION_GROUP.finditer(text)
        for source_id in _ID.findall(group.group(1))
    ]


def _is_abstention(text: str) -> bool:
    simplified = re.sub(r"[^a-z ]", "", text.lower().replace("’", "'").replace("'", ""))
    target = re.sub(r"[^a-z ]", "", ABSTENTION_MESSAGE.lower().replace("'", ""))
    return simplified.strip().startswith(target)


def _abstain(reason: str) -> ValidatedAnswer:
    return ValidatedAnswer(text=ABSTENTION_MESSAGE, cited=[], abstained=True, reason=reason)
