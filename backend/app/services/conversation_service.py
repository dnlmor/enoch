"""Conversation bookkeeping around a chat turn: load history, save the verified turn."""

from typing import Any
from uuid import UUID

from app.core.errors import NotFoundError
from app.db.conversations import ConversationRecord, ConversationRepository, NewMessage
from app.generation.followup import Turn
from app.ingestion.pictures import PICTURE_LABEL
from app.services.chat_service import ChatResult

TITLE_CHARS = 80
EXCERPT_CHARS = 280


def title_from(question: str) -> str:
    """The first question, shortened to a list-friendly title."""
    text = " ".join(question.split())
    if len(text) <= TITLE_CHARS:
        return text
    return text[:TITLE_CHARS].rsplit(" ", 1)[0] + "…"


def excerpt(text: str) -> str:
    text = " ".join(text.split())
    if len(text) <= EXCERPT_CHARS:
        return text
    return text[:EXCERPT_CHARS].rsplit(" ", 1)[0] + "…"


def load_history(
    repo: ConversationRepository, owner_id: UUID, conversation_id: UUID | None, turns: int
) -> list[Turn]:
    """The last `turns` turns, oldest first. Raises NotFoundError for a foreign ID."""
    if conversation_id is None:
        return []
    if repo.get(owner_id, conversation_id) is None:
        raise NotFoundError("Conversation not found.")
    if turns <= 0:
        return []
    messages = repo.messages(owner_id, conversation_id)[-turns:]
    return [Turn(m.question, m.answer) for m in messages]


def citation_snapshot(result: ChatResult) -> list[dict[str, Any]]:
    return [
        {
            "source_id": s.source_id,
            "chunk_id": str(s.hit.chunk_id),
            "document_id": str(s.hit.document_id),
            "filename": s.hit.filename,
            "page_numbers": list(s.hit.page_numbers),
            "excerpt": excerpt(s.hit.text),
            "from_picture": PICTURE_LABEL in s.hit.text,
        }
        for s in result.citations
    ]


def save_turn(
    repo: ConversationRepository,
    owner_id: UUID,
    conversation_id: UUID | None,
    question: str,
    document_ids: list[UUID],
    result: ChatResult,
) -> tuple[ConversationRecord, UUID]:
    """Store the verified turn; a new conversation is created only now, after success."""
    conversation = (
        repo.get(owner_id, conversation_id)
        if conversation_id is not None
        else repo.create(owner_id, title_from(question))
    )
    if conversation is None:  # deleted while the answer was being written
        raise NotFoundError("Conversation not found.")
    message = repo.add_message(
        owner_id,
        conversation.id,
        NewMessage(
            question=question,
            standalone_question=result.standalone_question,
            answer=result.answer,
            abstained=result.abstained,
            abstention_reason=result.abstention_reason,
            partial=result.partial,
            not_covered=result.not_covered,
            citations=citation_snapshot(result),
            document_ids=document_ids,
            beyond_documents=result.beyond_documents,
        ),
    )
    return conversation, message.id
