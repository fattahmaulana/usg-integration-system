"""Phase 3 end-to-end with the FHIR adapter against a real FHIR R4 server (HAPI, test profile).

FHIR ServiceRequest -> order + worklist -> images -> ImagingStudy in FHIR, ServiceRequest completed.
Needs USGIS_ADAPTER=fhir and USGIS_ADAPTER_URL=http://fhir:8080/fhir in .env (CI sets them).
"""

import time
from typing import Any

import generate
import pytest
import requests
from conftest import BASE, SYNTH, compose, storescu, wait_until
from test_phase2 import worklist_has

FHIR = "http://127.0.0.1:8081/fhir"
STUDY = 80001  # synthetic generator: PatientID SYN80001, accession ACC080001
ACSN = {"type": {"coding": [{"system": "http://terminology.hl7.org/CodeSystem/v2-0203", "code": "ACSN"}]}}


def fhir_post(resource: dict[str, Any]) -> dict[str, Any]:
    r = requests.post(
        f"{FHIR}/{resource['resourceType']}",
        json=resource,
        headers={"Content-Type": "application/fhir+json"},
        timeout=30,
    )
    assert r.status_code == 201, r.text
    created: dict[str, Any] = r.json()
    return created


def fhir_get(path: str) -> dict[str, Any]:
    result: dict[str, Any] = requests.get(f"{FHIR}/{path}", timeout=30).json()
    return result


def service_request(patient_id: str, accession: str) -> dict[str, Any]:
    return fhir_post(
        {
            "resourceType": "ServiceRequest",
            "status": "active",
            "intent": "order",
            "identifier": [{**ACSN, "value": accession}],
            "code": {"text": "US ABDOMEN"},
            "subject": {"reference": f"Patient/{patient_id}"},
            "occurrenceDateTime": "2026-01-01T09:00:00+07:00",
        }
    )


@pytest.fixture(scope="module")
def fhir_patient() -> str:
    def up() -> bool:
        try:
            return requests.get(f"{FHIR}/metadata", timeout=5).status_code == 200
        except requests.ConnectionError:
            return False

    wait_until(up, 240, "HAPI FHIR server")
    patient = fhir_post(
        {
            "resourceType": "Patient",
            "identifier": [{"type": {"coding": [{"code": "MR"}]}, "value": f"SYN{STUDY:05d}"}],
            "name": [{"given": ["Synthetic"], "family": "Fhir"}],
            "gender": "female",
            "birthDate": "1990-01-01",
        }
    )
    return str(patient["id"])


def test_fhir_order_flows_into_worklist_and_back(admin: requests.Session, fhir_patient: str) -> None:
    accession = f"ACC{STUDY:06d}"
    sr = service_request(fhir_patient, accession)

    def pulled() -> bool:
        return admin.get(f"{BASE}/api/orders/{accession}", timeout=30).status_code == 200

    wait_until(pulled, 60, "order pulled from FHIR")
    order = admin.get(f"{BASE}/api/orders/{accession}", timeout=30).json()
    assert order["external_id"] == sr["id"] and order["patient_mrn"] == f"SYN{STUDY:05d}"
    assert worklist_has(accession)

    generate.main(SYNTH / "phase3", studies=1, per_study=2, start=STUDY)
    sent = storescu("phase3")
    assert sent.returncode == 0, sent.stdout + sent.stderr

    uid = generate.uid("study", str(STUDY))
    query = f"ImagingStudy?identifier=urn:dicom:uid|urn:oid:{uid}"
    wait_until(lambda: fhir_get(query).get("total") == 1, 60, "ImagingStudy in FHIR")
    study = fhir_get(query)["entry"][0]["resource"]
    assert study["basedOn"] == [{"reference": f"ServiceRequest/{sr['id']}"}]
    assert study["subject"] == {"reference": f"Patient/{fhir_patient}"}
    assert study["numberOfInstances"] >= 1
    assert f"StudyInstanceUIDs={uid}" in study["note"][0]["text"]

    wait_until(lambda: fhir_get(f"ServiceRequest/{sr['id']}")["status"] == "completed", 60, "ServiceRequest completed")

    time.sleep(8)  # several more sync cycles: retries and re-pulls must not duplicate anything
    assert fhir_get(query)["total"] == 1


def test_contract_test_passes_against_fhir_server(fhir_patient: str) -> None:
    service_request(fhir_patient, "CONTRACT0001")
    r = compose("exec", "-T", "sync", "python", "-m", "usgis", "contract-test")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "adapter conforms" in r.stdout


def test_link_mode_patient_link_opens_exactly_that_patient(admin: requests.Session, fhir_patient: str) -> None:
    """docs/adapters.md link mode: /api/patients/<MRN>/viewer, after login, opens that patient's studies only."""
    from conftest import ADMIN
    from playwright.sync_api import sync_playwright

    mrn = f"SYN{STUDY:05d}"
    # Exact match: "SYN0010" is a prefix of SYN00101..SYN00109 (phase 2) but no patient's MRN.
    assert admin.get(f"{BASE}/api/patients/SYN0010/viewer", allow_redirects=False, timeout=30).status_code == 404
    r = admin.get(f"{BASE}/api/patients/{mrn}/viewer", allow_redirects=False, timeout=30)
    uid = generate.uid("study", str(STUDY))
    assert r.status_code == 302 and r.headers["location"] == f"/viewer?StudyInstanceUIDs={uid}"

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_context(ignore_https_errors=True, viewport={"width": 1280, "height": 800}).new_page()
        page.goto(f"{BASE}/api/patients/{mrn}/viewer")  # not logged in yet: goes through the login page
        page.wait_for_url(lambda url: "/login" in url and "next=" in url)
        page.fill("#u", ADMIN[0])
        page.fill("#p", ADMIN[1])
        with page.expect_response(lambda r: "/frames/" in r.url and r.status == 200, timeout=60_000):
            page.click("button")
        page.wait_for_selector("canvas", timeout=30_000)
        page.wait_for_timeout(2000)
        page.screenshot(path=str(SYNTH.parent / "link-mode.png"))
        browser.close()

    log = admin.get(f"{BASE}/api/audit", params={"limit": 50}, timeout=30).json()
    assert any(e["action"] == "patient.viewer_opened" and e["entity_id"] == mrn for e in log)
