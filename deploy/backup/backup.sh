#!/bin/sh
# Back up both databases and every DICOM file (3-2-1: live data + RESTIC_REPOSITORY on a second disk
# + RESTIC_REPOSITORY_2 offsite). Usage: backup.sh [loop]   (loop = every BACKUP_INTERVAL_HOURS)
set -eu
: "${RESTIC_PASSWORD:?set RESTIC_PASSWORD in .env}"
: "${RESTIC_REPOSITORY:?set RESTIC_REPOSITORY}"

once() {
  dump=/tmp/usgis-dump
  rm -rf "$dump" && mkdir -p "$dump"
  # Databases first, then files: every file the dumped index points to is then in the snapshot.
  pg_dump -h postgres -U orthanc -Fc orthanc > "$dump/orthanc.pgdump"
  pg_dump -h postgres -U orthanc -Fc usgis > "$dump/usgis.pgdump"
  restic cat config > /dev/null 2>&1 || restic init
  restic backup --host usgis --tag usgis "$dump" /dicom
  restic forget --host usgis --tag usgis --keep-daily 7 --keep-weekly 4 --keep-monthly 12 --prune
  restic check
  if [ -n "${RESTIC_REPOSITORY_2:-}" ]; then
    export RESTIC_FROM_REPOSITORY="$RESTIC_REPOSITORY" RESTIC_FROM_PASSWORD="$RESTIC_PASSWORD"
    restic -r "$RESTIC_REPOSITORY_2" cat config > /dev/null 2>&1 \
      || restic -r "$RESTIC_REPOSITORY_2" init --copy-chunker-params
    restic -r "$RESTIC_REPOSITORY_2" copy --host usgis --tag usgis
    restic -r "$RESTIC_REPOSITORY_2" forget --host usgis --tag usgis --keep-daily 7 --keep-weekly 4 --keep-monthly 12 --prune
  fi
  rm -rf "$dump"
  echo "backup finished $(date -u +%FT%TZ)"
}

if [ "${1:-}" = loop ]; then
  while true; do
    once || echo "BACKUP FAILED $(date -u +%FT%TZ)" >&2
    sleep "$(( ${BACKUP_INTERVAL_HOURS:-24} * 3600 ))"
  done
else
  once
fi
