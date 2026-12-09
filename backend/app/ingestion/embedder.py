"""Local sentence embeddings with BAAI/bge-small-en-v1.5 (384 dimensions).

The model is loaded lazily, once per process, on the first document that
needs it, so importing the app (and running unit tests) never loads PyTorch.
"""

import logging
import threading
import time
from typing import Any, Protocol

logger = logging.getLogger(__name__)

# Recommended by the BGE model card for short retrieval queries (not for passages).
BGE_QUERY_INSTRUCTION = "Represent this sentence for searching relevant passages: "


class Embedder(Protocol):
    model_name: str
    dimension: int

    def warm_up(self) -> None:
        """Load the model and run one tiny query so later calls are fast."""
        started = time.perf_counter()
        self.embed_query("warm-up")
        logger.info("Embedding model warm (%.1f s)", time.perf_counter() - started)

    def count_tokens(self, text: str) -> int: ...

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class SentenceTransformerEmbedder:
    dimension = 384

    def __init__(self, model_name: str, batch_size: int = 32) -> None:
        self.model_name = model_name
        self._batch_size = batch_size
        self._model: Any = None
        # Re-entrant: count_tokens/encode load the model under the same lock.
        # The tokenizer and model are shared by background tasks and warm-up.
        self._lock = threading.RLock()

    def _load(self) -> Any:
        with self._lock:
            if self._model is None:
                import torch  # noqa: PLC0415 — heavy import, deferred on purpose
                from sentence_transformers import SentenceTransformer  # noqa: PLC0415

                device = "mps" if torch.backends.mps.is_available() else "cpu"
                try:
                    # Use the cached copy without contacting Hugging Face.
                    model = SentenceTransformer(
                        self.model_name, device=device, local_files_only=True
                    )
                except OSError:
                    # First run on this machine: download once, then it stays cached.
                    logger.info("Downloading embedding model %s (first run)", self.model_name)
                    model = SentenceTransformer(self.model_name, device=device)
                if model.get_embedding_dimension() != self.dimension:
                    raise RuntimeError("Embedding dimension does not match the database column")
                logger.info("Loaded embedding model %s on %s", self.model_name, device)
                self._model = model
        return self._model

    def warm_up(self) -> None:
        """Load the model and run one tiny query so later calls are fast."""
        started = time.perf_counter()
        self.embed_query("warm-up")
        logger.info("Embedding model warm (%.1f s)", time.perf_counter() - started)

    def count_tokens(self, text: str) -> int:
        tokenizer = self._load().tokenizer
        with self._lock:
            return len(tokenizer(text, add_special_tokens=False)["input_ids"])

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        model = self._load()
        with self._lock:  # the model is shared between background tasks
            vectors = model.encode(
                texts,
                batch_size=self._batch_size,
                normalize_embeddings=True,
                convert_to_numpy=True,
                show_progress_bar=False,
            )
        return [v.tolist() for v in vectors]

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([BGE_QUERY_INSTRUCTION + text])[0]
