"""Append-only audit log with a SHA-256 hash chain. Never put patient names in `details`."""

import hashlib
import json
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from typing import Any

from .db import Conn

GENESIS = "0" * 64


def chain_hash(prev_hash: str, record: str) -> str:
    return hashlib.sha256((prev_hash + record).encode()).hexdigest()


def append(conn: Conn, actor: str, action: str, entity: str, entity_id: str, **details: Any) -> None:
    """Call inside the caller's transaction so the audit row commits with the change it describes."""
    conn.execute("SELECT pg_advisory_xact_lock(4242002)")  # one writer at a time keeps the chain linear
    last = conn.execute("SELECT hash FROM audit_log ORDER BY seq DESC LIMIT 1").fetchone()
    prev = last["hash"] if last else GENESIS
    record = json.dumps(
        {
            "ts": datetime.now(UTC).isoformat(),
            "actor": actor,
            "action": action,
            "entity": entity,
            "entity_id": entity_id,
            "details": details,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    conn.execute(
        "INSERT INTO audit_log (actor, action, entity, entity_id, record, prev_hash, hash)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s)",
        (actor, action, entity, entity_id, record, prev, chain_hash(prev, record)),
    )


def first_break(rows: Iterable[Mapping[str, Any]]) -> int | None:
    """Return the seq of the first row whose chain does not verify, or None if all rows verify."""
    prev = GENESIS
    for r in rows:
        if r["prev_hash"] != prev or r["hash"] != chain_hash(prev, r["record"]):
            return int(r["seq"])
        prev = r["hash"]
    return None


def verify(conn: Conn) -> int | None:
    return first_break(conn.execute("SELECT seq, record, prev_hash, hash FROM audit_log ORDER BY seq"))
