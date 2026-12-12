"""Generate synthetic ultrasound DICOM files. No real patient data: every value is invented.

Usage: python tools/synth/generate.py OUT_DIR
"""

import math
import sys
from pathlib import Path

from pydicom.dataset import Dataset, FileMetaDataset
from pydicom.uid import UID, ExplicitVRLittleEndian, UltrasoundImageStorage, generate_uid

SIZE = 256


def uid(*parts: str) -> UID:
    # Deterministic UIDs so re-running the generator reproduces identical files (needed for resend tests).
    return generate_uid(entropy_srcs=["usgis-synth", *parts])


def pixels(seed: int) -> bytes:
    """A fan-shaped speckle-free test pattern, enough to see that rendering works."""
    out = bytearray(SIZE * SIZE)
    for y in range(SIZE):
        for x in range(SIZE):
            r = math.hypot(x - SIZE / 2, y)
            angle = math.atan2(x - SIZE / 2, y)
            inside = r < SIZE * 0.95 and abs(angle) < 0.7
            out[y * SIZE + x] = (int(r * 4 + seed * 40) % 200 + 40) if inside else 0
    return bytes(out)


def instance(study: int, number: int, accession: bool = True) -> Dataset:
    ds = Dataset()
    ds.file_meta = FileMetaDataset()
    ds.file_meta.MediaStorageSOPClassUID = UltrasoundImageStorage
    ds.file_meta.MediaStorageSOPInstanceUID = uid("sop", str(study), str(number))
    ds.file_meta.TransferSyntaxUID = ExplicitVRLittleEndian

    ds.SOPClassUID = UltrasoundImageStorage
    ds.SOPInstanceUID = ds.file_meta.MediaStorageSOPInstanceUID
    ds.StudyInstanceUID = uid("study", str(study))
    ds.SeriesInstanceUID = uid("series", str(study))
    ds.Modality = "US"
    ds.PatientName = f"SYNTHETIC^PATIENT{study:03d}"
    ds.PatientID = f"SYN{study:05d}"
    ds.PatientBirthDate = "19900101"
    ds.PatientSex = "O"
    # No accession = the operator typed the patient in by hand instead of picking from the worklist.
    ds.AccessionNumber = f"ACC{study:06d}" if accession else ""
    ds.StudyDate = "20260101"
    ds.StudyTime = "080000"
    ds.StudyID = str(study)
    ds.SeriesNumber = 1
    ds.InstanceNumber = number
    ds.StudyDescription = "SYNTHETIC ABDOMEN US"

    ds.SamplesPerPixel = 1
    ds.PhotometricInterpretation = "MONOCHROME2"
    ds.Rows = SIZE
    ds.Columns = SIZE
    ds.BitsAllocated = 8
    ds.BitsStored = 8
    ds.HighBit = 7
    ds.PixelRepresentation = 0
    ds.PixelData = pixels(number)
    return ds


def main(
    out_dir: Path,
    studies: int = 1,
    per_study: int = 3,
    start: int = 1,
    no_accession: frozenset[int] = frozenset(),
) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for s in range(start, start + studies):
        for n in range(1, per_study + 1):
            path = out_dir / f"study{s:03d}_{n:02d}.dcm"
            instance(s, n, accession=s not in no_accession).save_as(path, enforce_file_format=True)
            written.append(path)
    return written


if __name__ == "__main__":
    for p in main(Path(sys.argv[1])):
        print(p)
