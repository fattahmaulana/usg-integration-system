"""Shared helpers. Needs the stack running with the test profile:
`docker compose --profile test up -d` and env USG_ADMIN_USER, USG_ADMIN_PASSWORD, USG_CA_CERT (Caddy root.crt).
"""

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
import requests

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "synth"))

BASE = os.environ.get("USG_BASE_URL", "https://localhost")
ADMIN = (os.environ["USG_ADMIN_USER"], os.environ["USG_ADMIN_PASSWORD"])
CA = os.environ["USG_CA_CERT"]
SYNTH = ROOT / "build" / "synth"


def compose(*args: str, timeout: int = 120) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", "compose", "--profile", "test", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def storescu(folder: str, calling_aet: str = "USGSIM", service: str = "simulator") -> subprocess.CompletedProcess[str]:
    """Send every file in build/synth/<folder> from a simulator container."""
    return compose(
        "exec",
        "-T",
        service,
        "storescu",
        "+sd",
        "-aet",
        calling_aet,
        "-aec",
        "USGIS",
        "orthanc",
        "4242",
        f"/data/{folder}",
    )


def findscu(accession: str) -> tuple[bool, str]:
    """Worklist C-FIND as the simulator. Returns (accepted, responses); `-v` also echoes the request, so the
    request part is cut off to avoid matching our own query."""
    r = compose(
        "exec", "-T", "simulator", "findscu", "-W", "-v", "-aet", "USGSIM", "-aec", "USGIS", "orthanc", "4242",
        "-k", f"AccessionNumber={accession}", "-k", "PatientID", "-k", "PatientName",
    )  # fmt: skip
    out = r.stdout + r.stderr
    accepted = r.returncode == 0 and "Final Find Response (Success)" in out
    return accepted, "".join(out.split("Find Response:")[1:]) if accepted else out


def sql(query: str) -> subprocess.CompletedProcess[str]:
    return compose("exec", "-T", "postgres", "psql", "-U", "orthanc", "-d", "usgis", "-tAc", query)


def login(username: str, password: str) -> requests.Session:
    s = requests.Session()
    s.verify = CA
    r = s.post(f"{BASE}/api/login", json={"username": username, "password": password}, timeout=30)
    assert r.status_code == 200, r.text
    return s


def wait_until(check: "object", timeout: float = 90, what: str = "condition") -> None:
    deadline = time.monotonic() + timeout
    while not check():  # type: ignore[operator]
        if time.monotonic() > deadline:
            pytest.fail(f"timed out waiting for {what}")
        time.sleep(2)


@pytest.fixture(scope="session")
def admin() -> requests.Session:
    def ready() -> bool:
        try:
            return requests.get(f"{BASE}/api/health", verify=CA, timeout=5).status_code == 200
        except requests.ConnectionError:
            return False

    wait_until(ready, 180, "core API")

    def device_registered() -> bool:
        # Orthanc refuses queries until ingest has registered the simulator from devices/*.yaml.
        return findscu("NONE")[0]

    wait_until(device_registered, 120, "device registration")
    return login(*ADMIN)
