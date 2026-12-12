"""Reference SIMRS for the REST adapter contract (docs/adapters.md). In-memory, synthetic data only.

SIMRS teams: these four endpoints are all you implement. Run: uvicorn app:app --port 9000
"""

from typing import Any

from fastapi import FastAPI, Header, HTTPException

app = FastAPI(title="Mock SIMRS")
TOKEN = "synthetic-test-token"  # noqa: S105 - test fixture, not a real secret

PATIENTS = {"SYN70001": {"mrn": "SYN70001", "name": "Synthetic Rest Patient", "birth_date": "1990-01-01", "sex": "F"}}
ORDERS: dict[str, dict[str, Any]] = {
    "SR-1": {
        "external_id": "SR-1",
        "accession_number": "REST0001",
        "patient_mrn": "SYN70001",
        "procedure_description": "US ABDOMEN",
        "scheduled_at": "2026-01-01T08:00:00+07:00",
        "station_aet": "USGSIM",
        "status": "pending",
    }
}
IMAGES: dict[str, dict[str, Any]] = {}  # keyed by study_instance_uid, so a repeated call changes nothing


def authorize(authorization: str | None) -> None:
    if authorization != f"Bearer {TOKEN}":
        raise HTTPException(401)


@app.get("/orders")
def pending_orders(status: str, authorization: str | None = Header(None)) -> list[dict[str, Any]]:
    authorize(authorization)
    return [o for o in ORDERS.values() if o["status"] == status]


@app.get("/patients/{mrn}")
def patient(mrn: str, authorization: str | None = Header(None)) -> dict[str, Any]:
    authorize(authorization)
    if mrn not in PATIENTS:
        raise HTTPException(404)
    return PATIENTS[mrn]


@app.post("/orders/{external_id}/images")
def images_received(external_id: str, body: dict[str, Any], authorization: str | None = Header(None)) -> dict[str, str]:
    authorize(authorization)
    if external_id not in ORDERS:
        raise HTTPException(404)
    IMAGES[body["study_instance_uid"]] = {"external_id": external_id, **body}
    return {"status": "ok"}


@app.put("/orders/{external_id}/status")
def update_status(external_id: str, body: dict[str, Any], authorization: str | None = Header(None)) -> dict[str, str]:
    authorize(authorization)
    if external_id not in ORDERS:
        raise HTTPException(404)
    ORDERS[external_id]["status"] = body["status"]
    return {"status": "ok"}
