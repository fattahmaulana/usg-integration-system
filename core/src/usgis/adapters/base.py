"""The SIMRS adapter interface: four calls. See docs/adapters.md."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol, Self


@dataclass(frozen=True)
class Patient:
    mrn: str
    name: str
    birth_date: date | None = None
    sex: str | None = None  # "M", "F" or "O"


@dataclass(frozen=True)
class Order:
    external_id: str  # the SIMRS's own id for the order; used for every later call
    patient_mrn: str
    procedure_description: str
    scheduled_at: datetime  # timezone-aware
    accession_number: str | None = None  # generated if the SIMRS has none
    station_aet: str | None = None
    patient: Patient | None = None  # if given, patient() is not called


@dataclass(frozen=True)
class OrderRef:
    external_id: str
    accession_number: str


@dataclass(frozen=True)
class Study:
    study_instance_uid: str
    viewer_url: str
    instances: int
    received_at: datetime


class Adapter(Protocol):
    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> Self:
        """Build the adapter from environment variables (URL, token, ...)."""
        ...

    def pending_orders(self) -> list[Order]:
        """Orders the SIMRS wants performed. Returning one already pulled is harmless."""
        ...

    def patient(self, mrn: str) -> Patient | None:
        """Patient by medical record number, or None if unknown."""
        ...

    def images_received(self, order: OrderRef, study: Study) -> None:
        """A study was linked to the order. May be called again for the same study: must be idempotent."""
        ...

    def update_status(self, order: OrderRef, status: str) -> None:
        """Order status changed here: "images_received" or "cancelled". Must be idempotent."""
        ...
