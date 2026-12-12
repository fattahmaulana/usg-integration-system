# usg-integration-system

[Bahasa Indonesia](README.id.md)

Open source system that receives images from DICOM ultrasound devices, stores them, shows them in the browser,
links them to the right order and patient, and connects to any hospital information system (SIMRS) through adapters.

> **Version 0.1.0. Not for clinical use yet.** Only synthetic test images have been used.
> No real device has been tested yet ([tested devices](docs/devices.md)).

## Quick start

Requires Docker with Docker Compose v2.

```sh
sh scripts/init-env.sh <server-LAN-IP>   # creates .env with random passwords and prints the first login
docker compose up -d --build
```

Open `https://<server>/app` (staff page: orders and verification queue) or `https://<server>/` (viewer).
Full install, backup, restore, monitoring and upgrade guide: [docs/en/operations.md](docs/en/operations.md).
REST API reference: `https://<USG_HOSTNAME>/api/docs`.

The certificate comes from a private CA that Caddy creates on first start. To stop browser warnings, install its
root certificate on each client:

```sh
docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt usgis-root.crt
```

## Connect a device

1. On the device: destination AE title `USGIS`, server IP, port `USG_DICOM_PORT` (default 4242).
2. On the server: copy `devices/example.yaml.sample` to `devices/<name>.yaml`, fill in the device's AE title and IP,
   then `docker compose restart ingest`. Images or worklist queries from any other AE title or IP are rejected.

The IP check needs a Linux host: Docker Desktop (Windows/macOS) hides the device's real IP.

## How images are linked

Create orders on the staff page `/app` or through `POST /api/orders`; each scheduled order appears in the device's Modality Worklist.
When images arrive, the study is linked to its order by accession number, then by Study Instance UID, and only if
the patient ID matches. Anything else goes to the verification queue (`GET /api/studies?link_status=pending`),
where staff link it by hand on `/app` (or `POST /api/studies/{uid}/link`). Nothing is discarded. Every action is in the audit
log; `GET /api/audit/verify` checks its hash chain.

Roles: `admin` (everything), `operator` (orders, linking), `doctor` (read and view).

SIMRS connection (REST, FHIR, own adapter, link mode): [docs/adapters.md](docs/adapters.md).

## Send test images

```sh
pip install -r requirements-dev.txt
python tools/synth/generate.py build/synth/demo
cp tests/integration/devices/simulator.yaml devices/
docker compose --profile test up -d
docker compose exec simulator storescu +sd -aet USGSIM -aec USGIS orthanc 4242 /data/demo
```

## No Docker on your computer?

The integration tests run in GitHub Actions on every pull request. To try the system by hand without a local
Docker, open the repository in GitHub Codespaces (its default image includes Docker) and run the quick start there.

## Development

```sh
pip install -r requirements-dev.txt
pip install -r core/requirements.txt
ruff check . && ruff format --check . && mypy core/src core/tests tools tests && pytest
```

Integration tests need the running stack; CI runs them on every pull request (`.github/workflows/ci.yml`).
Architecture decisions are in `docs/adr/`.

## Contributing and security

[CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md), [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md),
[CHANGELOG.md](CHANGELOG.md).

## License

Apache-2.0. See [LICENSE](LICENSE).
