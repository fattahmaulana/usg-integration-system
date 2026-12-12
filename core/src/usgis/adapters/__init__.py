"""Pick the SIMRS adapter from USGIS_ADAPTER: none (default), rest, fhir, or "package.module:ClassName"."""

import importlib
from collections.abc import Mapping
from typing import Self

from .base import Adapter, Order, OrderRef, Patient, Study
from .fhir import FhirAdapter
from .rest import RestAdapter

__all__ = ["Adapter", "Order", "OrderRef", "Patient", "Study", "load"]


class NoAdapter:
    """No SIMRS ("link mode"): orders are typed in by staff, notifications are dropped."""

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> Self:
        return cls()

    def pending_orders(self) -> list[Order]:
        return []

    def patient(self, mrn: str) -> Patient | None:
        return None

    def images_received(self, order: OrderRef, study: Study) -> None:
        pass

    def update_status(self, order: OrderRef, status: str) -> None:
        pass


BUILT_IN: dict[str, type[Adapter]] = {"none": NoAdapter, "rest": RestAdapter, "fhir": FhirAdapter}


def load(env: Mapping[str, str]) -> Adapter:
    name = env.get("USGIS_ADAPTER", "none")
    if name in BUILT_IN:
        return BUILT_IN[name].from_env(env)
    module, _, cls = name.partition(":")
    if not cls:
        raise ValueError(f"USGIS_ADAPTER={name!r}: use none, rest, fhir or package.module:ClassName")
    adapter: Adapter = getattr(importlib.import_module(module), cls).from_env(env)
    return adapter
