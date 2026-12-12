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

- Phase 1 uses one shared admin login (Caddy `basic_auth`). Phase 2 replaces it with per-user roles.
- Phase 1 checks only the calling AE title, not the device IP (`DicomCheckModalityHost: false`); Phase 2 generates the modality list from `devices/*.yaml` with IPs.
- Orthanc's HTTP port is never published; only Caddy reaches it, with its own password.
