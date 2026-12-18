from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Response
from pydantic import BaseModel

from app.api.dependencies import Conversations, OwnerId
from app.core.errors import NotFoundError

router = APIRouter(tags=["conversations"])


class ConversationSummary(BaseModel):
    id: UUID
    title: str
    created_at: datetime
    updated_at: datetime
    message_count: int


class Message(BaseModel):
    id: UUID
    position: int
    question: str
    standalone_question: str | None
    answer: str
    abstained: bool
    abstention_reason: str | None
    partial: bool
    not_covered: str | None
    # Snapshot taken when the answer was given: still readable if a document is deleted.
    citations: list[dict[str, Any]]
    document_ids: list[UUID]
    created_at: datetime
    # The model's general knowledge, unchecked against the documents (8d); null if not asked.
    beyond_documents: str | None = None


class ConversationDetail(ConversationSummary):
    messages: list[Message]


class ConversationList(BaseModel):
    conversations: list[ConversationSummary]


@router.get("/conversations", response_model=ConversationList)
def list_conversations(owner_id: OwnerId, conversations: Conversations) -> ConversationList:
    """The owner's conversations, most recently active first."""
    return ConversationList(
        conversations=[
            ConversationSummary(
                id=c.id,
                title=c.title,
                created_at=c.created_at,
                updated_at=c.updated_at,
                message_count=c.message_count,
            )
            for c in conversations.list(owner_id)
        ]
    )


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail)
def get_conversation(
    conversation_id: UUID, owner_id: OwnerId, conversations: Conversations
) -> ConversationDetail:
    conversation = conversations.get(owner_id, conversation_id)
    if conversation is None:
        raise NotFoundError("Conversation not found.")
    messages = conversations.messages(owner_id, conversation_id)
    return ConversationDetail(
        id=conversation.id,
        title=conversation.title,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
        message_count=len(messages),
        messages=[
            Message(
                id=m.id,
                position=m.position,
                question=m.question,
                standalone_question=m.standalone_question,
                answer=m.answer,
                abstained=m.abstained,
                abstention_reason=m.abstention_reason,
                partial=m.partial,
                not_covered=m.not_covered,
                citations=m.citations,
                document_ids=m.document_ids,
                created_at=m.created_at,
                beyond_documents=m.beyond_documents,
            )
            for m in messages
        ],
    )


@router.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(
    conversation_id: UUID, owner_id: OwnerId, conversations: Conversations
) -> Response:
    """Deletes the conversation and all its messages."""
    if not conversations.delete(owner_id, conversation_id):
        raise NotFoundError("Conversation not found.")
    return Response(status_code=204)
