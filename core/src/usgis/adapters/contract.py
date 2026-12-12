"""Contract test any adapter must pass. Runs in our test suite and, against a SIMRS staging system, via
`docker compose run --rm core python -m usgis contract-test` (writes test notifications: never run it in production).

The SIMRS must have at least one pending order. Returns a list of failures; empty means the adapter conforms.
"""

from datetime import UTC, datetime

from pydantic import ValidationError

from ..orders import NewOrder
from .base import Adapter, OrderRef, Study

UNKNOWN_MRN = "USGIS-CONTRACT-NO-SUCH-PATIENT"
TEST_STUDY_UID = "2.25.1000000000000000000000000000000001"  # synthetic UID; marks contract-test traffic


def run(adapter: Adapter, write: bool = True) -> list[str]:
    failures: list[str] = []

    def check(name: str, fn: object) -> object:
        try:
            return fn()  # type: ignore[operator]
        except Exception as e:  # noqa: BLE001 - any error from third-party adapter code is a contract failure
            failures.append(f"{name}: {type(e).__name__}: {e}")
            return None

    orders = check("pending_orders()", adapter.pending_orders)
    if not orders:
        failures.append("pending_orders(): returned no orders; create one pending order in the SIMRS first")
        return failures
    assert isinstance(orders, list)

    for o in orders:
        if o.scheduled_at.tzinfo is None:
            failures.append(f"order {o.external_id}: scheduled_at has no time zone")
        if not o.external_id:
            failures.append("an order has an empty external_id")
    first = orders[0]

    patient = first.patient or check(f"patient({first.patient_mrn!r})", lambda: adapter.patient(first.patient_mrn))
    if patient is None:
        failures.append(f"order {first.external_id}: its patient {first.patient_mrn!r} cannot be found")
    else:
        try:
            NewOrder.model_validate(
                {
                    "accession_number": first.accession_number,
                    "patient": vars(patient),
                    "procedure_description": first.procedure_description,
                    "station_aet": first.station_aet,
                    "scheduled_at": first.scheduled_at,
                    "external_id": first.external_id,
                }
            )
        except ValidationError as e:
            failures.append(f"order {first.external_id} would be rejected: {e}")

    if check(f"patient({UNKNOWN_MRN!r})", lambda: adapter.patient(UNKNOWN_MRN)) is not None:
        failures.append("patient() must return None for an unknown MRN")

    if write:
        ref = OrderRef(first.external_id, first.accession_number or "CONTRACTTEST")
        study = Study(TEST_STUDY_UID, "https://usgis.invalid/viewer", 1, datetime.now(UTC))
        for attempt in ("first", "repeated"):  # a retry must be accepted, not fail or duplicate
            check(f"images_received() {attempt}", lambda: adapter.images_received(ref, study))
            check(f"update_status() {attempt}", lambda: adapter.update_status(ref, "images_received"))
    return failures
