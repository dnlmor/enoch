"""Request-scoped dependencies. Tests override these instead of patching internals."""

from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request

from app.core.config import Settings, get_settings
from app.core.errors import RateLimitedError
from app.core.metrics import metrics
from app.core.rate_limit import SlidingWindowLimiter
from app.db.conversations import ConversationRepository, PostgresConversationRepository
from app.db.documents import DocumentRepository, PostgresDocumentRepository
from app.generation.llm_client import ChatModel
from app.generation.pictures import PictureDescriber
from app.ingestion.embedder import Embedder
from app.retrieval.reranker import Reranker
from app.services.ingestion_service import PictureSettings
from app.storage.base import FileStorage


def get_owner_id(settings: Annotated[Settings, Depends(get_settings)]) -> UUID:
    """Version 1: the single local user. Version 1.5: the verified Supabase session's user."""
    return settings.local_owner_id


def get_document_repository(request: Request) -> DocumentRepository:
    return PostgresDocumentRepository(request.app.state.db_pool)


def get_conversation_repository(request: Request) -> ConversationRepository:
    return PostgresConversationRepository(request.app.state.db_pool)


def get_storage(request: Request) -> FileStorage:
    return request.app.state.storage


def get_embedder(request: Request) -> Embedder:
    return request.app.state.embedder


def get_reranker(request: Request) -> Reranker | None:
    # None when RERANKER_MODEL is empty (reranking off), and in tests that don't set it.
    return getattr(request.app.state, "reranker", None)


def get_llm(request: Request) -> ChatModel:
    return request.app.state.llm


def get_picture_settings(
    request: Request, settings: Annotated[Settings, Depends(get_settings)]
) -> PictureSettings:
    """Slide pictures are described only when the setting is on and a model is loaded."""
    llm = getattr(request.app.state, "llm", None)
    describer = (
        PictureDescriber(llm, settings.generation)
        if llm is not None and settings.picture_descriptions
        else None
    )
    return PictureSettings(
        describer=describer,
        max_per_document=settings.picture_max_per_document,
        min_share=settings.picture_min_share,
    )


OwnerId = Annotated[UUID, Depends(get_owner_id)]
Repository = Annotated[DocumentRepository, Depends(get_document_repository)]
Storage = Annotated[FileStorage, Depends(get_storage)]
Conversations = Annotated[ConversationRepository, Depends(get_conversation_repository)]
EmbedderDep = Annotated[Embedder, Depends(get_embedder)]
RerankerDep = Annotated[Reranker | None, Depends(get_reranker)]
LLM = Annotated[ChatModel, Depends(get_llm)]
Pictures = Annotated[PictureSettings, Depends(get_picture_settings)]
AppSettings = Annotated[Settings, Depends(get_settings)]


def build_limiters(settings: Settings) -> dict[str, SlidingWindowLimiter]:
    return {
        "model_calls": SlidingWindowLimiter(settings.rate_limit_model_calls_per_minute, 60),
        "uploads": SlidingWindowLimiter(settings.rate_limit_uploads_per_hour, 3600),
    }


def _rate_limit(kind: str):
    def check(request: Request, owner_id: OwnerId, settings: AppSettings) -> None:
        if not settings.rate_limit_enabled:
            return
        retry_after = request.app.state.limiters[kind].hit(str(owner_id))
        if retry_after is not None:
            metrics.count(f"rate_limited.{kind}")
            raise RateLimitedError(retry_after)

    return Depends(check)


# Add to a route's `dependencies=[...]`: counts the request against the user's limit.
ModelCallLimit = _rate_limit("model_calls")
UploadLimit = _rate_limit("uploads")
