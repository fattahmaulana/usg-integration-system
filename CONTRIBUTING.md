# Contributing

Thank you for helping. Kontribusi dalam Bahasa Indonesia maupun Inggris diterima; kode, komentar, dan dokumentasi
teknis ditulis dalam bahasa Inggris.

## Ground rules

- **Never commit, log or attach real patient data.** Use `tools/synth/generate.py` for test images.
- Core code uses standards only (DICOM, DICOMweb, HL7 FHIR R4). No device-brand-specific code in the core:
  device differences belong in `devices/*.yaml`, SIMRS differences in an adapter.
- Do not claim device compatibility you have not tested. Add tested devices to `docs/devices.md` with evidence.
- Follow the [Code of Conduct](CODE_OF_CONDUCT.md). Report security issues privately ([SECURITY.md](SECURITY.md)).

## Development setup (no Docker needed for unit tests)

```sh
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt -r core/requirements.txt types-PyYAML
ruff check . && ruff format --check . && mypy core/src core/tests tools tests
pytest                                             # core unit tests
```

The integration tests (`tests/integration/`) need the whole stack in Docker; CI runs them on every pull request.
With Docker available locally:

```sh
sh scripts/init-env.sh && cp tests/integration/devices/simulator.yaml devices/
docker compose --profile test up -d --build
docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt build/root.crt
set -a; . ./.env; set +a
USG_CA_CERT=build/root.crt pytest tests/integration/test_phase1.py tests/integration/test_phase2.py
```

(`test_phase3.py` needs `USGIS_ADAPTER=fhir`; `test_phase4.py` is destructive and needs the CI disk fixture, see
`.github/workflows/ci.yml`.)

## Pull requests

1. Branch from `main`; keep each PR to one topic and each commit small with a clear message.
2. Add or update tests: unit tests for logic, integration tests for anything that crosses services.
3. Record significant decisions as a short ADR in `docs/adr/`.
4. Update `CHANGELOG.md` under "Unreleased", and both language versions of any user guide you change.
5. CI (lint, types, unit, integration, security) must pass.

## Writing a SIMRS adapter

See [docs/adapters.md](docs/adapters.md). Most SIMRS need no Python: implement the four REST endpoints.
