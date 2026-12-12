"""Follow Orthanc's /changes feed. The cursor is stored with each processed change, so a restart resumes
exactly where it stopped and no image is skipped."""

import hashlib
import logging
import time
from pathlib import Path

import httpx

from . import audit, devices, linking, orders, worklist
from .db import Conn

log = logging.getLogger("usgis.ingest")


def sha256_of(orthanc: httpx.Client, instance_id: str) -> tuple[str, int]:
    h, size = hashlib.sha256(), 0
    with orthanc.stream("GET", f"/instances/{instance_id}/file") as r:
        r.raise_for_status()
        for chunk in r.iter_bytes():
            h.update(chunk)
            size += len(chunk)
    return h.hexdigest(), size


def candidate(conn: Conn, column: str, value: str) -> linking.Candidate | None:
    if not value:
        return None
    query = {
        "accession_number": "SELECT o.id, o.status, p.mrn FROM orders o JOIN patient p ON p.id = o.patient_id"
        " WHERE o.accession_number = %s",
        "study_instance_uid": "SELECT o.id, o.status, p.mrn FROM orders o JOIN patient p ON p.id = o.patient_id"
        " WHERE o.study_instance_uid = %s",
    }[column]
    r = conn.execute(query, (value,)).fetchone()
    return linking.Candidate(r["id"], r["status"], r["mrn"]) if r else None


def store_instance(conn: Conn, orthanc: httpx.Client, instance_id: str) -> bool:
    """Record one instance and, for a new study, link it. Returns True if an order changed state."""
    tags = orthanc.get(f"/instances/{instance_id}/simplified-tags").raise_for_status().json()
    sop, study_uid = tags["SOPInstanceUID"], tags["StudyInstanceUID"]
    if conn.execute("SELECT 1 FROM instance WHERE sop_instance_uid = %s", (sop,)).fetchone():
        return False  # resent image

    order_changed = False
    if not conn.execute("SELECT 1 FROM study WHERE study_instance_uid = %s", (study_uid,)).fetchone():
        accession, patient_id = tags.get("AccessionNumber", ""), tags.get("PatientID", "")
        d = linking.decide(
            patient_id,
            candidate(conn, "accession_number", accession),
            candidate(conn, "study_instance_uid", study_uid),
        )
        study_orthanc_id = orthanc.get(f"/instances/{instance_id}/study").raise_for_status().json()["ID"]
        conn.execute(
            "INSERT INTO study (study_instance_uid, orthanc_id, order_id, link_status, pending_reason,"
            " dicom_patient_id, dicom_patient_name, dicom_accession) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            (
                study_uid,
                study_orthanc_id,
                d.order_id,
                "auto" if d.order_id else "pending",
                d.reason,
                patient_id,
                tags.get("PatientName", ""),
                accession,
            ),
        )
        if d.order_id:
            orders.images_received(conn, d.order_id, study_uid)
            audit.append(conn, "system", "study.linked_auto", "study", study_uid, order_id=d.order_id)
            order_changed = True
        else:
            audit.append(conn, "system", "study.queued", "study", study_uid, reason=d.reason)

    digest, size = sha256_of(orthanc, instance_id)
    conn.execute(
        "INSERT INTO instance (sop_instance_uid, study_instance_uid, series_instance_uid, orthanc_id, sha256,"
        " size_bytes) VALUES (%s, %s, %s, %s, %s, %s)",
        (sop, study_uid, tags["SeriesInstanceUID"], instance_id, digest, size),
    )
    audit.append(conn, "system", "instance.received", "instance", sop, sha256=digest)
    return order_changed


def run_once(conn: Conn, orthanc: httpx.Client, worklist_dir: Path) -> int:
    """Process one page of changes. Returns how many changes were handled."""
    since = conn.execute("SELECT seq FROM ingest_cursor WHERE id = 1").fetchone()["seq"]  # type: ignore[index]
    page = orthanc.get("/changes", params={"since": since, "limit": 100}).raise_for_status().json()
    for change in page["Changes"]:
        with conn.transaction():
            changed = False
            if change["ChangeType"] == "NewInstance":
                try:
                    changed = store_instance(conn, orthanc, change["ID"])
                except httpx.HTTPStatusError as e:
                    if e.response.status_code != 404:
                        raise
                    log.warning("instance %s deleted before ingest", change["ID"])
            conn.execute("UPDATE ingest_cursor SET seq = %s WHERE id = 1", (change["Seq"],))
        if changed:
            worklist.sync(conn, worklist_dir)
    return len(page["Changes"])


DEVICE_RESYNC_S = 30


def loop(conn: Conn, orthanc: httpx.Client, worklist_dir: Path, device_list: list[devices.Device]) -> None:
    next_device_sync = 0.0
    while True:
        try:
            # Orthanc forgets modalities registered over REST when it restarts; until they are pushed again
            # every device is rejected. Re-push them regularly (cheap: one request per device).
            if time.monotonic() >= next_device_sync:
                devices.sync(orthanc, device_list)
                next_device_sync = time.monotonic() + DEVICE_RESYNC_S
            if run_once(conn, orthanc, worklist_dir):
                continue
        except (httpx.HTTPError, OSError) as e:
            log.warning("ingest retrying after error: %s", e)
        time.sleep(2)
