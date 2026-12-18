"""The optional "Beyond your documents" section (Milestone 8d).

Only when the user turns it on, after the grounded answer has passed every check, one
separate call asks the model for its own general knowledge on the question. Its text is
kept apart from the cited answer, never merged into it, never cited, never used as
history or grounding, and shown as unchecked and possibly out of date.
"""

import re

from app.generation.prompts import ABSTENTION_MESSAGE

GENERAL_NUM_PREDICT = 300

GENERAL_SYSTEM_PROMPT = """You add general knowledge to an answer that came from the \
user's own documents. Rules:
1. Answer the question from your own general knowledge, in at most four sentences.
2. Do not repeat what the documents' answer already says; add what it lacks.
3. Say plainly when you are unsure, and never claim your knowledge is current: it has a \
cut-off date and may be out of date.
4. Do not cite sources, do not write markers such as [S1], and do not invent titles, \
authors, links or quotes.
5. If you do not know, reply exactly: I don't know this from general knowledge.
6. Answer in English."""

UNKNOWN = "I don't know this from general knowledge."

_MARKER = re.compile(r"\s*\[\s*S\s*\d+(?:\s*[,;]\s*S?\s*\d+)*\s*\]", re.IGNORECASE)
_SOURCES_LINE = re.compile(r"^\s*(?:sources?|references?)\s*:.*$", re.IGNORECASE | re.MULTILINE)


def build_general_messages(
    question: str, document_answer: str, abstained: bool, earlier_question: str | None = None
) -> list[dict[str, str]]:
    """`earlier_question`: the previous question, so a follow-up ("is it open book?") can
    be understood. Earlier answers are not shown: nothing here becomes grounding."""
    if abstained:
        context = "The user's documents do not answer this question."
    else:
        context = f"What the user's documents say:\n{document_answer}"
    user = f"Question: {question}\n\n{context}\n\nAdd general knowledge beyond the documents."
    if earlier_question:
        user = f"Earlier question in this conversation: {earlier_question}\n\n{user}"
    return [
        {"role": "system", "content": GENERAL_SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ]


def clean_general(text: str) -> tuple[str | None, int]:
    """(text to show, markers removed). Source markers and "Sources:" lines are removed:
    nothing in this section may look cited. The abstention sentence is never shown here."""
    markers = len(_MARKER.findall(text))
    text = _MARKER.sub("", text)
    text = _SOURCES_LINE.sub("", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not text or text == ABSTENTION_MESSAGE:
        return None, markers
    return text, markers
