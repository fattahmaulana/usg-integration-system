"""Phase 2 end-to-end: orders -> worklist -> images -> automatic linking -> verification queue -> audit.

Dataset: 20 studies x 2 images. Studies 101-119 carry the accession number from their order (operator picked
the patient from the worklist); study 120 has none (typed in by hand). Done criterion: >= 95% of images
linked automatically, every other image in the verification queue, none lost.
"""

import time
from typing import Any

import generate
import pytest
import requests
from conftest import BASE, CA, SYNTH, compose, login, sql, storescu, wait_until

FIRST, COUNT, PER_STUDY, NO_ACCESSION = 101, 20, 2, 120
NUMBERS = range(FIRST, FIRST + COUNT)


def acc(n: int) -> str:
    return f"ACC{n:06d}"


def findscu(accession: str) -> str:
    r = compose(
        "exec", "-T", "simulator", "findscu", "-W", "-v", "-aet", "USGSIM", "-aec", "USGIS", "orthanc", "4242",
        "-k", f"AccessionNumber={accession}", "-k", "PatientID", "-k", "PatientName",
    )  # fmt: skip
    assert r.returncode == 0, r.stdout + r.stderr
    return r.stdout + r.stderr


def our_studies(admin: requests.Session) -> dict[str, dict[str, Any]]:
    uids = {generate.uid("study", str(n)) for n in NUMBERS}
    rows = admin.get(f"{BASE}/api/studies", params={"limit": 1000}, timeout=30).json()
    return {r["study_instance_uid"]: r for r in rows if r["study_instance_uid"] in uids}


@pytest.fixture(scope="module")
def received(admin: requests.Session) -> dict[str, dict[str, Any]]:
    for n in NUMBERS:
        r = admin.post(
            f"{BASE}/api/orders",
            json={
                "accession_number": acc(n),
                "patient": {"mrn": f"SYN{n:05d}", "name": f"Synthetic Patient {n}", "sex": "O"},
                "procedure_description": "US ABDOMEN",
                "station_aet": "USGSIM",
                "scheduled_at": "2026-01-01T08:00:00+07:00",
            },
            timeout=30,
        )
        assert r.status_code == 201, r.text
    wait_until(lambda: acc(FIRST) in findscu(acc(FIRST)), 30, "worklist entry")

    generate.main(
        SYNTH / "phase2",
        studies=COUNT,
        per_study=PER_STUDY,
        start=FIRST,
        no_accession=frozenset({NO_ACCESSION}),
    )
    sent = storescu("phase2")
    assert sent.returncode == 0, sent.stdout + sent.stderr

    def all_in() -> bool:
        s = our_studies(admin)
        return len(s) == COUNT and sum(r["instances"] for r in s.values()) == COUNT * PER_STUDY

    wait_until(all_in, 90, "ingest of all images")
    return our_studies(admin)


def test_worklist_serves_scheduled_order(admin: requests.Session) -> None:
    r = admin.post(
        f"{BASE}/api/orders",
        json={
            "patient": {"mrn": "SYN99999", "name": "Synthetic Worklist Probe"},
            "procedure_description": "US THYROID",
            "scheduled_at": "2026-01-01T09:00:00+07:00",
        },
        timeout=30,
    )
    assert r.status_code == 201, r.text
    accession = r.json()["accession_number"]
    out = findscu(accession)
    assert accession in out and "SYN99999" in out


def test_95_percent_linked_automatically_rest_queued(received: dict[str, dict[str, Any]]) -> None:
    images = COUNT * PER_STUDY
    auto = sum(r["instances"] for r in received.values() if r["link_status"] == "auto")
    pending = [r for r in received.values() if r["link_status"] == "pending"]
    print(f"auto-linked images: {auto}/{images} = {auto / images:.0%}; queued studies: {len(pending)}")
    assert auto / images >= 0.95
    assert auto + sum(r["instances"] for r in pending) == images  # nothing lost
    assert [r["pending_reason"] for r in pending] == ["no_matching_order"]


def test_linked_orders_leave_the_worklist(admin: requests.Session, received: dict[str, Any]) -> None:
    order = admin.get(f"{BASE}/api/orders/{acc(FIRST)}", timeout=30).json()
    assert order["status"] == "images_received"
    assert acc(FIRST) not in findscu(acc(FIRST))
    assert acc(NO_ACCESSION) in findscu(acc(NO_ACCESSION))  # still waiting for its images


def test_manual_link_from_queue(admin: requests.Session, received: dict[str, Any]) -> None:
    uid = generate.uid("study", str(NO_ACCESSION))
    r = admin.post(f"{BASE}/api/studies/{uid}/link", json={"accession_number": acc(NO_ACCESSION)}, timeout=30)
    assert r.status_code == 200, r.text
    assert our_studies(admin)[uid]["link_status"] == "manual"
    again = admin.post(f"{BASE}/api/studies/{uid}/link", json={"accession_number": acc(FIRST)}, timeout=30)
    assert again.status_code == 409


def test_resend_creates_no_duplicates(admin: requests.Session, received: dict[str, Any]) -> None:
    sent = storescu("phase2")
    assert sent.returncode == 0, sent.stdout + sent.stderr
    time.sleep(8)  # ingest polls every 2 s; give any (wrong) duplicate time to show up
    studies = our_studies(admin)
    assert sum(r["instances"] for r in studies.values()) == COUNT * PER_STUDY


def test_every_file_has_sha256(received: dict[str, Any]) -> None:
    r = sql("SELECT count(*) FILTER (WHERE sha256 ~ '^[0-9a-f]{64}$' AND size_bytes > 0), count(*) FROM instance")
    good, total = r.stdout.strip().split("|")
    assert good == total and int(total) >= COUNT * PER_STUDY


def test_roles(admin: requests.Session) -> None:
    r = admin.post(
        f"{BASE}/api/users",
        json={"username": "dr.test", "password": "synthetic-pass-123", "role": "doctor"},
        timeout=30,
    )
    assert r.status_code in (201, 409), r.text
    doctor = login("dr.test", "synthetic-pass-123")
    assert doctor.get(f"{BASE}/dicom-web/studies", timeout=30).status_code == 200
    assert doctor.get(f"{BASE}/api/studies", timeout=30).status_code == 200
    denied = doctor.post(
        f"{BASE}/api/orders",
        json={
            "patient": {"mrn": "X", "name": "X"},
            "procedure_description": "X",
            "scheduled_at": "2026-01-01T00:00:00Z",
        },
        timeout=30,
    )
    assert denied.status_code == 403
    assert doctor.get(f"{BASE}/api/audit", timeout=30).status_code == 403
    assert doctor.post(f"{BASE}/dicom-web/studies", data=b"", timeout=30).status_code == 403  # STOW is admin-only


def test_wrong_password_rejected() -> None:
    r = requests.post(f"{BASE}/api/login", json={"username": "dr.test", "password": "nope"}, verify=CA, timeout=30)
    assert r.status_code == 401


def test_audit_chain_verifies_and_cannot_be_edited(admin: requests.Session, received: dict[str, Any]) -> None:
    v = admin.get(f"{BASE}/api/audit/verify", timeout=30).json()
    assert v == {"ok": True, "first_broken_seq": None}
    actions = {r["action"] for r in admin.get(f"{BASE}/api/audit", params={"limit": 1000}, timeout=30).json()}
    assert {
        "order.created",
        "study.linked_auto",
        "study.queued",
        "instance.received",
        "auth.login",
    } <= actions
    for stmt in ("UPDATE audit_log SET actor = 'x'", "DELETE FROM audit_log", "TRUNCATE audit_log"):
        r = sql(stmt)
        assert r.returncode != 0 and "append-only" in r.stderr, stmt
