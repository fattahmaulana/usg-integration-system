# Security policy

## Reporting a vulnerability

Please **do not** open a public issue. Use GitHub's private reporting: repository **Security** tab →
**Report a vulnerability**. Include the version or commit, what an attacker can do, and steps to reproduce.
Never attach real patient data; synthetic DICOM files can be made with `tools/synth/generate.py`.

We will acknowledge the report, keep you informed, and credit you in the release notes unless you prefer otherwise.

Laporkan celah keamanan secara privat lewat tab **Security** → **Report a vulnerability** di GitHub, bukan lewat
issue publik. Jangan lampirkan data pasien nyata.

## Supported versions

| Version | Security fixes |
|---|---|
| 0.1.x | yes |

## Security design and known limits

What the system does:

- No default passwords: every secret comes from `.env`; `scripts/init-env.sh` generates them.
- HTTPS for all web traffic (Caddy, private CA); per-user accounts with roles (admin, operator, doctor);
  sessions in HttpOnly, Secure, SameSite=Strict cookies; lockout after 10 failed logins.
- Devices are whitelisted by AE title and IP address (`devices/*.yaml`).
- Append-only audit log with a SHA-256 hash chain (`GET /api/audit/verify`); SHA-256 of every received file
  (`python -m usgis verify-files`).
- CI scans Python dependencies (pip-audit) and container images (Trivy) on every pull request; Dependabot weekly.

Known limits (read before deploying):

- **DICOM network traffic (DIMSE, port 4242) is not encrypted**: most ultrasound devices do not support DICOM TLS.
  Keep the devices and the server on a trusted, separate network segment.
- **The device IP check needs a Linux host.** Docker Desktop (Windows/macOS) hides the device's real IP.
- **The audit log is tamper-evident, not tamper-proof**: a PostgreSQL superuser can alter it; verification then fails.
- The first admin password is stored in `.env` on the server. Change it after the first login
  (`POST /api/users/me/password`) and protect the server's file system.
- Third-party images (OHIF, Caddy, PostgreSQL) may contain known vulnerabilities that are fixed upstream only;
  the CI security job reports them. The Orthanc image is rebuilt with current Ubuntu updates.
- The viewer's own patient search (`/?mrn=`) matches substrings; link to `/api/patients/<MRN>/viewer` instead.
