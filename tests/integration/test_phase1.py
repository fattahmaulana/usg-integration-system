"""Phase 1 end-to-end: simulator -> Orthanc -> DICOMweb via Caddy -> OHIF.

Needs the stack running (`docker compose up -d`) and these env vars:
USG_ADMIN_USER, USG_ADMIN_PASSWORD, USG_CA_CERT (Caddy's root.crt). Optional USG_BASE_URL.
"""

import os
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
import requests
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "synth"))
import generate  # noqa: E402

BASE = os.environ.get("USG_BASE_URL", "https://localhost")
AUTH = (os.environ["USG_ADMIN_USER"], os.environ["USG_ADMIN_PASSWORD"])
CA = os.environ["USG_CA_CERT"]
SYNTH = ROOT / "build" / "synth"


def storescu(calling_aet: str) -> subprocess.CompletedProcess[str]:
    cmd = [
        "docker",
        "compose",
        "--profile",
        "test",
        "run",
        "--rm",
        "simulator",
        "storescu",
        "+sd",
        "-aet",
        calling_aet,
        "-aec",
        "USGIS",
        "orthanc",
        "4242",
        "/data",
    ]
    return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=120)


def get(path: str) -> requests.Response:
    return requests.get(BASE + path, auth=AUTH, verify=CA, timeout=30)


@pytest.fixture(scope="module")
def study_uid() -> Iterator[str]:
    deadline = time.monotonic() + 180
    while True:
        try:
            if get("/dicom-web/studies").status_code == 200:
                break
        except requests.ConnectionError:
            pass
        if time.monotonic() > deadline:
            pytest.fail("stack not ready after 180 s")
        time.sleep(3)

    files = generate.main(SYNTH)
    assert len(files) == 3
    sent = storescu("USGSIM")
    assert sent.returncode == 0, sent.stdout + sent.stderr
    yield generate.uid("study", "1")


def instances(study: str) -> list[dict[str, object]]:
    r = get(f"/dicom-web/studies/{study}/instances")
    assert r.status_code == 200, r.text
    result: list[dict[str, object]] = r.json()
    return result


def test_study_stored_and_queryable(study_uid: str) -> None:
    assert len(instances(study_uid)) == 3


def test_resend_creates_no_duplicates(study_uid: str) -> None:
    again = storescu("USGSIM")
    assert again.returncode == 0, again.stdout + again.stderr
    assert len(instances(study_uid)) == 3


def test_unknown_device_is_rejected(study_uid: str) -> None:
    rogue = storescu("ROGUE")
    assert rogue.returncode != 0, "store from an unregistered AE title must fail"


def test_dicomweb_requires_login() -> None:
    assert requests.get(BASE + "/dicom-web/studies", verify=CA, timeout=30).status_code == 401
    bad = requests.get(BASE + "/dicom-web/studies", auth=(AUTH[0], "wrong"), verify=CA, timeout=30)
    assert bad.status_code == 401


def test_frame_renders(study_uid: str) -> None:
    series = get(f"/dicom-web/studies/{study_uid}/series").json()[0]["0020000E"]["Value"][0]
    sop = generate.uid("sop", "1", "1")
    r = get(f"/dicom-web/studies/{study_uid}/series/{series}/instances/{sop}/frames/1/rendered")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("image/")


def test_viewer_loads_pixels(study_uid: str) -> None:
    shot = ROOT / "build" / "viewer.png"
    with sync_playwright() as p:
        browser = p.chromium.launch()
        # Chromium takes no per-context CA; the requests-based tests verify Caddy's cert.
        ctx = browser.new_context(
            http_credentials={"username": AUTH[0], "password": AUTH[1]},
            ignore_https_errors=True,
            viewport={"width": 1280, "height": 800},
        )
        page = ctx.new_page()
        with page.expect_response(lambda r: "/frames/" in r.url and r.status == 200, timeout=60_000):
            page.goto(f"{BASE}/viewer?StudyInstanceUIDs={study_uid}")
        page.wait_for_selector("canvas", timeout=30_000)
        page.wait_for_timeout(3000)
        page.screenshot(path=str(shot))
        browser.close()
    assert shot.stat().st_size > 0
