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

from app.core.errors import LibraryFullError
from app.db.pool import connection
from app.ingestion.chunker import Chunk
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
    "chunk_count",
    "title",
    "author",
    "created_at",
    "updated_at",
)
# Composed with psycopg.sql (identifiers are quoted), never with string formatting.
_COLUMNS = sql.SQL(", ").join(sql.Identifier(c) for c in _COLUMN_NAMES)
_SELECT = sql.SQL("select {columns} from documents ").format(columns=_COLUMNS)

# HNSW candidates per vector search (pgvector default 40, maximum 1000).
VECTOR_EF_SEARCH = 400


@dataclass(frozen=True)
class ChunkHit:
    chunk_id: UUID
    document_id: UUID
    filename: str
    chunk_index: int
    page_numbers: list[int]
    text: str
    distance: float  # cosine distance: 0 = identical direction, lower is better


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
    chunk_count: int | None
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
        max_library_bytes: int | None = None,
    ) -> DocumentRecord:
        """Insert a document. With max_library_bytes, raise LibraryFullError instead of
        letting the owner's total stored size exceed it (checked atomically)."""
        ...

    def library_size(self, owner_id: UUID) -> int: ...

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
        chunks: list[Chunk],
        embeddings: list[list[float]],
        embedding_model: str,
        title: str | None,
        author: str | None,
    ) -> None: ...

    def mark_failed(self, owner_id: UUID, document_id: UUID, error_code: str) -> None: ...

    def get_pages(self, owner_id: UUID, document_id: UUID) -> list[PageText]: ...

    def get_chunks(self, owner_id: UUID, document_id: UUID) -> list[Chunk]: ...

    def statuses(self, owner_id: UUID, document_ids: list[UUID]) -> dict[UUID, str]: ...

    def filenames(self, owner_id: UUID, document_ids: list[UUID]) -> dict[UUID, str]: ...

    def document_chunks(self, owner_id: UUID, document_id: UUID) -> list[ChunkHit]:
        """All chunks of one owned document, in reading order (distance is 0)."""
        ...

    def chunks_at(self, owner_id: UUID, positions: list[tuple[UUID, int]]) -> list[ChunkHit]:
        """The owner's chunks at (document id, chunk index), for ready documents; missing
        positions are skipped (distance is 0). Used to add neighbouring passages."""
        ...

    def search_chunks(
        self,
        owner_id: UUID,
        document_ids: list[UUID],
        query_embedding: list[float],
        limit: int,
    ) -> list[ChunkHit]: ...

    def keyword_search_chunks(
        self,
        owner_id: UUID,
        document_ids: list[UUID],
        query_text: str,
        query_embedding: list[float],
        limit: int,
    ) -> list[ChunkHit]:
        """Chunks sharing words with the query, rarest words weighted highest."""
        ...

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
        max_library_bytes: int | None = None,
    ) -> DocumentRecord:
        with connection(self._pool) as conn:
            if max_library_bytes is not None:
                # One upload at a time per owner (lock released at commit), so two
                # simultaneous uploads cannot both pass the check.
                conn.execute(
                    "select pg_advisory_xact_lock(hashtextextended(%s::text, 0))", (owner_id,)
                )
                used = self._library_size(conn, owner_id)
                if used + size_bytes > max_library_bytes:
                    raise LibraryFullError(
                        used_bytes=used, file_bytes=size_bytes, limit_bytes=max_library_bytes
                    )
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

    def library_size(self, owner_id: UUID) -> int:
        with connection(self._pool) as conn:
            return self._library_size(conn, owner_id)

    @staticmethod
    def _library_size(conn: Any, owner_id: UUID) -> int:
        row = conn.execute(
            "select coalesce(sum(size_bytes), 0) as used from documents where owner_id = %s",
            (owner_id,),
        ).fetchone()
        return int(row["used"]) if row else 0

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
        chunks: list[Chunk],
        embeddings: list[list[float]],
        embedding_model: str,
        title: str | None,
        author: str | None,
    ) -> None:
        if len(chunks) != len(embeddings):
            raise ValueError("Every chunk needs exactly one embedding")
        # Pages, chunks and status change in one transaction: a document is
        # never 'ready' with missing pages or chunks.
        with connection(self._pool) as conn:
            with conn.cursor() as cur:
                cur.executemany(
                    """insert into document_pages (document_id, page_number, text, char_count)
                       values (%s, %s, %s, %s)""",
                    [(document_id, p.page_number, p.text, len(p.text)) for p in pages],
                )
                cur.executemany(
                    """insert into chunks (document_id, owner_id, chunk_index, page_numbers,
                                           text, token_count, embedding, embedding_model)
                       values (%s, %s, %s, %s, %s, %s, %s::extensions.vector, %s)""",
                    [
                        (
                            document_id,
                            owner_id,
                            c.chunk_index,
                            c.page_numbers,
                            c.text,
                            c.token_count,
                            _vector_literal(e),
                            embedding_model,
                        )
                        for c, e in zip(chunks, embeddings, strict=True)
                    ],
                )
            conn.execute(
                """update documents
                   set status = 'ready', error_code = null, chunk_count = %s,
                       title = %s, author = %s, updated_at = now()
                   where owner_id = %s and id = %s""",
                (len(chunks), title, author, owner_id, document_id),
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

    def get_chunks(self, owner_id: UUID, document_id: UUID) -> list[Chunk]:
        with connection(self._pool) as conn:
            rows = conn.execute(
                """select chunk_index, text, page_numbers, token_count
                   from chunks where owner_id = %s and document_id = %s
                   order by chunk_index""",
                (owner_id, document_id),
            ).fetchall()
        return [
            Chunk(r["chunk_index"], r["text"], list(r["page_numbers"]), r["token_count"])
            for r in rows
        ]

    def statuses(self, owner_id: UUID, document_ids: list[UUID]) -> dict[UUID, str]:
        """Status of each requested document the owner actually owns (others are absent)."""
        with connection(self._pool) as conn:
            rows = conn.execute(
                "select id, status from documents where owner_id = %s and id = any(%s)",
                (owner_id, document_ids),
            ).fetchall()
        return {r["id"]: r["status"] for r in rows}

    def chunks_at(self, owner_id: UUID, positions: list[tuple[UUID, int]]) -> list[ChunkHit]:
        if not positions:
            return []
        with connection(self._pool) as conn:
            rows = conn.execute(
                """select c.id, c.document_id, d.filename, c.chunk_index, c.page_numbers, c.text
                   from chunks c
                   join documents d on d.id = c.document_id and d.owner_id = c.owner_id
                   join unnest(%(docs)s::uuid[], %(idx)s::int[]) as p(document_id, chunk_index)
                     on p.document_id = c.document_id and p.chunk_index = c.chunk_index
                   where c.owner_id = %(owner)s and d.status = 'ready'""",
                {
                    "owner": owner_id,
                    "docs": [d for d, _ in positions],
                    "idx": [i for _, i in positions],
                },
            ).fetchall()
        return [
            ChunkHit(
                chunk_id=r["id"],
                document_id=r["document_id"],
                filename=r["filename"],
                chunk_index=r["chunk_index"],
                page_numbers=list(r["page_numbers"]),
                text=r["text"],
                distance=0.0,
            )
            for r in rows
        ]

    def document_chunks(self, owner_id: UUID, document_id: UUID) -> list[ChunkHit]:
        with connection(self._pool) as conn:
            rows = conn.execute(
                """select c.id, c.document_id, d.filename, c.chunk_index, c.page_numbers, c.text
                   from chunks c
                   join documents d on d.id = c.document_id and d.owner_id = c.owner_id
                   where c.owner_id = %s and c.document_id = %s
                   order by c.chunk_index""",
                (owner_id, document_id),
            ).fetchall()
        return [
            ChunkHit(
                chunk_id=r["id"],
                document_id=r["document_id"],
                filename=r["filename"],
                chunk_index=r["chunk_index"],
                page_numbers=list(r["page_numbers"]),
                text=r["text"],
                distance=0.0,
            )
            for r in rows
        ]

    def filenames(self, owner_id: UUID, document_ids: list[UUID]) -> dict[UUID, str]:
        with connection(self._pool) as conn:
            rows = conn.execute(
                "select id, filename from documents where owner_id = %s and id = any(%s)",
                (owner_id, document_ids),
            ).fetchall()
        return {r["id"]: r["filename"] for r in rows}

    def search_chunks(
        self,
        owner_id: UUID,
        document_ids: list[UUID],
        query_embedding: list[float],
        limit: int,
    ) -> list[ChunkHit]:
        if not document_ids:  # never let an empty selection mean "everything"
            return []
        with connection(self._pool) as conn:
            # The HNSW index is approximate and filters by owner and document after its
            # candidate list (40 by default): with several documents some passages were
            # missed, and a rebuilt index could rank differently (2026-12-24 runs). A
            # personal library is small, so a wide candidate list is near-exact and cheap.
            conn.execute(
                sql.SQL("set local hnsw.ef_search = {}").format(sql.Literal(VECTOR_EF_SEARCH))
            )
            rows = conn.execute(
                """select c.id, c.document_id, d.filename, c.chunk_index, c.page_numbers, c.text,
                          c.embedding <=> %(q)s::extensions.vector as distance
                   from chunks c
                   join documents d on d.id = c.document_id and d.owner_id = c.owner_id
                   where c.owner_id = %(owner)s
                     and c.document_id = any(%(docs)s)
                     and d.status = 'ready'
                   order by distance, d.filename, c.chunk_index
                   limit %(limit)s""",
                {
                    "q": _vector_literal(query_embedding),
                    "owner": owner_id,
                    "docs": document_ids,
                    "limit": limit,
                },
            ).fetchall()
        hits = [
            ChunkHit(
                chunk_id=r["id"],
                document_id=r["document_id"],
                filename=r["filename"],
                chunk_index=r["chunk_index"],
                page_numbers=list(r["page_numbers"]),
                text=r["text"],
                distance=float(r["distance"]),
            )
            for r in rows
        ]
        # Iterative HNSW scans may return rows slightly out of order.
        return sorted(hits, key=lambda h: (h.distance, h.filename, h.chunk_index))

    def keyword_search_chunks(
        self,
        owner_id: UUID,
        document_ids: list[UUID],
        query_text: str,
        query_embedding: list[float],
        limit: int,
    ) -> list[ChunkHit]:
        """Full-text search scored by inverse document frequency.

        Postgres' ts_rank ignores how rare a word is, so in a long report every chunk
        mentioning a common word ("risk") would tie. Here each query word that a chunk
        contains adds ln((N + 1) / (df + 0.5)), where N is the number of searchable
        chunks and df the number containing the word: rare, specific terms
        ("gpt-3.5-turbo-16k", "GOVERN 2.3") dominate. Words are stemmed English
        lexemes, the same as the stored `fts` column. The cosine distance is returned
        too, so keyword hits carry the same score as vector hits.
        """
        if not document_ids or not query_text.strip():
            return []
        with connection(self._pool) as conn:
            rows = conn.execute(
                """with pool as (
                       select c.id, c.document_id, d.filename, c.chunk_index, c.page_numbers,
                              c.text, c.fts, c.embedding
                       from chunks c
                       join documents d on d.id = c.document_id and d.owner_id = c.owner_id
                       where c.owner_id = %(owner)s
                         and c.document_id = any(%(docs)s)
                         and d.status = 'ready'
                   ),
                   terms as (
                       select distinct lexeme,
                              to_tsquery('simple', quote_literal(lexeme)) as query
                       from unnest(to_tsvector('english', %(text)s))
                   ),
                   df as (
                       select t.lexeme, t.query, count(p.id) as n
                       from terms t join pool p on p.fts @@ t.query
                       group by t.lexeme, t.query
                   ),
                   total as (select count(*)::float as n from pool)
                   select p.id, p.document_id, p.filename, p.chunk_index, p.page_numbers,
                          p.text, p.embedding <=> %(q)s::extensions.vector as distance,
                          -- Rounded: the float sum depends on the order Postgres adds the
                          -- terms in, which changes with the (random) chunk ids, so equal
                          -- scores came out a few bits apart and their order varied
                          -- between runs. Ties are then broken by distance and position.
                          round(sum(ln((total.n + 1) / (df.n + 0.5)))::numeric, 9) as score
                   from pool p
                   join df on p.fts @@ df.query
                   cross join total
                   group by p.id, p.document_id, p.filename, p.chunk_index, p.page_numbers,
                            p.text, p.embedding
                   order by score desc, distance, p.filename, p.chunk_index
                   limit %(limit)s""",
                {
                    "owner": owner_id,
                    "docs": document_ids,
                    "text": query_text,
                    "q": _vector_literal(query_embedding),
                    "limit": limit,
                },
            ).fetchall()
        return [
            ChunkHit(
                chunk_id=r["id"],
                document_id=r["document_id"],
                filename=r["filename"],
                chunk_index=r["chunk_index"],
                page_numbers=list(r["page_numbers"]),
                text=r["text"],
                distance=float(r["distance"]),
            )
            for r in rows
        ]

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


def _vector_literal(values: list[float]) -> str:
    """pgvector's text format, e.g. '[0.1,0.2]'. Avoids a type-registration dependency."""
    return "[" + ",".join(repr(float(v)) for v in values) + "]"
