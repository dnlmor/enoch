"""Runs against a real Postgres with the project's migrations applied.

Set TEST_DATABASE_URL to a disposable database (never enoch-dev!), e.g. the
pgvector service container in CI. Skipped when the variable is not set.
"""

import os
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.db.documents import PostgresDocumentRepository
from app.ingestion.pdf_parser import PageText

pytestmark = pytest.mark.integration

MIGRATIONS = Path(__file__).resolve().parents[3] / "supabase" / "migrations"
TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")


@pytest.fixture(scope="module")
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

    p = ConnectionPool(TEST_DATABASE_URL, kwargs={"row_factory": dict_row}, open=True)
    yield p
    p.close()


@pytest.fixture
def repo(pool):
    return PostgresDocumentRepository(pool)


def new_doc(repo, owner, sha="a" * 64):
    return repo.create(
        owner_id=owner,
        filename="r.pdf",
        storage_key=f"{owner}/{uuid4()}.pdf",
        sha256=sha,
        size_bytes=100,
        page_count=2,
    )


def test_create_get_and_list_are_scoped_to_owner(repo):
    owner, other = uuid4(), uuid4()
    doc = new_doc(repo, owner)

    assert repo.get(owner, doc.id).filename == "r.pdf"
    assert repo.get(other, doc.id) is None
    assert [d.id for d in repo.list(owner)] == [doc.id]
    assert repo.list(other) == []


def test_same_file_twice_for_one_owner_is_refused_by_the_database(repo):
    owner = uuid4()
    new_doc(repo, owner, sha="b" * 64)
    with pytest.raises(psycopg.errors.UniqueViolation):
        new_doc(repo, owner, sha="b" * 64)
    new_doc(repo, uuid4(), sha="b" * 64)  # a different owner may upload the same file


def test_status_lifecycle_and_pages(repo):
    owner = uuid4()
    doc = new_doc(repo, owner, sha="c" * 64)

    assert repo.mark_processing(owner, doc.id) is True
    assert repo.mark_processing(owner, doc.id) is False  # cannot be claimed twice
    repo.mark_ready(
        owner, doc.id, pages=[PageText(1, "one"), PageText(2, "two")], title="T", author=None
    )

    ready = repo.get(owner, doc.id)
    assert (ready.status, ready.title) == ("ready", "T")
    assert [p.text for p in repo.get_pages(owner, doc.id)] == ["one", "two"]
    assert repo.get_pages(uuid4(), doc.id) == []


def test_delete_cascades_to_pages(repo, pool):
    owner = uuid4()
    doc = new_doc(repo, owner, sha="d" * 64)
    repo.mark_ready(owner, doc.id, pages=[PageText(1, "x")], title=None, author=None)

    assert repo.delete(uuid4(), doc.id) is False  # not the owner
    assert repo.delete(owner, doc.id) is True

    with pool.connection() as conn:
        left = conn.execute(
            "select count(*) as n from document_pages where document_id = %s", (doc.id,)
        ).fetchone()
    assert left["n"] == 0


def test_nul_free_text_and_unicode_roundtrip(repo):
    owner = uuid4()
    doc = new_doc(repo, owner, sha="e" * 64)
    text = "Résumé — €12 (≈ 3%) 漢字"
    repo.mark_ready(owner, doc.id, pages=[PageText(1, text)], title=None, author=None)
    assert repo.get_pages(owner, doc.id)[0].text == text


def test_startup_recovery_fails_stuck_documents(repo):
    owner = uuid4()
    stuck = new_doc(repo, owner, sha="f" * 64)
    repo.mark_processing(owner, stuck.id)

    assert repo.fail_interrupted() >= 1
    assert repo.get(owner, stuck.id).error_code == "processing_interrupted"


def test_row_level_security_is_enabled(pool):
    with pool.connection() as conn:
        rows = conn.execute(
            """select relname, relrowsecurity from pg_class
               where relname in ('documents', 'document_pages')"""
        ).fetchall()
    assert {r["relname"]: r["relrowsecurity"] for r in rows} == {
        "documents": True,
        "document_pages": True,
    }
