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
    OwnerId,
    Repository,
)
from app.core.errors import AppError, LLMUnavailableAPIError
from app.generation.llm_client import LLMUnavailableError
from app.schemas.chat import ChatRequest, ChatResponse
from app.services.chat_service import answer_question
from app.services.conversation_service import load_history, save_turn

logger = logging.getLogger(__name__)
router = APIRouter(tags=["chat"])


def _run(body, owner_id, repository, conversations, embedder, llm, settings, on_stage=None):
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
        )
    except LLMUnavailableError as exc:
        raise LLMUnavailableAPIError(str(exc)) from exc
    conversation, message_id = save_turn(
        conversations, owner_id, body.conversation_id, body.question, body.document_ids, result
    )
    return ChatResponse.from_result(result, conversation.id, message_id)


@router.post("/chat", response_model=ChatResponse)
def chat(
    body: ChatRequest,
    owner_id: OwnerId,
    repository: Repository,
    conversations: Conversations,
    embedder: EmbedderDep,
    llm: LLM,
    settings: AppSettings,
) -> ChatResponse:
    """Answer a question using only the owner's selected documents, with citations.

    The turn is saved to `conversation_id`, or to a new conversation if none is given.
    """
    return _run(body, owner_id, repository, conversations, embedder, llm, settings)


@router.post("/chat/stages")
def chat_with_stages(
    body: ChatRequest,
    owner_id: OwnerId,
    repository: Repository,
    conversations: Conversations,
    embedder: EmbedderDep,
    llm: LLM,
    settings: AppSettings,
) -> StreamingResponse:
    """Same answer as POST /chat, reported as newline-delimited JSON events:

        {"type": "stage", "stage": "retrieving" | "generating" | "validating"}
        {"type": "result", "data": <ChatResponse>}      (always last on success)
        {"type": "error", "status": 503, "error": {"code": ..., "message": ...}}

    Stage events are sent when each stage really begins. The answer text is
    only sent after citation validation: nothing unverified is ever shown.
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
            )
            events.put({"type": "result", "data": response.model_dump(mode="json")})
        except AppError as exc:
            error = {"code": exc.code, "message": exc.message}
            if exc.details:
                error["details"] = exc.details
            events.put({"type": "error", "status": exc.status_code, "error": error})
        except Exception:
            logger.exception("Unexpected error while answering")
            events.put(
                {
                    "type": "error",
                    "status": 500,
                    "error": {"code": "internal_error", "message": "Something went wrong."},
                }
            )
        finally:
            events.put(None)

    threading.Thread(target=work, daemon=True).start()

    def stream() -> Iterator[str]:
        while (event := events.get()) is not None:
            yield json.dumps(event) + "\n"

    return StreamingResponse(
        stream(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
