"""The Docker Compose migration runner never touches the Supabase project."""

import pytest

from app.db.migrate import DEFAULT_DIR, migrate


def test_a_supabase_url_is_refused():
    with pytest.raises(SystemExit):
        migrate("postgresql://postgres.x:pw@aws-1-eu-west-3.pooler.supabase.com:5432/postgres")


def test_the_migrations_are_found_in_order():
    files = sorted(p.name for p in DEFAULT_DIR.glob("*.sql"))
    assert files and files[0].endswith("_enable_pgvector.sql")
