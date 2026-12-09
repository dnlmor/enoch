"""Shared fixture: a real Postgres with the project's migrations applied."""

import os
from pathlib import Path

import psycopg
import pytest
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.db.pool import configure_connection

MIGRATIONS = Path(__file__).resolve().parents[3] / "supabase" / "migrations"
TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")


@pytest.fixture(scope="session")
def pool():
    if not TEST_DATABASE_URL:
        pytest.skip("TEST_DATABASE_URL not set")
    if "supabase.com" in TEST_DATABASE_URL:
        pytest.fail("Refusing to run destructive tests against a Supabase database")

    with psycopg.connect(TEST_DATABASE_URL, autocommit=True) as conn:
        conn.execute("drop schema if exists public cascade; create schema public;")
        conn.execute("create schema if not exists extensions")  # Supabase has it built in
        for migration in sorted(MIGRATIONS.glob("*.sql")):
            conn.execute(migration.read_text())

    p = ConnectionPool(
        TEST_DATABASE_URL,
        kwargs={"row_factory": dict_row},
        configure=configure_connection,
        open=True,
    )
    yield p
    p.close()
