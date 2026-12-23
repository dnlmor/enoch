"""Verdict check (Milestone 10): does a "most / highest / fastest" claim match its numbers?

The model can cite the right figures and still pick the wrong one ("The final exam counts
the most, 35 percent" when the cited passage lists the group project at 40 percent; "May
had the most swims, 1720" above "June = 1905"). Like the arithmetic check, this is done in
code, with no model call.

For each cited sentence of the direct answer that claims a maximum or a minimum and
states a number found in a cited passage, the number's comparable neighbours in that
passage are found: in the same sentence or list of the passage, numbers with the same unit
after them ("40 percent", "3 gold") or the same sign before them ("June = 1905"), or, for
"fastest" and "slowest", the other times. If one of them beats the claimed number, the
verdict contradicts the evidence.
"""

import re
from dataclasses import dataclass

from app.generation.prompts import REASONING_HEADING

_MARKER = re.compile(r"\[\s*S\d+(?:\s*[,;]\s*S\d+)*\s*\]", re.IGNORECASE)
_ID = re.compile(r"S\d+", re.IGNORECASE)
_SENTENCE = re.compile(r"[^\n]+?(?:[.!?](?=\s|$)|(?=\n)|$)")
# Highest / lowest. "fastest" and "slowest" compare times (lower = faster).
_MAX = re.compile(
    r"\b(?:most|highest|largest|biggest|greatest|busiest|maximum|peak)\b", re.IGNORECASE
)
_MIN = re.compile(r"\b(?:least|lowest|smallest|fewest|minimum|cheapest)\b", re.IGNORECASE)
_FAST = re.compile(r"\b(?:fastest|quickest)\b", re.IGNORECASE)
_SLOW = re.compile(r"\bslowest\b", re.IGNORECASE)
_NUMBER = re.compile(r"(?<![\w.:])(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?(?![\w:])")
_TIME = re.compile(r"(?<![\w.:])(?:(\d+):)?(\d{1,2}\.\d{2})(?![\w.:])")
_UNIT_AFTER = re.compile(r"\s*(%|[A-Za-z]+)")
_SIGN_BEFORE = re.compile(r"([=:])\s*$")
# A passage "sentence" ends at . ! ? followed by a capital (but not after a list number
# such as "1."), or at a blank line.
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z-])|\n\s*\n")
_LIST_NUMBER_END = re.compile(r"(?:^|\s)\d{1,2}\.$")
# A rival labelled as a total is not a competitor ("69.8 million euros" in all).
_TOTAL = re.compile(r"\b(?:total|overall|combined|altogether|in all|sum|whole)\b", re.I)
# A year in the claim ("in 2025") is a date, not the compared value; "with 1905" is not.
_YEAR_IN_CLAIM = re.compile(r"\b(?:in|since|by|from|to|until|of|year)\s+$", re.I)


@dataclass(frozen=True)
class VerdictProblem:
    sentence: str  # the claim, as written in the answer
    claimed: str  # the number the claim gives
    better: str  # a comparable number in the cited passage that beats it
    context: str  # a few words around that number in the passage

    def describe(self) -> str:
        return (
            f'the answer says "{self.sentence}", but the cited passage also gives '
            f'{self.better} ("{self.context}")'
        )


def _value(text: str) -> float:
    return float(text.replace(",", ""))


def _time_seconds(match: re.Match[str]) -> float:
    minutes = int(match.group(1)) if match.group(1) else 0
    return minutes * 60 + float(match.group(2))


def _segments(passage: str) -> list[str]:
    joined = re.sub(r"(?<!\n)\n(?!\n)", " ", passage)  # rejoin wrapped lines
    parts: list[str] = []
    start = 0
    for m in _SENTENCE_END.finditer(joined):
        if _LIST_NUMBER_END.search(joined[start : m.start()]):
            continue  # "1. Mateo Varga": a list number, not a sentence end
        parts.append(joined[start : m.start()])
        start = m.end()
    parts.append(joined[start:])
    return [" ".join(p.split()) for p in parts if p.strip()]


_NOT_UNITS = {"and", "or", "in", "of", "the", "to", "from", "a", "an", "at", "on", "by", "for"}


_LABEL = re.compile(r"([A-Za-z][\w'’-]*)\s*[=:]?\s*$")


def _label_before(segment: str, index: int) -> str | None:
    """The word just before a number ("France" in "France: 41.2"), lower-cased."""
    m = _LABEL.search(segment[max(0, index - 40) : index])
    return m.group(1).lower() if m else None


def _numbers_like(segment: str, claimed: str) -> list[tuple[str, float, str]]:
    """Numbers in `segment` comparable to the occurrence of `claimed` in it."""
    at = re.search(rf"(?<![\w.:,]){re.escape(claimed)}(?![\w:]|\.\d|,\d)", segment)
    if not at:
        return []
    after = _UNIT_AFTER.match(segment, at.end())
    unit = after.group(1).lower() if after else None
    before = _SIGN_BEFORE.search(segment[: at.start()])
    sign = before.group(1) if before else None
    label = _label_before(segment, at.start())
    found = []
    for m in _NUMBER.finditer(segment):
        text = m.group(0)
        if m.start() == at.start():
            continue
        m_after = _UNIT_AFTER.match(segment, m.end())
        m_unit = m_after.group(1).lower() if m_after else None
        m_sign = _SIGN_BEFORE.search(segment[: m.start()])
        same_unit = unit and m_unit == unit and unit not in _NOT_UNITS
        same_sign = sign and m_sign and m_sign.group(1) == sign
        is_total = _TOTAL.search(segment[max(0, m.start() - 30) : m.start()])
        # The same label ("France: 39.0" and "France: 41.2") is the same thing in
        # another period or table, not a competitor.
        same_thing = label is not None and _label_before(segment, m.start()) == label
        if (same_unit or same_sign) and not is_total and not same_thing:
            context = segment[max(0, m.start() - 30) : m.end() + 12].strip()
            found.append((text, _value(text), context))
    return found


def _times_in(segment: str) -> list[tuple[str, float, str]]:
    return [
        (m.group(0), _time_seconds(m), segment[max(0, m.start() - 40) : m.end()].strip())
        for m in _TIME.finditer(segment)
    ]


def check_verdicts(answer: str, passages: dict[str, str]) -> list[VerdictProblem]:
    """Superlative claims in the direct answer that a cited passage contradicts."""
    direct = answer.split(REASONING_HEADING, 1)[0]
    problems: list[VerdictProblem] = []
    for match in _SENTENCE.finditer(direct):
        sentence = match.group(0).strip()
        ids = {i.upper() for m in _MARKER.findall(sentence) for i in _ID.findall(m)}
        if not ids:
            continue
        plain = _MARKER.sub("", sentence).strip()
        wants = (
            "time_min"
            if _FAST.search(plain)
            else "time_max"
            if _SLOW.search(plain)
            else "max"
            if _MAX.search(plain)
            else "min"
            if _MIN.search(plain)
            else None
        )
        if wants is None:
            continue
        cited = [passages[i] for i in sorted(ids) if i in passages]
        problem = (
            _check_times(plain, cited, wants)
            if wants.startswith("time")
            else _check_values(plain, cited, wants)
        )
        if problem:
            problems.append(problem)
    return problems


def _check_values(sentence: str, cited: list[str], wants: str) -> VerdictProblem | None:
    for m in _NUMBER.finditer(sentence):
        claimed = m.group(0)
        if re.fullmatch(r"(19|20)\d\d", claimed) and _YEAR_IN_CLAIM.search(sentence[: m.start()]):
            continue
        value = _value(claimed)
        for passage in cited:
            for segment in _segments(passage):
                rivals = _numbers_like(segment, claimed)
                if not rivals:
                    continue
                beaten = [r for r in rivals if (r[1] > value if wants == "max" else r[1] < value)]
                if beaten:
                    best = (
                        max(beaten, key=lambda r: r[1])
                        if wants == "max"
                        else min(beaten, key=lambda r: r[1])
                    )
                    return VerdictProblem(sentence, claimed, best[0], best[2])
                return None  # the claimed number has rivals and wins: consistent
    return None


def _check_times(sentence: str, cited: list[str], wants: str) -> VerdictProblem | None:
    claim = _TIME.search(sentence)
    if not claim:
        return None
    value = _time_seconds(claim)
    for passage in cited:
        for segment in _segments(passage):
            times = _times_in(segment)
            if not any(t[0] == claim.group(0) for t in times):
                continue
            others = [t for t in times if t[0] != claim.group(0)]
            beaten = [t for t in others if (t[1] < value if wants == "time_min" else t[1] > value)]
            if beaten:
                best = (
                    min(beaten, key=lambda t: t[1])
                    if wants == "time_min"
                    else max(beaten, key=lambda t: t[1])
                )
                return VerdictProblem(sentence, claim.group(0), best[0], best[2])
            return None
    return None
