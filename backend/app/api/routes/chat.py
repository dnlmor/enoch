from fastapi import APIRouter

from app.api.dependencies import LLM, AppSettings, EmbedderDep, OwnerId, Repository
from app.core.errors import LLMUnavailableAPIError
from app.generation.llm_client import LLMUnavailableError
from app.schemas.chat import ChatRequest, ChatResponse
from app.services.chat_service import answer_question

router = APIRouter(tags=["chat"])


@router.post("/chat", response_model=ChatResponse)
def chat(
    body: ChatRequest,
    owner_id: OwnerId,
    repository: Repository,
    embedder: EmbedderDep,
    llm: LLM,
    settings: AppSettings,
) -> ChatResponse:
    """Answer a question using only the owner's selected documents, with citations."""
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
        )
    except LLMUnavailableError as exc:
        raise LLMUnavailableAPIError(str(exc)) from exc
    return ChatResponse.from_result(result)
