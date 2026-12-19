"""Minimal Ollama chat client (local LLM, no API billing).

Talks to Ollama's /api/chat with stream=false. Streaming arrives with the
chat UI in Milestone 6.
"""

import logging
import re
from dataclasses import dataclass
from typing import Any, Protocol

import httpx2

from app.generation.options import GenerationOptions

__all__ = ["GenerationOptions", "LLMResponse", "LLMUnavailableError", "OllamaClient"]

logger = logging.getLogger(__name__)

_THINK_BLOCK = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_DANGLING_THINK = re.compile(r"^.*?</think>", re.DOTALL | re.IGNORECASE)


class LLMUnavailableError(RuntimeError):
    """Ollama is not running, timed out, or the model is not pulled."""


@dataclass(frozen=True)
class LLMResponse:
    text: str
    prompt_tokens: int | None
    completion_tokens: int | None
    duration_ms: float | None
    # Time spent reading the prompt (prefill) and writing the answer (decode).
    prompt_eval_ms: float | None = None
    eval_ms: float | None = None
    # The answer stopped at num_predict ("length" in Ollama's done_reason): it is cut off.
    truncated: bool = False


class ChatModel(Protocol):
    model_name: str

    def chat(self, messages: list[dict[str, Any]], options: GenerationOptions) -> LLMResponse: ...


def strip_thinking(text: str) -> str:
    """Remove reasoning blocks some Qwen builds emit, even without an opening tag."""
    text = _THINK_BLOCK.sub("", text)
    if "</think>" in text.lower():
        text = _DANGLING_THINK.sub("", text)
    return text.strip()


def _ms(nanoseconds: object) -> float | None:
    return nanoseconds / 1e6 if isinstance(nanoseconds, (int, float)) and nanoseconds else None


class OllamaClient:
    def __init__(
        self,
        base_url: str,
        model_name: str,
        timeout_seconds: float = 120.0,
        transport: httpx2.BaseTransport | None = None,
    ) -> None:
        self.model_name = model_name
        self._client = httpx2.Client(
            base_url=base_url,
            timeout=httpx2.Timeout(timeout_seconds, connect=5.0),
            transport=transport,
        )

    def chat(self, messages: list[dict[str, Any]], options: GenerationOptions) -> LLMResponse:
        payload = {
            "model": self.model_name,
            "messages": messages,
            "stream": False,
            "options": {
                "temperature": options.temperature,
                "num_ctx": options.num_ctx,
                "num_predict": options.num_predict,
            },
        }
        if options.seed is not None:
            payload["options"]["seed"] = options.seed
        if options.think is not None:
            # Top level of the request, not inside "options" (Ollama's thinking docs).
            payload["think"] = options.think
        if options.response_format is not None:
            payload["format"] = options.response_format
        try:
            response = self._client.post("/api/chat", json=payload)
        except httpx2.TimeoutException as exc:
            raise LLMUnavailableError("The language model took too long to respond.") from exc
        except httpx2.TransportError as exc:
            raise LLMUnavailableError("The language model (Ollama) is not reachable.") from exc

        if response.status_code == 404:
            raise LLMUnavailableError(f"Model {self.model_name} is not available in Ollama.")
        if response.status_code >= 400:
            logger.warning("Ollama returned HTTP %d", response.status_code)
            raise LLMUnavailableError("The language model returned an error.")

        body = response.json()
        return LLMResponse(
            text=strip_thinking(body.get("message", {}).get("content", "")),
            prompt_tokens=body.get("prompt_eval_count"),
            completion_tokens=body.get("eval_count"),
            duration_ms=_ms(body.get("total_duration")),
            prompt_eval_ms=_ms(body.get("prompt_eval_duration")),
            eval_ms=_ms(body.get("eval_duration")),
            truncated=body.get("done_reason") == "length",
        )

    def close(self) -> None:
        self._client.close()
