"""Idea cards: brainstorm answers written as separate ideas, each saying what comes from
the documents, what is Enoch's reasoning, what it assumes and what to check.

The model writes the cards as plain text (see IDEA_CARDS_HINT); the answer is stored as
text and the UI parses it the same way (frontend/src/lib/ideas.ts). Parsing here is for
the evaluation and the support check. An answer that does not follow the shape is shown
as ordinary text."""

import re
from dataclasses import dataclass, field

# "Idea: title", "**For:** title", "### Against: title", "1. Idea: title".
_CARD = re.compile(
    r"^[ \t]*(?:#+[ \t]*|[-*•][ \t]+|\d+[.)][ \t]+)?\**[ \t]*(idea|for|against)[ \t]*\**[ \t]*:"
    r"[ \t]*\**[ \t]*(.*?)[ \t]*\**[ \t]*$",
    re.IGNORECASE | re.MULTILINE,
)
_FIELD = re.compile(
    r"^[ \t]*(?:[-*•][ \t]+)?\**[ \t]*(from the documents|why|assumes|to check)[ \t]*\**[ \t]*:"
    r"[ \t]*\**[ \t]*",
    re.IGNORECASE,
)
_CITATION = re.compile(r"\[S\d+\]", re.IGNORECASE)
_NOTHING = re.compile(r"^\W*(?:none|nothing|n/?a|-+)?\W*$", re.IGNORECASE)
FIELDS = {"from the documents": "evidence", "why": "why", "assumes": "assumes", "to check": "check"}


@dataclass
class IdeaCard:
    kind: str  # "idea", "for" or "against"
    title: str
    evidence: str = ""  # facts from the documents, cited
    why: str = ""  # Enoch's reasoning from those facts
    assumes: str = ""  # what the documents don't say
    check: str = ""  # what to find out before acting on it
    extra: list[str] = field(default_factory=list)  # lines outside any field


@dataclass
class IdeaCards:
    intro: str
    cards: list[IdeaCard]


def parse_idea_cards(text: str) -> IdeaCards | None:
    """The cards in an answer, or None when it is not (validly) written as cards: at
    least two cards, every card titled, and at least two citing facts from the documents
    (an argument the documents give nothing for, said so, is kept as a card)."""
    starts = list(_CARD.finditer(text))
    if len(starts) < 2:
        return None
    cards = []
    for n, start in enumerate(starts):
        end = starts[n + 1].start() if n + 1 < len(starts) else len(text)
        # A citation in the title ("Easy returns [S2]") belongs to the facts below it.
        title = re.sub(r"\s*\[S\d+\]", "", start.group(2), flags=re.IGNORECASE)
        card = IdeaCard(kind=start.group(1).lower(), title=title.strip(" .*"))
        current: str | None = None
        for line in text[start.end() : end].splitlines():
            if not line.strip():
                continue
            m = _FIELD.match(line)
            if m:
                current = FIELDS[m.group(1).lower()]
                setattr(card, current, line[m.end() :].strip())
            elif current:
                setattr(card, current, f"{getattr(card, current)} {line.strip()}".strip())
            else:
                card.extra.append(line.strip())
        if not card.title:
            return None
        if not _CITATION.search(card.evidence) and _NOTHING.match(card.evidence):
            card.evidence = ""  # "From the documents: None"
        cards.append(card)
    if sum(1 for c in cards if _CITATION.search(c.evidence)) < 2:
        return None
    return IdeaCards(intro=text[: starts[0].start()].strip(), cards=cards)
