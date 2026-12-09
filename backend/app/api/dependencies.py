"""Request-scoped dependencies. Tests override these instead of patching internals."""

from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request

from app.core.config import Settings, get_settings
from app.db.conversations import ConversationRepository, PostgresConversationRepository
from app.db.documents import DocumentRepository, PostgresDocumentRepository
from app.generation.llm_client import ChatModel
from app.ingestion.embedder import Embedder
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


def get_llm(request: Request) -> ChatModel:
    return request.app.state.llm


OwnerId = Annotated[UUID, Depends(get_owner_id)]
Repository = Annotated[DocumentRepository, Depends(get_document_repository)]
Storage = Annotated[FileStorage, Depends(get_storage)]
Conversations = Annotated[ConversationRepository, Depends(get_conversation_repository)]
EmbedderDep = Annotated[Embedder, Depends(get_embedder)]
LLM = Annotated[ChatModel, Depends(get_llm)]
AppSettings = Annotated[Settings, Depends(get_settings)]
