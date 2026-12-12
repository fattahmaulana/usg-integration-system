"""Order rules shared by the REST API, the ingest worker and the SIMRS sync worker."""

import secrets
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field
from pydicom.uid import generate_uid

from . import audit
from .db import Conn

# DICOM SH (16 chars); also safe as a worklist file name.
Accession = Annotated[str, Field(pattern=r"^[A-Za-z0-9._-]{1,16}$")]


class Patient(BaseModel):
    mrn: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    birth_date: date | None = None
    sex: Literal["M", "F", "O"] | None = None


class NewOrder(BaseModel):
    """Validates every order, whether typed by staff or pulled from a SIMRS (a trust boundary either way)."""

    accession_number: Accession | None = None
    patient: Patient
    procedure_description: str = Field(min_length=1, max_length=64)
    station_aet: str | None = Field(default=None, max_length=16)
    scheduled_at: datetime
    external_id: str | None = Field(default=None, max_length=200)


class Conflict(Exception):
    pass


def create(conn: Conn, actor: str, o: NewOrder) -> str:
    """Create an order and its patient (upserted by MRN). Returns the accession number. Caller syncs the worklist."""
    accession = o.accession_number or "U" + secrets.token_hex(6).upper()
    p = o.patient
    with conn.transaction():
        row = conn.execute(
            "INSERT INTO patient (mrn, name, birth_date, sex) VALUES (%s, %s, %s, %s)"
            " ON CONFLICT (mrn) DO UPDATE SET name = EXCLUDED.name, birth_date = EXCLUDED.birth_date,"
            " sex = EXCLUDED.sex RETURNING id",
            (p.mrn, p.name, p.birth_date, p.sex),
        ).fetchone()
        assert row is not None
        if conn.execute("SELECT 1 FROM orders WHERE accession_number = %s", (accession,)).fetchone():
            raise Conflict("accession number already exists")
        if o.external_id and conn.execute("SELECT 1 FROM orders WHERE external_id = %s", (o.external_id,)).fetchone():
            raise Conflict("external id already exists")
        conn.execute(
            "INSERT INTO orders (accession_number, patient_id, procedure_description, station_aet,"
            " scheduled_at, study_instance_uid, external_id) VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (
                accession,
                row["id"],
                o.procedure_description,
                o.station_aet,
                o.scheduled_at,
                generate_uid(),
                o.external_id,
            ),
        )
        audit.append(conn, actor, "order.created", "order", accession, external_id=o.external_id)
    return accession


def notify(conn: Conn, kind: str, order_id: int, study_uid: str | None = None, status: str | None = None) -> None:
    """Queue a SIMRS notification, only for orders that came from a SIMRS. Call inside the change's transaction."""
    conn.execute(
        "INSERT INTO outbox (kind, order_id, study_instance_uid, status)"
        " SELECT %s, id, %s, %s FROM orders WHERE id = %s AND external_id IS NOT NULL",
        (kind, study_uid, status, order_id),
    )


def images_received(conn: Conn, order_id: int, study_uid: str) -> None:
    """A study was linked to the order: advance its status and tell the SIMRS. Call inside a transaction."""
    notify(conn, "images_received", order_id, study_uid=study_uid)
    moved = conn.execute(
        "UPDATE orders SET status = 'images_received', updated_at = now() WHERE id = %s AND status = 'scheduled'",
        (order_id,),
    ).rowcount
    if moved:
        notify(conn, "status", order_id, status="images_received")
