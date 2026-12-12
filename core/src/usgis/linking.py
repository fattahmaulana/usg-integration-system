"""Decide which order an incoming study belongs to. Pure logic: no I/O, so every rule has a unit test."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Candidate:
    order_id: int
    status: str
    patient_mrn: str


@dataclass(frozen=True)
class Decision:
    order_id: int | None
    reason: str | None  # why the study goes to the verification queue; None when linked


def decide(dicom_patient_id: str, by_accession: Candidate | None, by_study_uid: Candidate | None) -> Decision:
    """Accession number first, then the Study Instance UID the worklist assigned. Anything doubtful waits
    for a human: a wrong-patient link is worse than a manual step."""
    order = by_accession or by_study_uid
    if order is None:
        return Decision(None, "no_matching_order")
    if by_accession and by_study_uid and by_accession.order_id != by_study_uid.order_id:
        return Decision(None, "accession_and_study_uid_disagree")
    if order.status == "cancelled":
        return Decision(None, "order_cancelled")
    if dicom_patient_id and dicom_patient_id != order.patient_mrn:
        return Decision(None, "patient_id_mismatch")
    return Decision(order.order_id, None)
