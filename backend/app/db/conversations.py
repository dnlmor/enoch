"""Data access for conversations, their messages, and document summaries.

Like documents, every query takes owner_id and filters on it. A message is one turn
(question + verified answer); its citations are stored as a JSON snapshot.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol
from uuid import UUID

from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from app.db.pool import connection


@dataclass(frozen=True)
class ConversationRecord:
    id: UUID
    owner_id: UUID
    title: str
    created_at: datetime
    updated_at: datetime
    message_count: int = 0


@dataclass(frozen=True)
class MessageRecord:
    id: UUID
    conversation_id: UUID
    position: int
    question: str
    standalone_question: str | None
    answer: str
    abstained: bool
    abstention_reason: str | None
    partial: bool
    not_covered: str | None
    citations: list[dict[str, Any]]
    document_ids: list[UUID]
    created_at: datetime
    beyond_documents: str | None = None  # unchecked general knowledge (8d), never history


@dataclass(frozen=True)
class SummaryRecord:
    document_id: UUID
    summary: str
    citations: list[dict[str, Any]]
    model: str
    created_at: datetime
    passages_used: int
    passages_total: int


@dataclass(frozen=True)
class NewMessage:
    question: str
    standalone_question: str | None
    answer: str
    abstained: bool
    abstention_reason: str | None
    partial: bool
    not_covered: str | None
    citations: list[dict[str, Any]]
    document_ids: list[UUID]
    beyond_documents: str | None = None


class ConversationRepository(Protocol):
    def create(self, owner_id: UUID, title: str) -> ConversationRecord: ...

    def list(self, owner_id: UUID) -> list[ConversationRecord]: ...

    def get(self, owner_id: UUID, conversation_id: UUID) -> ConversationRecord | None: ...

    def messages(self, owner_id: UUID, conversation_id: UUID) -> list[MessageRecord]: ...

    def add_message(
        self, owner_id: UUID, conversation_id: UUID, message: NewMessage
    ) -> MessageRecord: ...

    def delete(self, owner_id: UUID, conversation_id: UUID) -> bool: ...

    def get_summary(self, owner_id: UUID, document_id: UUID) -> SummaryRecord | None: ...

    def save_summary(
        self,
        owner_id: UUID,
        document_id: UUID,
        summary: str,
        citations: list[dict[str, Any]],
        model: str,
        passages_used: int,
        passages_total: int,
    ) -> SummaryRecord: ...


_MESSAGE_COLUMNS = (
    "id, conversation_id, position, question, standalone_question, answer, abstained, "
    "abstention_reason, partial, not_covered, citations, document_ids, created_at, "
    "beyond_documents"
)


def _message(row: dict[str, Any]) -> MessageRecord:
    return MessageRecord(
        id=row["id"],
        conversation_id=row["conversation_id"],
        position=row["position"],
        question=row["question"],
        standalone_question=row["standalone_question"],
        answer=row["answer"],
        abstained=row["abstained"],
        abstention_reason=row["abstention_reason"],
        partial=row["partial"],
        not_covered=row["not_covered"],
        citations=list(row["citations"]),
        document_ids=list(row["document_ids"]),
        created_at=row["created_at"],
        beyond_documents=row["beyond_documents"],
    )


def _conversation(row: dict[str, Any]) -> ConversationRecord:
    return ConversationRecord(
        id=row["id"],
        owner_id=row["owner_id"],
        title=row["title"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        message_count=row.get("message_count", 0) or 0,
    )


class PostgresConversationRepository:
    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def create(self, owner_id: UUID, title: str) -> ConversationRecord:
        with connection(self._pool) as conn:
            row = conn.execute(
                "insert into conversations (owner_id, title) values (%s, %s) "
                "returning id, owner_id, title, created_at, updated_at",
                (owner_id, title),
            ).fetchone()
        assert row is not None  # noqa: S101  (insert ... returning always yields a row)
        return _conversation(row)

    def list(self, owner_id: UUID) -> list[ConversationRecord]:
        with connection(self._pool) as conn:
            rows = conn.execute(
                """select c.id, c.owner_id, c.title, c.created_at, c.updated_at,
                          count(m.id) as message_count
                   from conversations c
                   left join messages m on m.conversation_id = c.id and m.owner_id = c.owner_id
                   where c.owner_id = %s
                   group by c.id
                   order by c.updated_at desc""",
                (owner_id,),
            ).fetchall()
        return [_conversation(r) for r in rows]

    def get(self, owner_id: UUID, conversation_id: UUID) -> ConversationRecord | None:
        with connection(self._pool) as conn:
            row = conn.execute(
                "select id, owner_id, title, created_at, updated_at from conversations "
                "where owner_id = %s and id = %s",
                (owner_id, conversation_id),
            ).fetchone()
        return _conversation(row) if row else None

    def messages(self, owner_id: UUID, conversation_id: UUID) -> list[MessageRecord]:
        with connection(self._pool) as conn:
            rows = conn.execute(
                f"select {_MESSAGE_COLUMNS} from messages "  # noqa: S608 (constant columns)
                "where owner_id = %s and conversation_id = %s order by position",
                (owner_id, conversation_id),
            ).fetchall()
        return [_message(r) for r in rows]

    def add_message(
        self, owner_id: UUID, conversation_id: UUID, message: NewMessage
    ) -> MessageRecord:
        with connection(self._pool) as conn:
            # Lock the conversation so two turns cannot take the same position.
            conn.execute(
                "select 1 from conversations where owner_id = %s and id = %s for update",
                (owner_id, conversation_id),
            )
            row = conn.execute(
                f"""insert into messages (
                        conversation_id, owner_id, position, question, standalone_question,
                        answer, abstained, abstention_reason, partial, not_covered,
                        citations, document_ids, beyond_documents)
                    select %(conv)s, %(owner)s,
                           coalesce(max(position) + 1, 0), %(question)s, %(standalone)s,
                           %(answer)s, %(abstained)s, %(reason)s, %(partial)s,
                           %(not_covered)s, %(citations)s, %(docs)s, %(beyond)s
                    from messages where conversation_id = %(conv)s
                    returning {_MESSAGE_COLUMNS}""",  # noqa: S608 (constant columns)
                {
                    "conv": conversation_id,
                    "owner": owner_id,
                    "question": message.question,
                    "standalone": message.standalone_question,
                    "answer": message.answer,
                    "abstained": message.abstained,
                    "reason": message.abstention_reason,
                    "partial": message.partial,
                    "not_covered": message.not_covered,
                    "citations": Jsonb(message.citations),
                    "docs": message.document_ids,
                    "beyond": message.beyond_documents,
                },
            ).fetchone()
            conn.execute(
                "update conversations set updated_at = now() where owner_id = %s and id = %s",
                (owner_id, conversation_id),
            )
        assert row is not None  # noqa: S101
        return _message(row)

    def delete(self, owner_id: UUID, conversation_id: UUID) -> bool:
        with connection(self._pool) as conn:
            cur = conn.execute(
                "delete from conversations where owner_id = %s and id = %s",
                (owner_id, conversation_id),
            )
            return cur.rowcount > 0

    def get_summary(self, owner_id: UUID, document_id: UUID) -> SummaryRecord | None:
        with connection(self._pool) as conn:
            row = conn.execute(
                "select document_id, summary, citations, model, created_at, "
                "passages_used, passages_total "
                "from document_summaries where owner_id = %s and document_id = %s",
                (owner_id, document_id),
            ).fetchone()
        return _summary(row) if row else None

    def save_summary(
        self,
        owner_id: UUID,
        document_id: UUID,
        summary: str,
        citations: list[dict[str, Any]],
        model: str,
        passages_used: int,
        passages_total: int,
    ) -> SummaryRecord:
        with connection(self._pool) as conn:
            row = conn.execute(
                """insert into document_summaries
                       (document_id, owner_id, summary, citations, model,
                        passages_used, passages_total)
                   values (%s, %s, %s, %s, %s, %s, %s)
                   on conflict (document_id) do update
                       set summary = excluded.summary, citations = excluded.citations,
                           model = excluded.model, passages_used = excluded.passages_used,
                           passages_total = excluded.passages_total, created_at = now()
                   returning document_id, summary, citations, model, created_at,
                             passages_used, passages_total""",
                (
                    document_id,
                    owner_id,
                    summary,
                    Jsonb(citations),
                    model,
                    passages_used,
                    passages_total,
                ),
            ).fetchone()
        assert row is not None  # noqa: S101
        return _summary(row)


def _summary(row: dict[str, Any]) -> SummaryRecord:
    return SummaryRecord(
        document_id=row["document_id"],
        summary=row["summary"],
        citations=list(row["citations"]),
        model=row["model"],
        created_at=row["created_at"],
        passages_used=row["passages_used"],
        passages_total=row["passages_total"],
    )
