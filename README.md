# usg-integration-system

[Bahasa Indonesia](README.id.md)

Open source system that receives images from DICOM ultrasound devices, stores them, shows them in the browser,
and (from Phase 2/3) links them to the right patient and to any hospital information system (SIMRS) through adapters.

> **Status: Phase 1 (foundation). Not for clinical use.** Only synthetic test images have been used.
> No real device has been tested yet.

## Quick start

Requires Docker with Docker Compose v2.

```sh
cp .env.example .env      # then fill every empty value with a long random string
docker compose up -d
```

Open `https://<USG_HOSTNAME>` and log in with `USG_ADMIN_USER` / `USG_ADMIN_PASSWORD`.

The certificate comes from a private CA that Caddy creates on first start. To stop browser warnings, install its
root certificate on each client:

```sh
docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt usgis-root.crt
```

## Send test images

```sh
pip install -r requirements-dev.txt
python tools/synth/generate.py build/synth
docker compose --profile test run --rm simulator storescu +sd -aet USGSIM -aec USGIS orthanc 4242 /data
```

## Connect a device

Device side: destination AE title `USGIS`, server IP, port `USG_DICOM_PORT` (default 4242).
Server side (Phase 1): add the device's AE title to `DicomModalities` in `deploy/orthanc/orthanc.json`
and run `docker compose restart orthanc`. Unknown AE titles are rejected.

## Development

```sh
pip install -r requirements-dev.txt
ruff check . && ruff format --check . && mypy tools tests
```

Integration tests need the running stack; CI runs them on every pull request (`.github/workflows/ci.yml`).
Architecture decisions are in `docs/adr/`.

## License

Apache-2.0. See [LICENSE](LICENSE).
