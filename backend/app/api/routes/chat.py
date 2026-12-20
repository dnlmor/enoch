import contextvars
import json
import logging
import queue
import threading
from collections.abc import Iterator

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from app.api.dependencies import (
    LLM,
    AppSettings,
    Conversations,
    EmbedderDep,
    ModelCallLimit,
    OwnerId,
    Repository,
    RerankerDep,
)
from app.core.errors import AppError, LLMUnavailableAPIError, error_body
from app.core.metrics import metrics
from app.generation.llm_client import LLMUnavailableError
from app.schemas.chat import ChatRequest, ChatResponse
from app.services.chat_service import answer_question
from app.services.conversation_service import load_history, save_turn

logger = logging.getLogger(__name__)
router = APIRouter(tags=["chat"])


def _run(
    body, owner_id, repository, conversations, embedder, llm, settings, on_stage=None, reranker=None
):
    """Answer one turn and save it to its conversation (a new one if none was given)."""
    history = load_history(conversations, owner_id, body.conversation_id, settings.history_turns)
    try:
        result = answer_question(
            repository=repository,
            embedder=embedder,
            llm=llm,
            owner_id=owner_id,  # from the backend identity, never from the request
            document_ids=body.document_ids,
            question=body.question,
            retrieval_settings=settings.retrieval,
            options=settings.generation,
            log_model_output=settings.log_withheld_model_output,
            on_stage=on_stage,
            history=history,
            followup=settings.followup_mode,
            general_knowledge=body.general_knowledge,
            reranker=reranker,
        )
    except LLMUnavailableError as exc:
        metrics.count("chat.llm_unavailable")
        raise LLMUnavailableAPIError(str(exc)) from exc
    _record(result)
    conversation, message_id = save_turn(
        conversations, owner_id, body.conversation_id, body.question, body.document_ids, result
    )
    return ChatResponse.from_result(result, conversation.id, message_id)


def _record(result) -> None:
    for stage, ms in result.timings_ms.items():
        metrics.observe(f"chat.{stage}", ms)
    outcome = "abstained" if result.abstained else "partial" if result.partial else "answered"
    metrics.count(f"chat.outcome.{outcome}")
    if result.abstained and result.abstention_reason:
        metrics.count(f"chat.withheld.{result.abstention_reason}")
    if result.repaired:
        metrics.count("chat.retried")
    if result.dropped_sentences:
        metrics.count("chat.sentences_removed", result.dropped_sentences)
    logger.info(
        "Answer: %s (%s), %.0f ms",
        outcome,
        result.abstention_reason or "ok",
        result.timings_ms.get("total", 0),
        extra={
            "fields": {
                "outcome": outcome,
                "reason": result.abstention_reason,
                "sources": result.sources_in_prompt,
                "cited": len(result.citations),
                "retried": result.repaired,
                "timings_ms": {k: round(v) for k, v in result.timings_ms.items()},
            }
        },
    )


@router.post("/chat", response_model=ChatResponse, dependencies=[ModelCallLimit])
def chat(
    body: ChatRequest,
    owner_id: OwnerId,
    repository: Repository,
    conversations: Conversations,
    embedder: EmbedderDep,
    reranker: RerankerDep,
    llm: LLM,
    settings: AppSettings,
) -> ChatResponse:
    """Answer a question using only the owner's selected documents, with citations.

    The turn is saved to `conversation_id`, or to a new conversation if none is given.
    """
    return _run(
        body, owner_id, repository, conversations, embedder, llm, settings, reranker=reranker
    )


@router.post("/chat/stages", dependencies=[ModelCallLimit])
def chat_with_stages(
    body: ChatRequest,
    owner_id: OwnerId,
    repository: Repository,
    conversations: Conversations,
    embedder: EmbedderDep,
    reranker: RerankerDep,
    llm: LLM,
    settings: AppSettings,
) -> StreamingResponse:
    """Same answer as POST /chat, reported as newline-delimited JSON events:

        {"type": "stage", "stage": "retrieving" | "generating" | "validating"}
        {"type": "result", "data": <ChatResponse>}      (always last on success)
        {"type": "error", "status": 503, "error": {"code": ..., "message": ...}}

    Stage events are sent when each stage really begins. The answer text is
    only sent after citation validation. The only unverified text is the optional
    "Beyond your documents" section (`beyond_documents`, stage "general_knowledge"),
    sent apart from the answer and labelled as unchecked in the UI.
    """
    events: queue.Queue[dict | None] = queue.Queue()

    def work() -> None:
        try:
            response = _run(
                body,
                owner_id,
                repository,
                conversations,
                embedder,
                llm,
                settings,
                on_stage=lambda stage: events.put({"type": "stage", "stage": stage}),
                reranker=reranker,
            )
            events.put({"type": "result", "data": response.model_dump(mode="json")})
        except AppError as exc:
            error = error_body(exc.code, exc.message, exc.details or None)
            events.put({"type": "error", "status": exc.status_code, "error": error})
        except Exception:
            logger.exception("Unexpected error while answering")
            events.put(
                {
                    "type": "error",
                    "status": 500,
                    "error": error_body("internal_error", "Something went wrong."),
                }
            )
        finally:
            events.put(None)

    # A copy of the request's context, so the work's log lines carry its request ID.
    context = contextvars.copy_context()
    threading.Thread(target=context.run, args=(work,), daemon=True).start()

    def stream() -> Iterator[str]:
        while (event := events.get()) is not None:
            yield json.dumps(event) + "\n"

    return StreamingResponse(
        stream(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
