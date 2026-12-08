"""One connection pool per process, opened at startup and closed at shutdown."""

from collections.abc import Iterator
from contextlib import contextmanager

from psycopg import Connection
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.core.config import Settings


def configure_connection(conn: Connection) -> None:
    # pgvector lives in the "extensions" schema on Supabase; make its type and
    # operators (e.g. <=>) resolvable without schema-qualifying every query.
    conn.execute("set search_path to public, extensions")
    # pgvector >= 0.8: when filters (owner, selected documents) remove many HNSW
    # candidates, keep scanning instead of returning fewer than LIMIT rows.
    row = conn.execute("select extversion from pg_extension where extname = 'vector'").fetchone()
    version = row["extversion"] if isinstance(row, dict) else (row[0] if row else None)
    if version and tuple(int(x) for x in version.split(".")[:2]) >= (0, 8):
        conn.execute("set hnsw.iterative_scan = relaxed_order")
    conn.commit()


def create_pool(settings: Settings) -> ConnectionPool:
    return ConnectionPool(
        conninfo=settings.database_url.get_secret_value(),
        min_size=1,
        max_size=5,
        kwargs={"row_factory": dict_row},
        configure=configure_connection,
        open=False,
    )


@contextmanager
def connection(pool: ConnectionPool) -> Iterator[Connection]:
    """A connection in a transaction: committed on success, rolled back on error."""
    with pool.connection() as conn:
        yield conn
