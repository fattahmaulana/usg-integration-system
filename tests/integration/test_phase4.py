"""Phase 4: outages must not lose images or notifications, the system must say when it is unhealthy,
and a backup must restore to an identical, verifiable state. Disruptive: runs after phases 1-3.

CI puts DICOM storage on a small dedicated filesystem (tests/integration/compose.test.yaml) for the disk-full test.
"""

import subprocess
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import generate
import pytest
import requests
from conftest import ADMIN, BASE, CA, SYNTH, compose, login, sql, storescu, wait_until
from test_phase3 import fhir_get, fhir_post, service_request

NETWORK, FHIR_CONTAINER = "usgis_default", "usgis-fhir-1"
LOGS = SYNTH.parent / "logs"


def save_logs(name: str, since: str | None = None) -> None:
    LOGS.mkdir(exist_ok=True)
    args = ["logs", "--no-color", "--timestamps"] + (["--since", since] if since else [])
    out = compose(*args, timeout=120)
    (LOGS / f"{name}.log").write_text(out.stdout + out.stderr, encoding="utf-8")


@pytest.fixture(autouse=True)
def service_logs(request: pytest.FixtureRequest) -> Iterator[None]:
    """Keep each fault test's service logs as CI evidence."""
    start = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    yield
    save_logs(request.node.name, start)


def status() -> tuple[int, dict[str, Any]]:
    r = requests.get(f"{BASE}/api/status", verify=CA, timeout=60)
    try:
        return r.status_code, r.json()
    except ValueError:
        return r.status_code, {}


def prepare(n: int) -> str:
    """Two synthetic images of study n in build/synth/p4-<n>; returns the folder name."""
    folder = f"p4-{n}"
    generate.main(SYNTH / folder, studies=1, per_study=2, start=n)
    return folder


def ingested(admin: requests.Session, n: int) -> int:
    uid = generate.uid("study", str(n))
    rows = admin.get(f"{BASE}/api/studies", params={"limit": 1000}, timeout=30).json()
    return next((r["instances"] for r in rows if r["study_instance_uid"] == uid), 0)


def test_status_ok_when_healthy() -> None:
    code, body = status()
    assert code == 200, body
    assert body["status"] == "ok" and body["disk_free_percent"] > 10


def test_ingest_down_resumes_without_loss(admin: requests.Session) -> None:
    folder = prepare(90001)
    compose("stop", "ingest")
    try:
        sent = storescu(folder)
        assert sent.returncode == 0, sent.stdout + sent.stderr  # Orthanc accepted and stored the images
        time.sleep(5)
        assert ingested(admin, 90001) == 0
    finally:
        compose("start", "ingest")
    wait_until(lambda: ingested(admin, 90001) == 2, 90, "ingest to catch up after restart")


def test_orthanc_down_device_is_told_to_retry(admin: requests.Session) -> None:
    folder = prepare(90002)
    compose("stop", "orthanc")
    try:
        failed = storescu(folder)
        assert failed.returncode != 0, "a send to a stopped server must fail, so the device keeps and retries it"
        code, body = status()
        assert code == 503 and "orthanc_unreachable" in body["problems"], body
    finally:
        compose("start", "orthanc")
    wait_until(lambda: storescu(folder).returncode == 0, 120, "device retry to succeed")
    wait_until(lambda: ingested(admin, 90002) == 2, 90, "ingest after Orthanc restart")
    wait_until(lambda: status()[0] == 200, 60, "status back to ok")


def test_database_down_device_is_told_to_retry(admin: requests.Session) -> None:
    folder = prepare(90003)
    compose("stop", "postgres")
    try:
        failed = storescu(folder)
        print("store while database down:", failed.returncode, (failed.stdout + failed.stderr)[-300:])
        assert failed.returncode != 0, "Orthanc cannot index without its database: the device must be told"
        assert status()[0] != 200
    finally:
        compose("start", "postgres")
    wait_until(lambda: storescu(folder).returncode == 0, 180, "device retry to succeed")
    wait_until(lambda: ingested(admin, 90003) == 2, 120, "ingest after database restart")
    wait_until(lambda: status()[0] == 200, 120, "status back to ok")


def test_simrs_network_cut_notification_delivered_later(admin: requests.Session) -> None:
    n = 90004
    patient = fhir_post(
        {"resourceType": "Patient", "identifier": [{"value": f"SYN{n:05d}"}], "name": [{"text": "Synthetic Cut"}]}
    )
    sr = service_request(patient["id"], f"ACC{n:06d}")
    wait_until(lambda: admin.get(f"{BASE}/api/orders/ACC{n:06d}", timeout=30).status_code == 200, 60, "order pulled")

    subprocess.run(["docker", "network", "disconnect", NETWORK, FHIR_CONTAINER], check=True)
    try:
        assert storescu(prepare(n)).returncode == 0
        attempts = (
            "SELECT coalesce(max(x.attempts), 0) FROM outbox x JOIN orders o ON o.id = x.order_id"
            f" WHERE o.accession_number = 'ACC{n:06d}' AND x.kind = 'images_received' AND x.done_at IS NULL"
        )
        wait_until(lambda: int(sql(attempts).stdout.strip() or 0) >= 1, 60, "a failed delivery attempt")
    finally:
        subprocess.run(["docker", "network", "connect", "--alias", "fhir", NETWORK, FHIR_CONTAINER], check=True)

    query = f"ImagingStudy?identifier=urn:dicom:uid|urn:oid:{generate.uid('study', str(n))}"
    wait_until(lambda: fhir_get(query).get("total") == 1, 120, "delivery after the network came back")
    wait_until(lambda: fhir_get(f"ServiceRequest/{sr['id']}")["status"] == "completed", 60, "status delivered")


def test_disk_full_rejects_then_recovers(admin: requests.Session) -> None:
    # Big blocks first, then small files: ext4 keeps a little room after the first ENOSPC.
    fill = (
        "mkdir -p /var/lib/orthanc/db/usgis-fill && cd /var/lib/orthanc/db/usgis-fill"
        " && dd if=/dev/zero of=big bs=1M 2>/dev/null; i=0;"
        " while head -c 4096 /dev/zero > f$i 2>/dev/null; do i=$((i+1)); done; sync;"
        " df -k /var/lib/orthanc/db | tail -1"
    )
    folder = prepare(90005)
    df = compose("exec", "-T", "orthanc", "sh", "-c", fill).stdout.split()
    print("disk after fill (df -k):", df)
    try:
        assert int(df[3]) < 16, f"disk not full: {df}"
        code, body = status()
        assert code == 503 and "disk_low" in body["problems"], body
        failed = storescu(folder)
        out = failed.stdout + failed.stderr
        print("store while disk full:", failed.returncode, out[-300:])
        assert failed.returncode != 0 or "Failed" in out, "the device must be told the store failed"
        time.sleep(5)
        assert ingested(admin, 90005) == 0
    finally:
        compose("exec", "-T", "orthanc", "rm", "-rf", "/var/lib/orthanc/db/usgis-fill")
    wait_until(lambda: storescu(folder).returncode == 0, 60, "store after freeing space")
    wait_until(lambda: ingested(admin, 90005) == 2, 60, "ingest after freeing space")
    wait_until(lambda: status()[0] == 200, 60, "status back to ok")


def test_password_change_and_disable(admin: requests.Session) -> None:
    pw1, pw2 = "synthetic-pass-p4-1", "synthetic-pass-p4-2"
    r = admin.post(f"{BASE}/api/users", json={"username": "op.p4", "password": pw1, "role": "operator"}, timeout=30)
    assert r.status_code == 201, r.text
    op = login("op.p4", pw1)
    wrong = op.post(f"{BASE}/api/users/me/password", json={"current_password": "x", "new_password": pw2}, timeout=30)
    assert wrong.status_code == 403
    ok = op.post(f"{BASE}/api/users/me/password", json={"current_password": pw1, "new_password": pw2}, timeout=30)
    assert ok.status_code == 200
    assert op.get(f"{BASE}/api/studies", timeout=30).status_code == 401  # every session ended
    login("op.p4", pw2)
    assert admin.post(f"{BASE}/api/users/op.p4/disable", timeout=30).status_code == 200
    gone = requests.post(f"{BASE}/api/login", json={"username": "op.p4", "password": pw2}, verify=CA, timeout=30)
    assert gone.status_code == 401
    assert admin.post(f"{BASE}/api/users/{ADMIN[0]}/disable", timeout=30).status_code == 409


def test_security_headers() -> None:
    h = requests.get(f"{BASE}/login", verify=CA, timeout=30).headers
    assert "max-age" in h["strict-transport-security"]
    assert h["x-content-type-options"] == "nosniff" and h["x-frame-options"] == "SAMEORIGIN"
    assert "server" not in h


def test_backup_and_restore_round_trip(admin: requests.Session) -> None:
    """Last test: destroys all containers and volumes, then restores from the backup alone."""

    def snapshot(s: requests.Session) -> list[tuple[str, int, str]]:
        rows = s.get(f"{BASE}/api/studies", params={"limit": 1000}, timeout=30).json()
        return sorted((r["study_instance_uid"], r["instances"], r["link_status"]) for r in rows)

    before = snapshot(admin)
    assert len(before) >= 25
    backup = compose("run", "--rm", "backup", "backup.sh", timeout=900)
    assert backup.returncode == 0, backup.stdout[-2000:] + backup.stderr[-2000:]

    save_logs("before-restore")
    assert compose("down", "-v", timeout=300).returncode == 0
    wiped = compose("run", "--rm", "backup", "sh", "-c", "find /dicom -mindepth 1 -delete; ls -A /dicom | wc -l")
    assert wiped.stdout.strip().endswith("0"), wiped.stdout + wiped.stderr

    restore = compose("run", "--rm", "backup", "restore.sh", "latest", timeout=900)
    assert restore.returncode == 0, restore.stdout[-2000:] + restore.stderr[-2000:]
    assert compose("up", "-d", timeout=900).returncode == 0
    # New volumes mean a new Caddy CA: fetch it before talking HTTPS again.
    wait_until(
        lambda: compose("cp", "caddy:/data/caddy/pki/authorities/local/root.crt", CA).returncode == 0, 120, "Caddy CA"
    )

    def api_up() -> bool:
        try:
            return requests.get(f"{BASE}/api/health", verify=CA, timeout=5).status_code == 200
        except requests.RequestException:
            return False

    wait_until(api_up, 180, "API after restore")
    fresh = login(*ADMIN)
    assert snapshot(fresh) == before
    assert fresh.get(f"{BASE}/api/audit/verify", timeout=30).json()["ok"] is True
    verify = compose("exec", "-T", "ingest", "python", "-m", "usgis", "verify-files", timeout=600)
    print(verify.stdout.strip())
    assert verify.returncode == 0 and " 0 mismatches" in verify.stdout, verify.stdout + verify.stderr
    uid = before[0][0]
    assert fresh.get(f"{BASE}/dicom-web/studies/{uid}/instances", timeout=30).status_code == 200
