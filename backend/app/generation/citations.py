"""Strict citation validation: an answer must be supported by real retrieved sources.

The model only ever cites source IDs ([S1]..[Sn]); file names and page numbers
are attached by the backend from retrieval, so the model cannot invent them.
"""

import re
from dataclasses import dataclass

from app.generation.calc import (
    NUMBER_TOKEN,
    CalculationError,
    check_written_arithmetic,
    numbers_in,
    render_calculations,
    unsupported_numbers,
)
from app.generation.prompts import (
    ABSTENTION_MESSAGE,
    NOT_COVERED_PREFIX,
    REASONING_HEADING,
    Source,
)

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
    reasoning: bool = False  # the answer has a "Reasoning:" section
    calculations: int = 0  # {{calc}} blocks computed by the backend
    dropped_reasoning: bool = False  # an uncited reasoning section was removed
    detail: str | None = None  # what exactly was wrong, for a repair request to the model
    dropped_sentences: int = 0  # sentences removed for unsupported numbers (last attempt)
    # Nothing before "Reasoning:": the reasoning builds the answer itself (logged and
    # recorded, not withheld; the prompt asks for a direct answer first).
    no_direct_answer: bool = False


def validate_answer(
    raw: str, sources: list[Source], question: str = "", *, drop_unsupported: bool = False
) -> ValidatedAnswer:
    """Checks an answer against its sources. With `drop_unsupported` (the model's last
    attempt), sentences with wrong arithmetic or unsupported numbers are removed instead
    of withholding the whole answer; it is withheld only if nothing cited remains."""
    text = raw.strip()
    by_id = {s.source_id: s for s in sources}

    if not text:
        return _abstain("empty_answer")

    # Strict: any unknown source anywhere in the output withholds the answer.
    if any(c not in by_id for c in _cited_ids(text)):
        return _abstain("invalid_citation")

    # Arithmetic is computed here, from numbers in the sources or the question only.
    grounded = numbers_in(question)
    for source in sources:
        grounded |= numbers_in(source.hit.text)
    try:
        computed = render_calculations(text, grounded)
    except CalculationError as exc:
        if not drop_unsupported:
            return _abstain(exc.reason, str(exc))
        # Last attempt: remove only the sentences whose calculation can't be computed
        # (e.g. a copied placeholder "{{calc: ...}}"), as for wrong arithmetic below.
        text, removed = _drop_sentences(
            text, lambda sentence: not _calculation_ok(sentence, grounded)
        )
        if not removed or not _cited_ids(text):
            return _abstain(exc.reason, str(exc))
        computed = render_calculations(text, grounded)
        pre_dropped = removed
    else:
        pre_dropped = 0
    text = computed.text
    wrong = check_written_arithmetic(text)
    dropped_count = pre_dropped
    if wrong is not None and drop_unsupported:
        text, dropped_count = _drop_sentences(
            text, lambda sentence: check_written_arithmetic(sentence) is not None
        )
        wrong = check_written_arithmetic(text)
        if not _cited_ids(text):
            return _abstain("wrong_calculation", "nothing cited remained after removing sentences")
    if wrong is not None:
        return _abstain("wrong_calculation", f"the calculation {wrong!r} is wrong")
    text, reasoning, dropped = _normalise_reasoning(text)

    if _reasoning_only(text) and _concludes_no_basis(
        _NOT_COVERED_NOTE.sub("", text.split(REASONING_HEADING, 1)[1])
    ):
        # "Reasoning: - No source mentions coaches ... - Therefore, there is no factual
        # basis in the documents ..." (jd-10, 2026-12-21): a refusal, before the partial
        # step turns a trailing gap sentence into a "not covered" note.
        return _abstain("model_abstained", "reasoning only, concluding the documents give no basis")
    answered, partial, not_covered = _split_partial(text)
    no_direct = _reasoning_only(answered)
    if _only_says_not_stated(answered):
        # "The documents do not state whether the exam is open book [S1][S2]." is a
        # refusal even with citations: it cites what the passages lack, not a fact.
        return _abstain("model_abstained")
    cited_ids = _cited_ids(answered)
    if not cited_ids:
        # Nothing supported remains (e.g. "I couldn't find X or Y"): full abstention.
        reason = "model_abstained" if partial or _is_abstention(text) else "uncited_answer"
        return _abstain(reason)
    # Every number in the answer (the "not covered" part may name what is missing) must
    # come from the sources, the question, earlier turns or a calculation shown in the
    # answer: a figure the model made up or misread is caught.
    unsupported = unsupported_numbers(answered, grounded)
    for _attempt in range(3):
        if not unsupported or not drop_unsupported:
            break
        bad = set(unsupported)
        answered, removed = _drop_sentences(
            answered, lambda sentence, bad=bad: any(n in bad for n in _number_tokens(sentence))
        )
        dropped_count += removed
        unsupported = unsupported_numbers(answered, grounded)
    if dropped_count and not _cited_ids(answered):
        return _abstain("ungrounded_number", "nothing cited remained after removing sentences")
    if unsupported:
        listed = ", ".join(dict.fromkeys(unsupported))
        return _abstain(
            "ungrounded_number", f"the number(s) {listed} are not in the sources or the question"
        )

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
        reasoning=reasoning and REASONING_HEADING in normalised,
        calculations=computed.calculations,
        dropped_reasoning=dropped,
        dropped_sentences=dropped_count,
        no_direct_answer=no_direct,
    )


# "Reasoning:", "**Reasoning:**", "## Enoch's reasoning" at the start of a line, on its
# own or followed by the first point ("Reasoning: The total ...").
_REASONING_LINE = re.compile(
    r"^[ \t]*(?:#+[ \t]*)?\**[ \t]*(?:enoch['’]s[ \t]+)?reasoning[ \t]*\**[ \t]*:[ \t]*\**"
    r"|^[ \t]*(?:#+[ \t]*)?\**[ \t]*(?:enoch['’]s[ \t]+)?reasoning[ \t]*\**[ \t]*$",
    re.IGNORECASE | re.MULTILINE,
)


def _normalise_reasoning(text: str) -> tuple[str, bool, bool]:
    """Gives the reasoning section one standard heading line, and removes it when it
    cites nothing: reasoning must build on cited facts. Returns (text, has, dropped)."""
    match = _REASONING_LINE.search(text)
    if not match:
        return text, False, False
    before, after = text[: match.start()].rstrip(), text[match.end() :].strip()
    # A "Not covered" note after the reasoning stays with the answer.
    note = _NOT_COVERED_NOTE.search(after)
    if note:
        reasoning, tail = after[: note.start()].strip(), after[note.start() :]
    else:
        reasoning, tail = after, ""
    if not reasoning:
        return "\n\n".join(p for p in (before, tail) if p), False, False
    if not _cited_ids(reasoning):
        return "\n\n".join(p for p in (before, tail) if p), False, True
    parts = [before, f"{REASONING_HEADING}\n{reasoning}", tail]
    return "\n\n".join(p for p in parts if p), True, False


# The "not covered" note, wherever the model puts it: on its own line (as asked) or at
# the end of a sentence. It runs to the end of its line.
# The note runs to the end of its line, plus any list lines right below it
# ("Not covered by the documents:\n- the chair\n- the venue").
_NOT_COVERED_NOTE = re.compile(
    rf"{re.escape(NOT_COVERED_PREFIX)}[ \t]*([^\n]*)((?:\n[ \t]*[-*•][^\n]*)*)", re.IGNORECASE
)
# A note that says nothing is missing ("none", "N/A", "all parts are covered").
_EMPTY_NOTE = re.compile(
    r"^\W*(?:none|nothing|n/?a|not applicable|no parts?|"
    r"(?:all|every) parts? (?:is|are|was|were) (?:covered|answered))?\W*$",
    re.IGNORECASE,
)
# A note that says nothing is missing and then explains why: "None. The question is
# fully answered by the sources.", "None of the parts of the question were left
# unanswered." ("None of the sources give the exchange rate" is a real gap: kept.)
_NOTHING_MISSING_NOTE = re.compile(
    r"^\W*(?:none|nothing|n/?a)\s*[.,;:!-]"
    r"|^\W*none of the (?:parts|question)\b"
    r"|^\W*no parts? of the question\b"
    r"|(?<!not )\b(?:fully|completely|entirely) (?:answered|addressed|covered)\b"
    # "... not stated directly, but it can be calculated from the figures above";
    # "it must be calculated from the 2025 figure and the growth rate" (rs-10, 9b-2)
    r"|\b(?:can|could|must|has to|have to|needs? to) be "
    r"(?:calculated|computed|derived|worked out|performed|done)\b"
    r"|\b(?:the )?question (?:assumes|specifies|gives|provides)\b"
    r"|\ball (?:the )?(?:requested |required )?(?:information|parts?) (?:is|are) "
    r"(?:present|provided|available|covered|answered)\b",
    re.IGNORECASE,
)
# A note about things the question never asked ("The question does not ask for ...",
# "However, the question only asks for the total, which is covered").
_UNASKED_NOTE = re.compile(
    r"\b(?:question|user)\s+(?:does|did)\s+not\s+ask\b"
    r"|\bnot\s+(?:asked|requested)\s+(?:for|in|by)\b"
    r"|\b(?:question|user)\s+only\s+asks?\b",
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
_CITATION_RUN = re.compile(r"\s*(?:\[S\d+\]\s*)+", re.IGNORECASE)
_GAP_SENTENCE = re.compile(
    rf"\b(?:is|are|was|were)\s+not\s+{_GAP_VERB}\b[^.!?\n]*\b{_SOURCE_WORD}\b"
    rf"|\b(?:the\s+)?{_SOURCE_WORD}\s+(?:do|does|did)\s+not\s+"
    r"(?:mention|specify|state|say|provide|include|contain|give|report|list|describe|cover)\b",
    re.IGNORECASE,
)
# Words that turn "X is not stated" into an answer: "..., but the report says Y [S1]".
_CONTRAST = re.compile(
    r"\b(?:but|however|although|though|while|whereas|except|instead|only|apart)\b|;",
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
    notes = [_note_text(m) for m in _NOT_COVERED_NOTE.finditer(text)]
    notes = [n for n in notes if not _is_empty_note(n)]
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
    # A cited sentence in the direct answer that says part of the question is not in the
    # documents ("The documents do not state how many organisations contributed; they
    # mention ... [S6]") keeps its cited part and still marks the answer partial (ni-18,
    # 2026-12-24: kept as complete after a corrective search). Replay over every
    # recorded answer of 22-24 December: no full-answer lookup matched.
    direct = text.split(REASONING_HEADING, 1)[0]
    for match in _SENTENCE.finditer(direct):
        sentence = match.group(0)
        if _GAP_SENTENCE.search(sentence) and _cited_ids(sentence):
            gaps.append(_CITATION_RUN.sub("", re.split(r";|\bthey only\b", sentence)[0]).strip())
    partial = partial or bool(gaps)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    not_covered = "; ".join(notes or gaps) or None
    return text, partial, not_covered


def _note_text(match: re.Match[str]) -> str:
    items = [match.group(1).strip()] + [
        re.sub(r"^[ \t]*[-*•][ \t]*", "", line).strip()
        for line in match.group(2).split("\n")
        if line.strip()
    ]
    return "; ".join(i.rstrip(";") for i in items if i)


def _number_tokens(text: str) -> list[str]:
    return [m.group(0) for m in NUMBER_TOKEN.finditer(text)]


def _drop_sentences(text: str, is_bad) -> tuple[str, int]:
    """Removes each sentence (or list line) for which `is_bad` is true."""
    removed = 0

    def drop(match: re.Match[str]) -> str:
        nonlocal removed
        if is_bad(match.group(0)):
            removed += 1
            return ""
        return match.group(0)

    text = _SENTENCE.sub(drop, text)
    text = re.sub(r"(?m)^[ \t]*[-*•][ \t]*$\n?", "", text)  # empty list bullets
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip(), removed


# The reasoning's conclusion says the documents give nothing to answer with: "there is
# no factual basis in the documents", "No source mentions coaches", "cannot be
# determined from the sources", or a plain gap sentence ("the sources do not say ...").
_NO_BASIS = re.compile(
    rf"\bno\s+(?:factual\s+|sufficient\s+|such\s+)?(?:basis|information|evidence|data|"
    rf"facts?)\b[^.!?\n]*\b{_SOURCE_WORD}\b"
    rf"|\bno\s+{_SOURCE_WORD}\s+(?:mentions?|gives?|provides?|states?|names?|lists?|says?)\b"
    rf"|\b(?:cannot|can\s*not|can't|could\s+not)\s+be\s+(?:determined|identified|answered|"
    rf"established|judged)\b[^.!?\n]*\b{_SOURCE_WORD}\b",
    re.IGNORECASE,
)


def _reasoning_only(text: str) -> bool:
    """Nothing but markers, punctuation or Enoch's own refusal line before the
    "Reasoning:" heading. ("I couldn't find this in the selected documents." followed by
    reasoning that concludes there is no basis is a refusal twice over: jd-10, run
    refusal-fix, 2026-12-21.)"""
    if REASONING_HEADING not in text:
        return False
    direct = _INLINE_ABSTENTION.sub("", text.split(REASONING_HEADING, 1)[0])
    return not _CITATION_GROUP.sub("", direct).strip(" \n\t.:*-")


def _concludes_no_basis(reasoning: str) -> bool:
    """The reasoning's last point says the documents give no basis for an answer."""
    sentences = [
        m.group(0).strip(" \t-*•") for m in _SENTENCE.finditer(reasoning) if m.group(0).strip()
    ]
    sentences = [s for s in sentences if _CITATION_GROUP.sub("", s).strip(" .")]
    if not sentences:
        return False
    last = sentences[-1]
    return bool(_NO_BASIS.search(last) or _GAP_SENTENCE.search(last)) and not _CONTRAST.search(last)


def _only_says_not_stated(text: str) -> bool:
    """True when every sentence only says the sources lack something (cited or not), with
    nothing they do say. An answer with a reasoning section is never treated this way."""
    if REASONING_HEADING in text:
        return False
    sentences = [m.group(0).strip() for m in _SENTENCE.finditer(text)]
    sentences = [s for s in sentences if _CITATION_GROUP.sub("", s).strip(" .")]
    return bool(sentences) and all(
        _GAP_SENTENCE.search(s) and not _CONTRAST.search(s) for s in sentences
    )


def _calculation_ok(sentence: str, grounded) -> bool:
    try:
        render_calculations(sentence, grounded)
    except CalculationError:
        return False
    return True


def _is_empty_note(note: str) -> bool:
    return bool(
        _EMPTY_NOTE.match(note) or _NOTHING_MISSING_NOTE.search(note) or _UNASKED_NOTE.search(note)
    )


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


def _abstain(reason: str, detail: str | None = None) -> ValidatedAnswer:
    return ValidatedAnswer(
        text=ABSTENTION_MESSAGE, cited=[], abstained=True, reason=reason, detail=detail
    )
