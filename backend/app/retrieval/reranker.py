"""Cross-encoder reranking (Milestone 10, advanced RAG step 1).

A cross-encoder reads the question and one passage together and scores how well the
passage answers it. That is slower than comparing embeddings, so it only re-scores the
best candidates of the merged vector + keyword ranking.

The model is loaded lazily, once per process, so importing the app (and running unit
tests) never loads PyTorch. Off unless RERANKER_MODEL is set.
"""

import logging
import threading
import time
from dataclasses import dataclass
from typing import Any, Protocol

logger = logging.getLogger(__name__)

# Short names accepted by the eval's --reranker option (and by RERANKER_MODEL).
RERANKER_ALIASES = {
    "minilm": "cross-encoder/ms-marco-MiniLM-L6-v2",  # Apache-2.0, 22.7M parameters
    "bge": "BAAI/bge-reranker-base",  # MIT, 0.3B parameters, English and Chinese
}

# Both models were trained on inputs of at most 512 tokens (question + passage).
DEFAULT_MAX_LENGTH = 512


def resolve_reranker_name(name: str) -> str:
    """An alias ("minilm", "bge") or a Hugging Face model id; "" or "none" means off."""
    name = name.strip()
    if name.lower() in ("", "none", "off"):
        return ""
    return RERANKER_ALIASES.get(name.lower(), name)


@dataclass(frozen=True)
class RerankScores:
    scores: list[float]  # one per passage, higher = more relevant (raw model output)
    truncated: int  # pairs longer than the model's limit (the passage end was cut)


class Reranker(Protocol):
    model_name: str

    def score(self, question: str, passages: list[str]) -> RerankScores: ...

    def warm_up(self) -> None: ...


class CrossEncoderReranker:
    def __init__(
        self, model_name: str, max_length: int = DEFAULT_MAX_LENGTH, batch_size: int = 32
    ) -> None:
        self.model_name = model_name
        self._max_length = max_length
        self._batch_size = batch_size
        self._model: Any = None
        self._lock = threading.RLock()  # shared by request threads and warm-up

    def _load(self) -> Any:
        with self._lock:
            if self._model is None:
                import torch  # noqa: PLC0415 — heavy import, deferred on purpose
                from sentence_transformers import CrossEncoder  # noqa: PLC0415

                device = "mps" if torch.backends.mps.is_available() else "cpu"
                kwargs = {"device": device, "max_length": self._max_length}
                try:
                    # Use the cached copy without contacting Hugging Face.
                    model = CrossEncoder(self.model_name, local_files_only=True, **kwargs)
                except OSError:
                    logger.info("Downloading reranker %s (first run)", self.model_name)
                    model = CrossEncoder(self.model_name, **kwargs)
                logger.info("Loaded reranker %s on %s", self.model_name, device)
                self._model = model
        return self._model

    def _count_truncated(self, model: Any, question: str, passages: list[str]) -> int:
        tokenizer = model.tokenizer
        # verbose=False: measuring a too-long pair is the point, so no length warning.
        lengths = [
            len(tokenizer(question, p, truncation=False, verbose=False)["input_ids"])
            for p in passages
        ]
        return sum(1 for n in lengths if n > self._max_length)

    def score(self, question: str, passages: list[str]) -> RerankScores:
        if not passages:
            return RerankScores([], 0)
        model = self._load()
        with self._lock:
            truncated = self._count_truncated(model, question, passages)
            raw = model.predict(
                [(question, p) for p in passages],
                batch_size=self._batch_size,
                show_progress_bar=False,
                convert_to_numpy=True,
            )
        return RerankScores([float(s) for s in raw], truncated)

    def warm_up(self) -> None:
        started = time.perf_counter()
        self.score("warm-up", ["warm-up"])
        logger.info("Reranker warm (%.1f s)", time.perf_counter() - started)
