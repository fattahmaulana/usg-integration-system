"""Unit tests for the pure parts of the core. No database or Orthanc needed."""

import contextlib
import hashlib
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest
from usgis import audit, devices, ingest, linking, worklist

C = linking.Candidate


class TestLinking:
    def test_accession_match_links(self) -> None:
        assert linking.decide("P1", C(7, "scheduled", "P1"), None) == linking.Decision(7, None)

    def test_study_uid_match_links_when_accession_missing(self) -> None:
        assert linking.decide("P1", None, C(7, "scheduled", "P1")).order_id == 7

    def test_no_match_queues(self) -> None:
        assert linking.decide("P1", None, None).reason == "no_matching_order"

    def test_wrong_patient_queues(self) -> None:
        assert linking.decide("P2", C(7, "scheduled", "P1"), None).reason == "patient_id_mismatch"

    def test_empty_patient_id_still_links_by_accession(self) -> None:
        assert linking.decide("", C(7, "scheduled", "P1"), None).order_id == 7

    def test_cancelled_order_queues(self) -> None:
        assert linking.decide("P1", C(7, "cancelled", "P1"), None).reason == "order_cancelled"

    def test_conflicting_keys_queue(self) -> None:
        d = linking.decide("P1", C(7, "scheduled", "P1"), C(8, "scheduled", "P1"))
        assert d.reason == "accession_and_study_uid_disagree"

    def test_second_study_for_received_order_still_links(self) -> None:
        assert linking.decide("P1", C(7, "images_received", "P1"), None).order_id == 7


class TestAuditChain:
    @staticmethod
    def chain(records: list[str]) -> list[dict[str, object]]:
        rows, prev = [], audit.GENESIS
        for i, rec in enumerate(records, 1):
            h = audit.chain_hash(prev, rec)
            rows.append({"seq": i, "record": rec, "prev_hash": prev, "hash": h})
            prev = h
        return rows

    def test_intact_chain_verifies(self) -> None:
        assert audit.first_break(self.chain(["a", "b", "c"])) is None

    def test_edited_record_is_detected(self) -> None:
        rows = self.chain(["a", "b", "c"])
        rows[1]["record"] = "B"
        assert audit.first_break(rows) == 2

    def test_deleted_row_is_detected(self) -> None:
        rows = self.chain(["a", "b", "c"])
        del rows[1]
        assert audit.first_break(rows) == 3


def test_worklist_dataset_and_sync(tmp_path: Path) -> None:
    order = {
        "accession_number": "ACC1",
        "study_instance_uid": "1.2.3",
        "procedure_description": "US ABDOMEN",
        "station_aet": "USG1",
        "scheduled_at": datetime(2026, 1, 2, 8, 30, tzinfo=ZoneInfo("Asia/Jakarta")),
        "mrn": "SYN1",
        "name": "Synthetic^Name",
        "birth_date": date(1990, 1, 1),
        "sex": "O",
    }
    ds = worklist.build(order)
    assert ds.AccessionNumber == "ACC1" and ds.PatientID == "SYN1" and ds.StudyInstanceUID == "1.2.3"
    assert str(ds.PatientName) == "Synthetic Name"
    step = ds.ScheduledProcedureStepSequence[0]
    assert (step.Modality, step.ScheduledProcedureStepStartDate, step.ScheduledProcedureStepStartTime) == (
        "US",
        "20260102",
        "083000",
    )

    class FakeConn:
        def __init__(self, rows: list[dict[str, object]]) -> None:
            self.rows = rows

        def execute(self, _q: str) -> "FakeConn":
            return self

        def transaction(self) -> contextlib.nullcontext[None]:
            return contextlib.nullcontext()

        def fetchall(self) -> list[dict[str, object]]:
            return self.rows

    (tmp_path / "OLD.wl").write_bytes(b"stale")
    worklist.sync(FakeConn([order]), tmp_path)  # type: ignore[arg-type]
    assert sorted(f.name for f in tmp_path.iterdir()) == ["ACC1.wl"]
    worklist.sync(FakeConn([]), tmp_path)  # type: ignore[arg-type]
    assert list(tmp_path.iterdir()) == []


class TestDevices:
    def test_loads_valid_file(self, tmp_path: Path) -> None:
        (tmp_path / "room1.yaml").write_text("ae_title: USG1\nhost: 192.168.1.50\nport: 104\n")
        assert devices.load(tmp_path) == [devices.Device("room1", "USG1", "192.168.1.50", 104)]

    @pytest.mark.parametrize(
        "body",
        [
            "ae_title: USG1\nhost: usg.local\nport: 104\n",  # hostname, not IP
            "ae_title: WAY_TOO_LONG_AE_TITLE\nhost: 10.0.0.1\nport: 104\n",
            "host: 10.0.0.1\nport: 104\n",
        ],
    )
    def test_rejects_invalid_file(self, tmp_path: Path, body: str) -> None:
        (tmp_path / "bad.yaml").write_text(body)
        with pytest.raises(ValueError):
            devices.load(tmp_path)

    def test_rejects_duplicate_ae_titles(self, tmp_path: Path) -> None:
        for n in ("a", "b"):
            (tmp_path / f"{n}.yaml").write_text("ae_title: SAME\nhost: 10.0.0.1\nport: 104\n")
        with pytest.raises(ValueError, match="same ae_title"):
            devices.load(tmp_path)


def test_sha256_streams_the_stored_file() -> None:
    body = b"DICM" * 100_000
    transport = httpx.MockTransport(lambda req: httpx.Response(200, content=body))
    with httpx.Client(transport=transport, base_url="http://orthanc") as client:
        assert ingest.sha256_of(client, "x") == (hashlib.sha256(body).hexdigest(), len(body))
