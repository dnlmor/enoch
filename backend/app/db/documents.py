"""Data access for documents and their pages.

Every read takes owner_id and filters on it: there is no way to fetch a
document without saying whose it is.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol
from uuid import UUID

from psycopg import sql
from psycopg_pool import ConnectionPool

from app.db.pool import connection
from app.ingestion.pdf_parser import PageText

_COLUMN_NAMES = (
    "id",
    "owner_id",
    "filename",
    "storage_key",
    "content_sha256",
    "size_bytes",
    "page_count",
    "status",
    "error_code",
    "title",
    "author",
    "created_at",
    "updated_at",
)
# Composed with psycopg.sql (identifiers are quoted), never with string formatting.
_COLUMNS = sql.SQL(", ").join(sql.Identifier(c) for c in _COLUMN_NAMES)
_SELECT = sql.SQL("select {columns} from documents ").format(columns=_COLUMNS)


@dataclass(frozen=True)
class DocumentRecord:
    id: UUID
    owner_id: UUID
    filename: str
    storage_key: str
    content_sha256: str
    size_bytes: int
    page_count: int | None
    status: str
    error_code: str | None
    title: str | None
    author: str | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> DocumentRecord:
        return cls(**row)


class DocumentRepository(Protocol):
    def create(
        self,
        *,
        owner_id: UUID,
        filename: str,
        storage_key: str,
        sha256: str,
        size_bytes: int,
        page_count: int,
    ) -> DocumentRecord: ...

    def get(self, owner_id: UUID, document_id: UUID) -> DocumentRecord | None: ...

    def get_by_hash(self, owner_id: UUID, sha256: str) -> DocumentRecord | None: ...

    def list(self, owner_id: UUID) -> list[DocumentRecord]: ...

    def mark_processing(self, owner_id: UUID, document_id: UUID) -> bool: ...

    def mark_ready(
        self,
        owner_id: UUID,
        document_id: UUID,
        *,
        pages: list[PageText],
        title: str | None,
        author: str | None,
    ) -> None: ...

    def mark_failed(self, owner_id: UUID, document_id: UUID, error_code: str) -> None: ...

    def get_pages(self, owner_id: UUID, document_id: UUID) -> list[PageText]: ...

    def delete(self, owner_id: UUID, document_id: UUID) -> bool: ...

    def fail_interrupted(self) -> int: ...


class PostgresDocumentRepository:
    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def create(
        self,
        *,
        owner_id: UUID,
        filename: str,
        storage_key: str,
        sha256: str,
        size_bytes: int,
        page_count: int,
    ) -> DocumentRecord:
        with connection(self._pool) as conn:
            row = conn.execute(
                sql.SQL("""insert into documents
                    (owner_id, filename, storage_key, content_sha256, size_bytes, page_count)
                    values (%s, %s, %s, %s, %s, %s)
                    returning {columns}""").format(columns=_COLUMNS),
                (owner_id, filename, storage_key, sha256, size_bytes, page_count),
            ).fetchone()
        if row is None:  # pragma: no cover — INSERT ... RETURNING always returns a row
            raise RuntimeError("Insert returned no row")
        return DocumentRecord.from_row(row)

    def get(self, owner_id: UUID, document_id: UUID) -> DocumentRecord | None:
        with connection(self._pool) as conn:
            row = conn.execute(
                _SELECT + sql.SQL("where owner_id = %s and id = %s"),
                (owner_id, document_id),
            ).fetchone()
        return DocumentRecord.from_row(row) if row else None

    def get_by_hash(self, owner_id: UUID, sha256: str) -> DocumentRecord | None:
        with connection(self._pool) as conn:
            row = conn.execute(
                _SELECT + sql.SQL("where owner_id = %s and content_sha256 = %s"),
                (owner_id, sha256),
            ).fetchone()
        return DocumentRecord.from_row(row) if row else None

    def list(self, owner_id: UUID) -> list[DocumentRecord]:
        with connection(self._pool) as conn:
            rows = conn.execute(
                _SELECT + sql.SQL("where owner_id = %s order by created_at desc"),
                (owner_id,),
            ).fetchall()
        return [DocumentRecord.from_row(r) for r in rows]

    def mark_processing(self, owner_id: UUID, document_id: UUID) -> bool:
        """Claim an 'uploaded' document. False if it is missing or already claimed."""
        with connection(self._pool) as conn:
            cur = conn.execute(
                """update documents set status = 'processing', updated_at = now()
                   where owner_id = %s and id = %s and status = 'uploaded'""",
                (owner_id, document_id),
            )
            return cur.rowcount == 1

    def mark_ready(
        self,
        owner_id: UUID,
        document_id: UUID,
        *,
        pages: list[PageText],
        title: str | None,
        author: str | None,
    ) -> None:
        # Pages and status change in one transaction: a document is never
        # 'ready' with missing pages.
        with connection(self._pool) as conn:
            with conn.cursor() as cur:
                cur.executemany(
                    """insert into document_pages (document_id, page_number, text, char_count)
                       values (%s, %s, %s, %s)""",
                    [(document_id, p.page_number, p.text, len(p.text)) for p in pages],
                )
            conn.execute(
                """update documents
                   set status = 'ready', error_code = null, title = %s, author = %s,
                       updated_at = now()
                   where owner_id = %s and id = %s""",
                (title, author, owner_id, document_id),
            )

    def mark_failed(self, owner_id: UUID, document_id: UUID, error_code: str) -> None:
        with connection(self._pool) as conn:
            conn.execute(
                """update documents set status = 'failed', error_code = %s, updated_at = now()
                   where owner_id = %s and id = %s""",
                (error_code, owner_id, document_id),
            )

    def get_pages(self, owner_id: UUID, document_id: UUID) -> list[PageText]:
        with connection(self._pool) as conn:
            rows = conn.execute(
                """select p.page_number, p.text
                   from document_pages p join documents d on d.id = p.document_id
                   where d.owner_id = %s and d.id = %s
                   order by p.page_number""",
                (owner_id, document_id),
            ).fetchall()
        return [PageText(page_number=r["page_number"], text=r["text"]) for r in rows]

    def delete(self, owner_id: UUID, document_id: UUID) -> bool:
        """Deletes the row; pages (and later chunks) go with it via ON DELETE CASCADE."""
        with connection(self._pool) as conn:
            cur = conn.execute(
                "delete from documents where owner_id = %s and id = %s", (owner_id, document_id)
            )
            return cur.rowcount == 1

    def fail_interrupted(self) -> int:
        """At startup, nothing can still be processing: mark leftovers as failed."""
        with connection(self._pool) as conn:
            cur = conn.execute(
                """update documents
                   set status = 'failed', error_code = 'processing_interrupted', updated_at = now()
                   where status in ('uploaded', 'processing')"""
            )
            return cur.rowcount
