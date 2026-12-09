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
