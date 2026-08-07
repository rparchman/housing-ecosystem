"""
Minimal SQL migration runner (no Alembic dependency needed).

Applies every .sql file in db/migrations/, in filename order, that hasn't
already been recorded in the schema_migrations table. Each file runs in
its own transaction.

Usage:
    DATABASE_URL=postgresql://user:pass@localhost:5432/housing python3 db/migrate.py
"""
import os
import sys
from pathlib import Path

import psycopg2

MIGRATIONS_DIR = Path(__file__).parent / "migrations"


def get_database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        print("ERROR: DATABASE_URL env var is not set.", file=sys.stderr)
        sys.exit(1)
    return url


def ensure_migrations_table(cur):
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            filename    TEXT PRIMARY KEY,
            applied_at  TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )


def applied_migrations(cur):
    cur.execute("SELECT filename FROM schema_migrations")
    return {row[0] for row in cur.fetchall()}


def run():
    conn = psycopg2.connect(get_database_url())
    conn.autocommit = False
    try:
        with conn:
            with conn.cursor() as cur:
                ensure_migrations_table(cur)

        with conn.cursor() as cur:
            already_applied = applied_migrations(cur)

        migration_files = sorted(MIGRATIONS_DIR.glob("*.sql"))
        if not migration_files:
            print("No migration files found in db/migrations/.")
            return

        for path in migration_files:
            if path.name in already_applied:
                print(f"skip  {path.name} (already applied)")
                continue

            sql = path.read_text()
            print(f"apply {path.name}")
            with conn:
                with conn.cursor() as cur:
                    cur.execute(sql)
                    cur.execute(
                        "INSERT INTO schema_migrations (filename) VALUES (%s)",
                        (path.name,),
                    )
        print("Migrations complete.")
    finally:
        conn.close()


if __name__ == "__main__":
    run()
