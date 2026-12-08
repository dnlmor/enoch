"""Minimal Ollama chat client (local LLM, no API billing).

Talks to Ollama's /api/chat with stream=false. Streaming arrives with the
chat UI in Milestone 6.
"""

import logging
import re
from dataclasses import dataclass
from typing import Protocol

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


class ChatModel(Protocol):
    model_name: str

    def chat(self, messages: list[dict[str, str]], options: GenerationOptions) -> LLMResponse: ...


def strip_thinking(text: str) -> str:
    """Remove reasoning blocks some Qwen builds emit, even without an opening tag."""
    text = _THINK_BLOCK.sub("", text)
    if "</think>" in text.lower():
        text = _DANGLING_THINK.sub("", text)
    return text.strip()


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

    def chat(self, messages: list[dict[str, str]], options: GenerationOptions) -> LLMResponse:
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
        total_ns = body.get("total_duration")
        return LLMResponse(
            text=strip_thinking(body.get("message", {}).get("content", "")),
            prompt_tokens=body.get("prompt_eval_count"),
            completion_tokens=body.get("eval_count"),
            duration_ms=total_ns / 1e6 if total_ns else None,
        )

    def close(self) -> None:
        self._client.close()
