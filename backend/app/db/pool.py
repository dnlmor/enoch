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
