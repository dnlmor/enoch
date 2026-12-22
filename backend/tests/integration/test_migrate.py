"""The Docker Compose migration runner applies every migration once (plain Postgres)."""

import psycopg
import pytest

from app.db.migrate import migrate
from tests.integration.conftest import TEST_DATABASE_URL

pytestmark = pytest.mark.integration


def test_migrations_apply_once_and_record_their_versions(pool):
    # The session fixture has already applied the migrations directly; start clean.
    with psycopg.connect(TEST_DATABASE_URL, autocommit=True) as conn:
        conn.execute("drop schema if exists public cascade; create schema public;")
    first = migrate(TEST_DATABASE_URL)
    assert first and first == sorted(first)
    assert migrate(TEST_DATABASE_URL) == []  # nothing new the second time
    with psycopg.connect(TEST_DATABASE_URL) as conn:
        tables = {
            r[0]
            for r in conn.execute(
                "select tablename from pg_tables where schemaname = 'public'"
            ).fetchall()
        }
    assert {"documents", "chunks", "conversations", "messages", "schema_migrations"} <= tables
