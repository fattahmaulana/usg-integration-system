# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions follow [Semantic Versioning](https://semver.org/).

## [0.1.0] - 2026-12-12

First public release. **Not for clinical use yet**: tested only with the DCMTK simulator and synthetic images
([docs/devices.md](docs/devices.md)).

### Added

- One-command stack (Docker Compose): Orthanc (DICOM C-STORE, Modality Worklist, DICOMweb), PostgreSQL, OHIF
  viewer, Caddy (HTTPS), and the core service.
- Device whitelist by AE title and IP, configured per device in `devices/*.yaml`.
- Automatic linking of studies to orders by accession number or Study Instance UID with a patient ID check;
  everything else goes to a verification queue for manual linking. Nothing is discarded.
- No duplicates on resend (SOP Instance UID is the key); SHA-256 of every file; `verify-files` command.
- Users with roles (admin, operator, doctor), sessions, login lockout, password change, account disable.
- Append-only audit log with a hash chain and a verify endpoint.
- SIMRS adapters: REST (four endpoints), HL7 FHIR R4 (ServiceRequest, Patient, ImagingStudy), custom Python
  adapters, link mode (exact-MRN viewer link); contract test command; notification outbox with retry.
- `/api/status` monitoring; restic backup service with retention, off-site copy and restore script.
- Bilingual (Indonesian/English) staff page `/app` and login page; bilingual README and install guide.
- `scripts/init-env.sh` to create `.env` with random secrets.
- CI: lint, types, unit and integration tests (including fault injection and backup/restore), pip-audit, Trivy,
  Dependabot.

### Known limitations

See [SECURITY.md](SECURITY.md): DICOM network traffic is not encrypted; the IP check needs a Linux host; no real
device tested; hardware requirements not measured.

[0.1.0]: https://github.com/fattahmaulana/usg-integration-system/releases/tag/v0.1.0
