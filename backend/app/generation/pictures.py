"""Describing slide pictures with the local model (Milestone 9b-2).

The description becomes part of the slide's passage, after PICTURE_LABEL, so it can be
searched and cited. It is model output, not document text: the label travels with it,
citations built on it are marked, and the answer is flagged for the reader to check the
slide. Numbers in it count as grounded for the number check (Daniel, 2026-12-19), which
is why the prompt asks for labels paired with their values (the first probe listed the
values of a bar chart apart from their days).
"""

import base64
import logging
import re

from app.generation.llm_client import ChatModel, GenerationOptions

logger = logging.getLogger(__name__)

PICTURE_PROMPT = """Describe this picture from a presentation slide so it can be searched.

1. Write out every piece of text you can read in the picture, exactly as written.
2. If it is a chart, table or diagram, pair each label with its value or meaning,
   one pair per line, for example "Mon: 18".
3. End with one or two sentences saying what the picture shows.

Write only what you can see. Do not guess text you cannot read, and do not add facts
that are not in the picture. If there is no text, say so and describe the picture."""

# Generous for a dense chart, small enough to keep one picture to a few seconds.
DESCRIPTION_TOKENS = 400
MAX_DESCRIPTION_CHARS = 1500
_SOURCE_MARKER = re.compile(r"\[\s*S\d+\s*\]", re.IGNORECASE)
_TAG = re.compile(r"</?\s*source\b[^>]*>", re.IGNORECASE)


class PictureDescriber:
    def __init__(self, llm: ChatModel, base: GenerationOptions) -> None:
        self.llm = llm
        self.options = GenerationOptions(
            temperature=0.0,
            num_ctx=base.num_ctx,
            num_predict=DESCRIPTION_TOKENS,
            think=base.think,  # False for qwen3.5; None for models without thinking
            seed=base.seed,
        )

    def describe(self, png: bytes) -> str:
        """The cleaned description; raises LLMUnavailableError if Ollama is unreachable."""
        message = {
            "role": "user",
            "content": PICTURE_PROMPT,
            "images": [base64.b64encode(png).decode("ascii")],
        }
        response = self.llm.chat([message], self.options)
        return clean_description(response.text)


def clean_description(text: str) -> str:
    """Remove anything that could pose as a citation or source block; cap the length."""
    text = _TAG.sub("", _SOURCE_MARKER.sub("", text))
    lines = [" ".join(line.split()) for line in text.splitlines()]
    text = "\n".join(line for line in lines if line)
    if len(text) > MAX_DESCRIPTION_CHARS:
        text = text[:MAX_DESCRIPTION_CHARS].rsplit(" ", 1)[0] + " …"
    return text
