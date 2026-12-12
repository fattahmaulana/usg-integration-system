"""Phase 1 end-to-end: simulator -> Orthanc -> DICOMweb via Caddy -> OHIF."""

from collections.abc import Iterator

import generate
import pytest
import requests
from conftest import ADMIN, BASE, CA, SYNTH, storescu, wait_until
from playwright.sync_api import sync_playwright


@pytest.fixture(scope="module")
def study_uid(admin: requests.Session) -> Iterator[str]:
    wait_until(lambda: admin.get(f"{BASE}/dicom-web/studies", timeout=30).status_code == 200, 120, "DICOMweb")
    assert len(generate.main(SYNTH / "phase1")) == 3
    sent = storescu("phase1")
    assert sent.returncode == 0, sent.stdout + sent.stderr
    yield generate.uid("study", "1")


def instances(admin: requests.Session, study: str) -> list[dict[str, object]]:
    r = admin.get(f"{BASE}/dicom-web/studies/{study}/instances", timeout=30)
    assert r.status_code == 200, r.text
    result: list[dict[str, object]] = r.json()
    return result


def test_study_stored_and_queryable(admin: requests.Session, study_uid: str) -> None:
    assert len(instances(admin, study_uid)) == 3


def test_resend_creates_no_duplicates(admin: requests.Session, study_uid: str) -> None:
    again = storescu("phase1")
    assert again.returncode == 0, again.stdout + again.stderr
    assert len(instances(admin, study_uid)) == 3


def test_unknown_ae_title_is_rejected(study_uid: str) -> None:
    assert storescu("phase1", calling_aet="ROGUE").returncode != 0


def test_known_ae_title_from_wrong_ip_is_rejected(study_uid: str) -> None:
    assert storescu("phase1", service="simulator-rogue").returncode != 0


def test_dicomweb_requires_login() -> None:
    assert requests.get(f"{BASE}/dicom-web/studies", verify=CA, timeout=30).status_code == 401
    viewer = requests.get(f"{BASE}/", verify=CA, timeout=30, allow_redirects=False)
    assert viewer.status_code == 302 and viewer.headers["location"] == "/login"


def test_frame_renders(admin: requests.Session, study_uid: str) -> None:
    series = admin.get(f"{BASE}/dicom-web/studies/{study_uid}/series", timeout=30).json()[0]["0020000E"]["Value"][0]
    sop = generate.uid("sop", "1", "1")
    r = admin.get(f"{BASE}/dicom-web/studies/{study_uid}/series/{series}/instances/{sop}/frames/1/rendered", timeout=30)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("image/")


def test_viewer_loads_pixels_after_login(study_uid: str) -> None:
    shot = SYNTH.parent / "viewer.png"
    with sync_playwright() as p:
        browser = p.chromium.launch()
        # Chromium takes no per-context CA; the requests-based tests verify Caddy's cert.
        page = browser.new_context(ignore_https_errors=True, viewport={"width": 1280, "height": 800}).new_page()
        page.goto(f"{BASE}/viewer?StudyInstanceUIDs={study_uid}")
        page.wait_for_url("**/login")
        page.fill("#u", ADMIN[0])
        page.fill("#p", ADMIN[1])
        page.click("button")
        page.wait_for_url(lambda url: "/login" not in url)
        with page.expect_response(lambda r: "/frames/" in r.url and r.status == 200, timeout=60_000):
            page.goto(f"{BASE}/viewer?StudyInstanceUIDs={study_uid}")
        page.wait_for_selector("canvas", timeout=30_000)
        page.wait_for_timeout(3000)
        page.screenshot(path=str(shot))
        browser.close()
    assert shot.stat().st_size > 0
