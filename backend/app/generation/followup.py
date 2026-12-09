"""Follow-up questions: turning "what about the second one?" into something searchable.

Two modes, compared on the benchmark:

- "rewrite": one short extra model call rewrites the latest question as a standalone
  question, using the conversation so far. Search and the answer prompt both use it.
- "context": no extra call. Search uses the previous question together with the
  latest one, and the answer prompt shows the last turns of the conversation.

Earlier answers are context only: they are never a source. Their [S#] markers are
removed so the model cannot cite a source from another turn, and every turn searches
the documents again.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace

from app.generation.llm_client import ChatModel, GenerationOptions

MAX_HISTORY_ANSWER_CHARS = 500
MAX_STANDALONE_CHARS = 500
_MARKERS = re.compile(r"\s*\[S\d+\]")

REWRITE_SYSTEM_PROMPT = """You rewrite the user's latest question so that it can be \
understood without the conversation before it.

Rules:
1. Replace references such as "it", "they", "that framework" or "the second one" with \
what they refer to in the conversation.
2. Keep the user's own words and meaning; do not add new topics or details.
3. If the question is already self-contained, return it unchanged.
4. Do not answer the question. Output only the rewritten question, on one line."""


@dataclass(frozen=True)
class Turn:
    question: str
    answer: str


def _clean_answer(answer: str) -> str:
    text = " ".join(_MARKERS.sub("", answer).split())
    if len(text) > MAX_HISTORY_ANSWER_CHARS:
        text = text[:MAX_HISTORY_ANSWER_CHARS].rsplit(" ", 1)[0] + " …"
    return text


def render_history(history: Sequence[Turn]) -> str:
    lines = [f"User: {t.question}\nEnoch: {_clean_answer(t.answer)}" for t in history]
    return "\n\n".join(lines)


def rewrite_question(
    llm: ChatModel, history: Sequence[Turn], question: str, options: GenerationOptions
) -> str:
    """The latest question as a standalone question; the original if rewriting fails."""
    if not history:
        return question
    messages = [
        {"role": "system", "content": REWRITE_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                f"Conversation so far:\n{render_history(history)}\n\n"
                f"Latest question: {question}\n\nRewritten question:"
            ),
        },
    ]
    response = llm.chat(messages, replace(options, temperature=0.0, num_predict=96))
    return sanitize_rewrite(response.text, question)


def sanitize_rewrite(text: str, fallback: str) -> str:
    lines = [line.strip() for line in text.strip().splitlines() if line.strip()]
    if not lines:
        return fallback
    candidate = re.sub(r"^(rewritten question|question)\s*:\s*", "", lines[0], flags=re.I)
    candidate = candidate.strip().strip("\"'“”").strip()
    if not candidate or len(candidate) > MAX_STANDALONE_CHARS:
        return fallback
    return candidate


def context_search_query(history: Sequence[Turn], question: str) -> str:
    """No-extra-call mode: search with the previous question and the latest one."""
    return f"{history[-1].question} {question}" if history else question
