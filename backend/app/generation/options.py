"""Generation settings. Dependency-free so configuration can import it."""

from dataclasses import dataclass


@dataclass(frozen=True)
class GenerationOptions:
    temperature: float = 0.1
    num_ctx: int = 4096
    num_predict: int = 512
    # Fixed sampling seed for repeatable benchmark runs; None in normal use.
    seed: int | None = None
    # Prompt layout: the question before the sources as well as after them.
    question_first: bool = True
    # Thinking (reasoning) output for models that have it, e.g. qwen3.5: False turns it
    # off, None leaves the model's default and sends nothing (models without thinking).
    think: bool | None = None
    # Judgement questions: list and check the facts first, then judge (Milestone 8b).
    judgement_two_step: bool = True
    # Superlative verdicts ("the most", "the fastest") checked against the other values in
    # the cited passage; a wrong pick gets one retry and is flagged if it stays wrong.
    verdict_check: bool = False
    # Brainstorm answers as idea cards (facts / reasoning / assumptions / what to check).
    idea_cards: bool = False
    # JSON schema the reply must follow (Ollama's `format`); None for free text.
    response_format: dict | None = None
