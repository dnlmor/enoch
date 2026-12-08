"""Generation settings. Dependency-free so configuration can import it."""

from dataclasses import dataclass


@dataclass(frozen=True)
class GenerationOptions:
    temperature: float = 0.1
    num_ctx: int = 4096
    num_predict: int = 512
