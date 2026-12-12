"""HL7 FHIR R4 adapter: reads ServiceRequest + Patient, writes ImagingStudy and ServiceRequest.status.

Mapping (docs/adapters.md):
- ServiceRequest.id -> external_id; identifier with type ACSN -> accession number
- ServiceRequest.code -> procedure description; occurrenceDateTime (else authoredOn) -> scheduled time
- Patient.identifier with type MR (else the first) -> MRN
- images received -> ImagingStudy (conditional create on the Study Instance UID), ServiceRequest -> completed
- cancelled -> ServiceRequest revoked
"""

from collections.abc import Mapping
from datetime import UTC, date, datetime
from typing import Any, Self

import httpx

from .base import Order, OrderRef, Patient, Study
from .rest import client_from_env

V2_0203 = "http://terminology.hl7.org/CodeSystem/v2-0203"
STATUS = {"images_received": "completed", "cancelled": "revoked"}
GENDER = {"male": "M", "female": "F"}

Resource = dict[str, Any]


def _identifier(resource: Resource, type_code: str) -> str | None:
    ids = resource.get("identifier", [])
    for i in ids:
        if any(c.get("code") == type_code for c in i.get("type", {}).get("coding", [])):
            return str(i["value"])
    return None


def patient_from(p: Resource) -> Patient:
    mrn = _identifier(p, "MR") or str(p["identifier"][0]["value"])
    n = (p.get("name") or [{}])[0]
    name = n.get("text") or " ".join([*n.get("given", []), n.get("family", "")]).strip() or mrn
    birth = p.get("birthDate")
    return Patient(
        mrn=mrn,
        name=name,
        birth_date=date.fromisoformat(birth) if birth and len(birth) == 10 else None,
        sex=GENDER.get(p.get("gender", ""), "O"),
    )


def _text(concept: Resource) -> str:
    return str(concept.get("text") or next((c.get("display") for c in concept.get("coding", [])), None) or "IMAGING")


def orders_from_bundle(bundle: Resource) -> list[Order]:
    """Turn a ServiceRequest search Bundle (with _include=ServiceRequest:subject) into orders."""
    entries = [e["resource"] for e in bundle.get("entry", [])]
    patients = {f"Patient/{r['id']}": patient_from(r) for r in entries if r["resourceType"] == "Patient"}
    result = []
    for sr in (r for r in entries if r["resourceType"] == "ServiceRequest"):
        patient = patients.get(sr.get("subject", {}).get("reference", ""))
        if patient is None:
            continue  # no resolvable patient: leave it for the SIMRS to fix
        when = sr.get("occurrenceDateTime") or sr.get("authoredOn")
        scheduled = datetime.fromisoformat(when) if when and "T" in when else datetime.now(UTC)
        result.append(
            Order(
                external_id=str(sr["id"]),
                patient_mrn=patient.mrn,
                procedure_description=_text(sr.get("code", {}))[:64],
                scheduled_at=scheduled if scheduled.tzinfo else scheduled.replace(tzinfo=UTC),
                accession_number=_identifier(sr, "ACSN"),
                patient=patient,
            )
        )
    return result


def imaging_study(sr: Resource, order: OrderRef, study: Study) -> Resource:
    return {
        "resourceType": "ImagingStudy",
        "status": "available",
        "identifier": [
            {"system": "urn:dicom:uid", "value": f"urn:oid:{study.study_instance_uid}"},
            {"type": {"coding": [{"system": V2_0203, "code": "ACSN"}]}, "value": order.accession_number},
        ],
        "subject": sr["subject"],
        "basedOn": [{"reference": f"ServiceRequest/{sr['id']}"}],
        "started": study.received_at.isoformat(),
        "numberOfInstances": study.instances,
        "note": [{"text": f"Viewer: {study.viewer_url}"}],
    }


class FhirAdapter:
    def __init__(self, client: httpx.Client, order_query: str) -> None:
        self.http = client
        self.order_query = order_query

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> Self:
        client = client_from_env(env)
        client.headers["Accept"] = "application/fhir+json"
        client.headers["Cache-Control"] = "no-cache"  # some servers (HAPI) reuse search results for a minute
        # Default: every active request. Narrow it to ultrasound for a SIMRS that keeps all orders on one server.
        return cls(client, env.get("USGIS_FHIR_ORDER_QUERY") or "status=active")

    def pending_orders(self) -> list[Order]:
        url = f"/ServiceRequest?{self.order_query}&_include=ServiceRequest:subject&_count=200"
        return orders_from_bundle(self.http.get(url).raise_for_status().json())

    def patient(self, mrn: str) -> Patient | None:
        bundle = self.http.get("/Patient", params={"identifier": mrn}).raise_for_status().json()
        entries = bundle.get("entry", [])
        return patient_from(entries[0]["resource"]) if entries else None

    def images_received(self, order: OrderRef, study: Study) -> None:
        sr = self.http.get(f"/ServiceRequest/{order.external_id}").raise_for_status().json()
        self.http.post(
            "/ImagingStudy",
            json=imaging_study(sr, order, study),
            headers={
                "Content-Type": "application/fhir+json",
                # Conditional create: a retry finds the existing ImagingStudy instead of adding another.
                "If-None-Exist": f"identifier=urn:dicom:uid|urn:oid:{study.study_instance_uid}",
            },
        ).raise_for_status()

    def update_status(self, order: OrderRef, status: str) -> None:
        target = STATUS.get(status)
        if target is None:
            return
        r = self.http.get(f"/ServiceRequest/{order.external_id}").raise_for_status()
        sr = r.json()
        if sr.get("status") == target:
            return
        sr["status"] = target
        headers = {"Content-Type": "application/fhir+json"}
        if "etag" in r.headers:
            headers["If-Match"] = r.headers["etag"]  # don't overwrite a change made meanwhile in the SIMRS
        self.http.put(f"/ServiceRequest/{order.external_id}", json=sr, headers=headers).raise_for_status()
