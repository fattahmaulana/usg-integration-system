"""SIMRS sync worker: pull pending orders, deliver queued notifications (outbox) with retry."""

import logging
import time
from dataclasses import asdict
from pathlib import Path

from pydantic import ValidationError

from . import orders, worklist
from .adapters import Adapter, OrderRef, Study
from .db import Conn

log = logging.getLogger("usgis.sync")
MAX_BACKOFF_S = 3600


def backoff(attempts: int) -> int:
    """Seconds until the next try: 30 s, 60 s, 2 min ... capped at one hour."""
    return int(min(30 * 2 ** (attempts - 1), MAX_BACKOFF_S))


def pull(conn: Conn, adapter: Adapter, actor: str) -> int:
    created = 0
    for o in adapter.pending_orders():
        if conn.execute("SELECT 1 FROM orders WHERE external_id = %s", (o.external_id,)).fetchone():
            continue
        patient = o.patient or adapter.patient(o.patient_mrn)
        if patient is None:
            log.warning("order %s skipped: patient not found in SIMRS", o.external_id)
            continue
        try:
            new = orders.NewOrder.model_validate({**asdict(o), "patient": asdict(patient)})
            orders.create(conn, actor, new)
            created += 1
        except (ValidationError, orders.Conflict) as e:
            # Never log patient data: the order id and the rule that failed are enough to fix it in the SIMRS.
            reason = e.errors()[0]["loc"] if isinstance(e, ValidationError) else e
            log.warning("order %s rejected: %s", o.external_id, reason)
    return created


def push(conn: Conn, adapter: Adapter, public_url: str) -> int:
    due = conn.execute(
        "SELECT x.id, x.kind, x.status, x.attempts, x.study_instance_uid, o.external_id, o.accession_number,"
        " s.received_at,"
        " (SELECT count(*) FROM instance i WHERE i.study_instance_uid = x.study_instance_uid) AS instances"
        " FROM outbox x JOIN orders o ON o.id = x.order_id"
        " LEFT JOIN study s ON s.study_instance_uid = x.study_instance_uid"
        " WHERE x.done_at IS NULL AND x.next_attempt_at <= now() ORDER BY x.id LIMIT 50"
    ).fetchall()
    for r in due:
        ref = OrderRef(r["external_id"], r["accession_number"])
        try:
            if r["kind"] == "images_received":
                uid = r["study_instance_uid"]
                viewer = f"{public_url}/viewer?StudyInstanceUIDs={uid}"
                adapter.images_received(ref, Study(uid, viewer, r["instances"], r["received_at"]))
            else:
                adapter.update_status(ref, r["status"])
            conn.execute("UPDATE outbox SET done_at = now(), last_error = NULL WHERE id = %s", (r["id"],))
        except Exception as e:  # noqa: BLE001 - adapter code is third-party; any failure means retry later
            attempts = r["attempts"] + 1
            conn.execute(
                "UPDATE outbox SET attempts = %s, last_error = %s,"
                " next_attempt_at = now() + make_interval(secs => %s) WHERE id = %s",
                (attempts, f"{type(e).__name__}: {e}"[:500], backoff(attempts), r["id"]),
            )
            log.warning("notification %s for order %s failed (attempt %d): %s", r["id"], ref.external_id, attempts, e)
    return len(due)


def loop(conn: Conn, adapter: Adapter, worklist_dir: Path, public_url: str, interval: int) -> None:
    actor = f"adapter:{type(adapter).__name__}"
    while True:
        try:
            if pull(conn, adapter, actor):
                worklist.sync(conn, worklist_dir)
        except Exception as e:  # noqa: BLE001 - a SIMRS outage must not stop notification delivery
            log.warning("pulling orders failed: %s", e)
        push(conn, adapter, public_url)
        time.sleep(interval)
