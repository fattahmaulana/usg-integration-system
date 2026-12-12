# Tested devices and systems / Alat dan sistem yang sudah diuji

Only what is listed here has been tested. Anything else is untested, even if it follows the DICOM standard.
Hanya yang tercantum di sini yang sudah diuji. Selain itu belum diuji, walaupun mengikuti standar DICOM.

## Ultrasound devices / Alat USG

| Device | DICOM functions | Images | Result | Evidence |
|---|---|---|---|---|
| DCMTK 3.6.9 `storescu` / `findscu` (Debian 13 package), simulating a device | C-STORE, Modality Worklist C-FIND, C-ECHO | US Image Storage, 8-bit MONOCHROME2, single frame, Explicit VR Little Endian, synthetic | pass | CI integration tests (`tests/integration/`) |

**No physical ultrasound device has been tested yet.** Not yet tested: JPEG or other compressed transfer syntaxes,
multi-frame (cine) US, RGB / YBR colour images, Structured Reports, MPPS, Storage Commitment.

**Belum ada alat USG fisik yang diuji.** Belum diuji: kompresi JPEG dan lainnya, cine multi-frame, gambar berwarna,
Structured Report, MPPS, Storage Commitment.

## SIMRS / information systems

| System | Adapter | Result | Evidence |
|---|---|---|---|
| HAPI FHIR JPA server v9.0.0 (`hapiproject/hapi:v9.0.0-1`) | `fhir` | pass (pull orders, ImagingStudy, ServiceRequest status, contract test, network outage) | `tests/integration/test_phase3.py`, `test_phase4.py` |
| Reference REST SIMRS (`tools/mock_simrs/app.py`) | `rest` | pass (contract test) | `core/tests/test_adapters.py` |

Not tested: SATUSEHAT, any production SIMRS.

## Browsers / Peramban

Chromium (Playwright 1.66) only. Other browsers are untested.

## Server

GitHub Actions `ubuntu-24.04` runners (x86_64), Docker Engine with Compose v2. Hardware requirements have not been
measured; smaller machines and ARM are untested.

## Reporting a test / Melaporkan hasil uji

Open an issue with: device make, model and software version; its DICOM Conformance Statement if available; what
you did; the result; logs **without patient data**.
