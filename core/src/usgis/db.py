from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row

MIGRATIONS = Path(__file__).resolve().parents[2] / "migrations"

Conn = psycopg.Connection[dict[str, Any]]


def connect(url: str, timezone: str) -> Conn:
    # autocommit: every `with conn.transaction()` block is a real transaction; dates come back in clinic time.
    return psycopg.connect(url, row_factory=dict_row, autocommit=True, options=f"-c timezone={timezone}")


def migrate(conn: Conn) -> list[str]:
    """Apply core/migrations/*.sql in name order, each once. Safe to call from several processes."""
    applied = []
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(4242001)")
        conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version text PRIMARY KEY)")
        done = {r["version"] for r in conn.execute("SELECT version FROM schema_migrations")}
        for f in sorted(MIGRATIONS.glob("*.sql")):
            if f.name not in done:
                conn.execute(f.read_text(encoding="utf-8").encode())
                conn.execute("INSERT INTO schema_migrations VALUES (%s)", (f.name,))
                applied.append(f.name)
    return applied
