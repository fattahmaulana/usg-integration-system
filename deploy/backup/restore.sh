#!/bin/sh
# Restore a snapshot over the current data. Stop the application first (docs: backup and restore):
#   docker compose stop orthanc core ingest sync caddy
#   docker compose run --rm backup restore.sh [snapshot-id|latest]
#   docker compose up -d
set -eu
: "${RESTIC_PASSWORD:?set RESTIC_PASSWORD in .env}"
snapshot="${1:-latest}"
target=/tmp/usgis-restore
rm -rf "$target"
restic restore "$snapshot" --host usgis --tag usgis --target "$target"

for db in orthanc usgis; do
  owner=$db
  dropdb -h postgres -U orthanc --if-exists --force "$db"
  createdb -h postgres -U orthanc -O "$owner" "$db"
  pg_restore -h postgres -U orthanc --no-owner --role="$owner" -d "$db" "$target/tmp/usgis-dump/$db.pgdump"
done

find /dicom -mindepth 1 -delete
cp -a "$target/dicom/." /dicom/
rm -rf "$target"
echo "restore of $snapshot finished; now run: docker compose up -d"
