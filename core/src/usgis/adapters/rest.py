"""Generic REST adapter: the SIMRS implements four HTTP endpoints, in any language (docs/adapters.md)."""

import ssl
from collections.abc import Mapping
from datetime import date, datetime
from typing import Any, Self
from urllib.parse import quote

import httpx

from .base import Order, OrderRef, Patient, Study


def client_from_env(env: Mapping[str, str]) -> httpx.Client:
    """HTTP client for a SIMRS: base URL, optional bearer token, optional private CA (USGIS_ADAPTER_CA)."""
    url, token, ca = (env.get(k) for k in ("USGIS_ADAPTER_URL", "USGIS_ADAPTER_TOKEN", "USGIS_ADAPTER_CA"))
    if not url:
        raise ValueError("set USGIS_ADAPTER_URL to the SIMRS base URL")
    return httpx.Client(
        base_url=url,
        headers={"Authorization": f"Bearer {token}"} if token else {},
        verify=ssl.create_default_context(cafile=ca) if ca else True,
        timeout=30,
    )


def _patient(d: Mapping[str, Any]) -> Patient:
    birth = d.get("birth_date")
    return Patient(
        mrn=str(d["mrn"]),
        name=str(d["name"]),
        birth_date=date.fromisoformat(birth) if birth else None,
        sex=d.get("sex"),
    )


class RestAdapter:
    def __init__(self, client: httpx.Client) -> None:
        self.http = client

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> Self:
        return cls(client_from_env(env))

    def pending_orders(self) -> list[Order]:
        rows = self.http.get("/orders", params={"status": "pending"}).raise_for_status().json()
        return [
            Order(
                external_id=str(r["external_id"]),
                patient_mrn=str(r["patient_mrn"]),
                procedure_description=str(r["procedure_description"]),
                scheduled_at=datetime.fromisoformat(r["scheduled_at"]),
                accession_number=r.get("accession_number"),
                station_aet=r.get("station_aet"),
                patient=_patient(r["patient"]) if r.get("patient") else None,
            )
            for r in rows
        ]

    def patient(self, mrn: str) -> Patient | None:
        r = self.http.get(f"/patients/{quote(mrn, safe='')}")
        if r.status_code == 404:
            return None
        return _patient(r.raise_for_status().json())

    def images_received(self, order: OrderRef, study: Study) -> None:
        self.http.post(
            f"/orders/{quote(order.external_id, safe='')}/images",
            json={
                "accession_number": order.accession_number,
                "study_instance_uid": study.study_instance_uid,
                "viewer_url": study.viewer_url,
                "instances": study.instances,
                "received_at": study.received_at.isoformat(),
            },
        ).raise_for_status()

    def update_status(self, order: OrderRef, status: str) -> None:
        self.http.put(
            f"/orders/{quote(order.external_id, safe='')}/status",
            json={"accession_number": order.accession_number, "status": status},
        ).raise_for_status()
