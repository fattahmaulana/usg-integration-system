"""Keep Orthanc's worklist folder equal to the set of scheduled orders (one .wl file per order)."""

from datetime import date, datetime
from pathlib import Path
from typing import Any

from pydicom.dataset import Dataset, FileMetaDataset
from pydicom.sequence import Sequence
from pydicom.uid import UID, ExplicitVRLittleEndian, generate_uid

from .db import Conn

MWL_FIND = UID("1.2.840.10008.5.1.4.31")


def dicom_name(name: str) -> str:
    # DICOM person names use '^' between parts; keep the free-text name as the family-name component.
    return name.replace("^", " ").strip()


def build(o: dict[str, Any]) -> Dataset:
    ds = Dataset()
    ds.file_meta = FileMetaDataset()
    ds.file_meta.MediaStorageSOPClassUID = MWL_FIND
    ds.file_meta.MediaStorageSOPInstanceUID = generate_uid()
    ds.file_meta.TransferSyntaxUID = ExplicitVRLittleEndian

    ds.SpecificCharacterSet = "ISO_IR 192"  # UTF-8
    ds.PatientName = dicom_name(o["name"])
    ds.PatientID = o["mrn"]
    birth: date | None = o["birth_date"]
    ds.PatientBirthDate = birth.strftime("%Y%m%d") if birth else ""
    ds.PatientSex = o["sex"] or ""
    ds.AccessionNumber = o["accession_number"]
    ds.StudyInstanceUID = o["study_instance_uid"]
    ds.RequestedProcedureID = o["accession_number"]
    ds.RequestedProcedureDescription = o["procedure_description"]

    when: datetime = o["scheduled_at"]
    step = Dataset()
    step.Modality = "US"
    step.ScheduledStationAETitle = o["station_aet"] or ""
    step.ScheduledProcedureStepStartDate = when.strftime("%Y%m%d")
    step.ScheduledProcedureStepStartTime = when.strftime("%H%M%S")
    step.ScheduledProcedureStepDescription = o["procedure_description"]
    step.ScheduledProcedureStepID = o["accession_number"]
    ds.ScheduledProcedureStepSequence = Sequence([step])
    return ds


def sync(conn: Conn, folder: Path) -> None:
    """Write files for scheduled orders, delete the rest. Idempotent, so a crash never leaves it wrong for long.

    shortcut: rewrites every scheduled order on each call; fine for a clinic's daily list, batch it if a
    site keeps thousands of open orders."""
    with conn.transaction():
        # core and ingest both call this; one at a time, or one could delete a file the other just wrote.
        conn.execute("SELECT pg_advisory_xact_lock(4242003)")
        rows = conn.execute(
            "SELECT o.accession_number, o.study_instance_uid, o.procedure_description, o.station_aet,"
            " o.scheduled_at, p.mrn, p.name, p.birth_date, p.sex"
            " FROM orders o JOIN patient p ON p.id = o.patient_id WHERE o.status = 'scheduled'"
        ).fetchall()
        folder.mkdir(parents=True, exist_ok=True)
        wanted = {f"{r['accession_number']}.wl": r for r in rows}
        for name, row in wanted.items():
            tmp = folder / (name + ".tmp")
            build(row).save_as(tmp, enforce_file_format=True)
            tmp.replace(folder / name)  # atomic: Orthanc never reads a half-written file
        for f in folder.glob("*.wl"):
            if f.name not in wanted:
                f.unlink(missing_ok=True)
