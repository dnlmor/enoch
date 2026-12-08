"""One connection pool per process, opened at startup and closed at shutdown."""

from collections.abc import Iterator
from contextlib import contextmanager

from psycopg import Connection
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.core.config import Settings


def create_pool(settings: Settings) -> ConnectionPool:
    return ConnectionPool(
        conninfo=settings.database_url.get_secret_value(),
        min_size=1,
        max_size=5,
        kwargs={"row_factory": dict_row},
        open=False,
    )


@contextmanager
def connection(pool: ConnectionPool) -> Iterator[Connection]:
    """A connection in a transaction: committed on success, rolled back on error."""
    with pool.connection() as conn:
        yield conn
