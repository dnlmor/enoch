"""Apply the SQL migrations to a plain Postgres + pgvector database (Docker Compose).

    python -m app.db.migrate            # uses DATABASE_URL

Each file in supabase/migrations (or MIGRATIONS_DIR) is applied once, in name order, in
its own transaction, and recorded in public.schema_migrations, so restarting the
container applies only new files. The Supabase project enoch-dev is migrated with the
Supabase CLI (`make db-push`) instead: this refuses a supabase.com URL.
"""

import logging
import os
import sys
from pathlib import Path

import psycopg

logger = logging.getLogger(__name__)

DEFAULT_DIR = Path(__file__).resolve().parents[3] / "supabase" / "migrations"


def migrate(url: str, directory: Path = DEFAULT_DIR) -> list[str]:
    """Applies the migrations not yet recorded; returns their names."""
    if "supabase.com" in url:
        raise SystemExit("Refusing to migrate a Supabase database: use `make db-push`.")
    files = sorted(directory.glob("*.sql"))
    if not files:
        raise SystemExit(f"No migrations found in {directory}")
    applied: list[str] = []
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute("create schema if not exists extensions")  # Supabase has it built in
        conn.execute(
            "create table if not exists public.schema_migrations "
            "(version text primary key, applied_at timestamptz not null default now())"
        )
        done = {r[0] for r in conn.execute("select version from public.schema_migrations")}
        for path in files:
            if path.stem in done:
                continue
            with conn.transaction():
                conn.execute(path.read_text(encoding="utf-8"))
                conn.execute(
                    "insert into public.schema_migrations (version) values (%s)", (path.stem,)
                )
            applied.append(path.stem)
            logger.info("Applied migration %s", path.name)
    return applied


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    url = os.environ.get("DATABASE_URL")
    if not url:
        sys.exit("DATABASE_URL is not set")
    directory = Path(os.environ.get("MIGRATIONS_DIR", DEFAULT_DIR))
    applied = migrate(url, directory)
    logger.info("Migrations up to date (%d applied now)", len(applied))


if __name__ == "__main__":
    main()
