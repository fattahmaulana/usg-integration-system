# ADR 0001: Core components and boundaries

- Status: accepted
- Date: 2026-12-12

## Context

Small Indonesian clinics must install the system in one day, on modest hardware, without a DICOM expert.
The core may use standards only (DICOM DIMSE, DICOMweb, HL7 FHIR R4).

## Decision

| Role | Choice | License | Why |
|---|---|---|---|
| DICOM server | Orthanc (`orthancteam/orthanc`) + DICOMweb, PostgreSQL plugins | GPLv3 core, AGPLv3 plugins | Light, REST API, C-STORE, MWL and DICOMweb built in. dcm4chee-arc-light needs WildFly, LDAP and Keycloak: too heavy for the target. |
| Viewer | OHIF v3 | MIT | Standard DICOMweb viewer. |
| Database | PostgreSQL | PostgreSQL | Orthanc index now, core data from Phase 2. |
| Proxy / TLS | Caddy | Apache-2.0 | `tls internal` issues LAN certificates with no extra scripts. |
| Core app (Phase 2) | Python 3.12, FastAPI | MIT | pydicom / pynetdicom / FHIR libraries. |
| Test device | DCMTK | BSD | `storescu`, `findscu`. |

Further decisions:

1. **Ingest by polling Orthanc `/changes`, not a webhook.** The core keeps the last sequence number, so nothing is lost while the core is down.
2. **Built-in login for v0.1, Keycloak later.** Keycloak adds a heavy Java service and concepts clinic admins do not need yet. OIDC stays possible.
3. **Gateway for non-DICOM devices is out of v0.1.**
4. **DIMSE is not encrypted.** Most ultrasound devices do not support DICOM TLS. The DICOM port is restricted to registered AE titles (and, from Phase 2, device IPs). All HTTP traffic uses TLS.
5. **Audit log is tamper-evident, not immutable**: append-only table plus SHA-256 hash chain. A database superuser can still alter rows; verification of the chain detects it.
6. **Manual linking changes only the database.** The original DICOM file is never rewritten.
7. **Project license: Apache-2.0.** Orthanc and its plugins run unmodified in their own container, so GPL/AGPL terms do not extend to this code.

## Consequences

- The viewer and DICOMweb sit behind Caddy `forward_auth` to the core's session check; only admins may write
  through DICOMweb (STOW-RS).
- The device whitelist (AE title + IP) is generated from `devices/*.yaml` and pushed to Orthanc's modality table.
  The IP check only works where Docker preserves the client IP (Linux hosts, not Docker Desktop).
- Orthanc's HTTP port is never published; only Caddy and the core reach it, with their own password.
- The core and the ingest worker both write the worklist folder, serialised by a PostgreSQL advisory lock.
- Orthanc forgets modalities registered over REST when it restarts, so the ingest worker pushes the device list
  again every 30 s (found by the Orthanc-restart fault test).
- The Orthanc image is rebuilt with current Ubuntu security updates (`deploy/orthanc/Dockerfile`), because the
  upstream image carried fixable CRITICAL packages.
- Backups use restic in a separate `backup` service (database dumps + DICOM files, encrypted, retention, optional
  second repository); restore is tested end to end in CI.
- The staff page `/app` is one static HTML file served by the core and uses only the public REST API, so it adds
  no build step or frontend dependency.
