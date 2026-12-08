"""Strict citation validation: an answer must be supported by real retrieved sources.

The model only ever cites source IDs ([S1]..[Sn]); file names and page numbers
are attached by the backend from retrieval, so the model cannot invent them.
"""

import re
from dataclasses import dataclass

from app.generation.prompts import ABSTENTION_MESSAGE, Source

# [S1], [S1, S2], [S1; S3] ...
_CITATION_GROUP = re.compile(r"\[\s*(S\d+(?:\s*[,;]\s*S\d+)*)\s*\]", re.IGNORECASE)
_ID = re.compile(r"S\d+", re.IGNORECASE)


@dataclass(frozen=True)
class ValidatedAnswer:
    text: str
    cited: list[Source]  # in order of first citation
    abstained: bool
    reason: str | None  # why the answer was replaced or withheld


def validate_answer(raw: str, sources: list[Source]) -> ValidatedAnswer:
    text = raw.strip()
    by_id = {s.source_id: s for s in sources}

    if not text:
        return _abstain("empty_answer")
    if _is_abstention(text):
        return _abstain("model_abstained")

    cited_ids: list[str] = []
    for group in _CITATION_GROUP.finditer(text):
        for source_id in _ID.findall(group.group(1)):
            cited_ids.append(source_id.upper())

    invalid = [c for c in cited_ids if c not in by_id]
    if invalid:
        return _abstain("invalid_citation")
    if not cited_ids:
        return _abstain("uncited_answer")

    # Normalise "[s1, S2]" to "[S1][S2]" so the UI can link each marker.
    normalised = _CITATION_GROUP.sub(
        lambda m: "".join(f"[{i.upper()}]" for i in _ID.findall(m.group(1))), text
    )
    ordered = list(dict.fromkeys(cited_ids))
    return ValidatedAnswer(
        text=normalised, cited=[by_id[i] for i in ordered], abstained=False, reason=None
    )


def _is_abstention(text: str) -> bool:
    simplified = re.sub(r"[^a-z ]", "", text.lower().replace("’", "'").replace("'", ""))
    target = re.sub(r"[^a-z ]", "", ABSTENTION_MESSAGE.lower().replace("'", ""))
    return simplified.strip().startswith(target)


def _abstain(reason: str) -> ValidatedAnswer:
    return ValidatedAnswer(text=ABSTENTION_MESSAGE, cited=[], abstained=True, reason=reason)
