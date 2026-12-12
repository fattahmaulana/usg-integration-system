"""Adapter tests: the REST adapter against the reference mock SIMRS, FHIR mapping on sample resources."""

import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from usgis import adapters, sync
from usgis.adapters import contract
from usgis.adapters.fhir import imaging_study, orders_from_bundle
from usgis.adapters.rest import RestAdapter

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools" / "mock_simrs"))
import app as mock_simrs  # noqa: E402


@pytest.fixture
def rest() -> RestAdapter:
    client = TestClient(mock_simrs.app, headers={"Authorization": f"Bearer {mock_simrs.TOKEN}"})
    return RestAdapter(client)


def test_rest_adapter_passes_contract(rest: RestAdapter) -> None:
    assert contract.run(rest) == []
    assert contract.TEST_STUDY_UID in mock_simrs.IMAGES
    mock_simrs.ORDERS["SR-1"]["status"] = "pending"


def test_rest_adapter_maps_orders(rest: RestAdapter) -> None:
    [o] = rest.pending_orders()
    assert (o.external_id, o.accession_number, o.patient_mrn) == ("SR-1", "REST0001", "SYN70001")
    assert o.scheduled_at.utcoffset() is not None
    p = rest.patient("SYN70001")
    assert p is not None and p.name == "Synthetic Rest Patient"


def test_contract_catches_a_broken_adapter() -> None:
    class Broken(adapters.NoAdapter):
        def pending_orders(self) -> list[adapters.Order]:
            return [adapters.Order("X", "M1", "US", datetime(2026, 1, 1))]  # naive time, patient unknown

    failures = contract.run(Broken())
    assert any("time zone" in f for f in failures)
    assert any("cannot be found" in f for f in failures)


def test_contract_rejects_wrong_token() -> None:
    bad = RestAdapter(TestClient(mock_simrs.app, headers={"Authorization": "Bearer wrong"}))
    assert any("401" in f for f in contract.run(bad))


def test_load_by_name_and_custom_class() -> None:
    assert isinstance(adapters.load({}), adapters.NoAdapter)
    custom = adapters.load({"USGIS_ADAPTER": "usgis.adapters:NoAdapter"})
    assert isinstance(custom, adapters.NoAdapter)
    with pytest.raises(ValueError):
        adapters.load({"USGIS_ADAPTER": "nonsense"})


BUNDLE = {
    "resourceType": "Bundle",
    "entry": [
        {
            "resource": {
                "resourceType": "ServiceRequest",
                "id": "42",
                "status": "active",
                "identifier": [
                    {"type": {"coding": [{"code": "ACSN"}]}, "value": "FHIR0001"},
                    {"value": "other"},
                ],
                "code": {"coding": [{"display": "US Abdomen"}]},
                "subject": {"reference": "Patient/7"},
                "occurrenceDateTime": "2026-01-01T08:00:00+07:00",
            }
        },
        {
            "resource": {
                "resourceType": "ServiceRequest",
                "id": "43",
                "subject": {"reference": "Patient/missing"},
            }
        },
        {
            "resource": {
                "resourceType": "Patient",
                "id": "7",
                "identifier": [{"type": {"coding": [{"code": "MR"}]}, "value": "SYN80001"}],
                "name": [{"given": ["Synthetic"], "family": "Fhir"}],
                "gender": "female",
                "birthDate": "1990-01-01",
            }
        },
    ],
}


def test_fhir_bundle_to_orders() -> None:
    [o] = orders_from_bundle(BUNDLE)  # order 43 has no resolvable patient and is skipped
    assert (o.external_id, o.accession_number, o.procedure_description) == ("42", "FHIR0001", "US Abdomen")
    assert o.patient is not None and (o.patient.mrn, o.patient.name, o.patient.sex) == (
        "SYN80001",
        "Synthetic Fhir",
        "F",
    )


def test_fhir_imaging_study_references_order_and_patient() -> None:
    sr = BUNDLE["entry"][0]["resource"]  # type: ignore[index]
    study = adapters.Study("1.2.3", "https://h/viewer?StudyInstanceUIDs=1.2.3", 2, datetime(2026, 1, 1, tzinfo=UTC))
    r = imaging_study(sr, adapters.OrderRef("42", "FHIR0001"), study)
    assert r["subject"] == {"reference": "Patient/7"}
    assert r["basedOn"] == [{"reference": "ServiceRequest/42"}]
    assert r["identifier"][0]["value"] == "urn:oid:1.2.3"
    assert r["numberOfInstances"] == 2


def test_backoff_grows_and_caps() -> None:
    assert [sync.backoff(n) for n in (1, 2, 3)] == [30, 60, 120]
    assert sync.backoff(50) == sync.MAX_BACKOFF_S
