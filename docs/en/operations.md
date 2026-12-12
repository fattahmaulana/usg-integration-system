# Install and operate

[Bahasa Indonesia](../id/operations.md)

## 1. Server

- A Linux machine on the same network as the ultrasound devices (the device IP check does not work with Docker
  Desktop on Windows/macOS). Only x86_64 Ubuntu 24.04 has been tested (in CI); hardware needs have not been measured.
- A fixed LAN IP address, so devices can reach it.
- Disk space for images, plus a second disk or network share for backups.

Install Docker Engine with the Compose plugin: https://docs.docker.com/engine/install/

## 2. Install

```sh
git clone https://github.com/fattahmaulana/usg-integration-system.git
cd usg-integration-system
git checkout v0.1.0
sh scripts/init-env.sh 192.168.1.10      # your server's LAN IP or host name
docker compose up -d --build
```

`init-env.sh` writes `.env` with random passwords and prints the first admin login and the backup password.
**Write the backup password down somewhere off the server.** Without it, backups cannot be restored.

Open `https://<server>/app` and log in. Change the admin password at once:

```sh
curl -k -c c.txt -H 'Content-Type: application/json' -d '{"username":"admin","password":"<from init-env>"}' https://<server>/api/login
curl -k -b c.txt -H 'Content-Type: application/json' -d '{"current_password":"<old>","new_password":"<new, 12+ chars>"}' https://<server>/api/users/me/password
```

Create staff accounts (`admin`, `operator` or `doctor`) with `POST /api/users`; see `https://<server>/api/docs`.

To stop browser certificate warnings, install the private CA on each client:
`docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt usgis-root.crt`.

## 3. Devices

For each device: copy `devices/example.yaml.sample` to `devices/<name>.yaml`, set its AE title and IP, then
`docker compose restart ingest`. On the device set destination AE title `USGIS`, the server IP, port 4242.
Send a test image or run the device's "verify" (C-ECHO). See [devices.md](../devices.md) for what has been tested.

## 4. Daily use

- `https://<server>/app`: verification queue (studies that could not be linked automatically), new orders, order
  list. Indonesian and English.
- `https://<server>/`: image viewer (OHIF).
- SIMRS connection: [adapters.md](../adapters.md).

## 5. Monitoring

`GET https://<server>/api/status` returns 200 when healthy and 503 with a list of `problems` otherwise:
`orthanc_unreachable`, `ingest_behind`, `simrs_unreachable`, `disk_low` (below 10 % free). Point any uptime monitor
at it. The staff page shows the same status at the top.

Integrity checks:

```sh
docker compose exec ingest python -m usgis verify-files     # re-hash every image (SHA-256)
curl -k -b c.txt https://<server>/api/audit/verify           # audit log hash chain
```

## 6. Backup

Backups use restic (encrypted, deduplicated). In `.env`:

```sh
COMPOSE_PROFILES=backup
USG_BACKUP_DIR=/mnt/backup-disk/usgis      # a different disk from the images
RESTIC_REPOSITORY_2=                       # optional off-site copy, e.g. s3:..., sftp:..., or a second path
BACKUP_INTERVAL_HOURS=24
```

Then `docker compose up -d`. Each run dumps both databases, backs them up with all images, keeps 7 daily, 4 weekly
and 12 monthly snapshots, and checks the repository. Run one now: `docker compose run --rm backup backup.sh`.
List snapshots: `docker compose run --rm backup restic snapshots`.

Keep three copies on two kinds of media with one off site (3-2-1). **Test a restore on a spare machine regularly.**

## 7. Restore

This **replaces** all current data with the snapshot.

```sh
docker compose down
docker compose run --rm backup restore.sh latest      # or a snapshot ID
docker compose up -d
docker compose exec ingest python -m usgis verify-files
```

On a new server: install as in section 2, but copy the old `.env` instead of running `init-env.sh`, and make
`USG_BACKUP_DIR` point at the backup. If Caddy's data volume is new, clients must install the new root certificate.

This procedure is tested in CI (`test_backup_and_restore_round_trip`).

## 8. Upgrade

```sh
docker compose run --rm backup backup.sh      # back up first
git fetch --tags && git checkout v<new version>
docker compose up -d --build
```

Database migrations run automatically on start. Read [CHANGELOG.md](../../CHANGELOG.md) first.
