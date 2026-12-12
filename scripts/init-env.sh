#!/bin/sh
# Create .env from .env.example with long random secrets. Never overwrites an existing .env.
# Usage: sh scripts/init-env.sh [hostname-or-LAN-IP]
set -eu
cd "$(dirname "$0")/.."
if [ -e .env ]; then
  echo ".env already exists; not overwriting it" >&2
  exit 1
fi
gen() { head -c 32 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 32; }
umask 077
sed -e "s/^USG_HOSTNAME=.*/USG_HOSTNAME=${1:-localhost}/" \
    -e "s/^USG_ADMIN_PASSWORD=$/USG_ADMIN_PASSWORD=$(gen)/" \
    -e "s/^POSTGRES_PASSWORD=$/POSTGRES_PASSWORD=$(gen)/" \
    -e "s/^ORTHANC_PASSWORD=$/ORTHANC_PASSWORD=$(gen)/" \
    -e "s/^USGIS_DB_PASSWORD=$/USGIS_DB_PASSWORD=$(gen)/" \
    -e "s/^RESTIC_PASSWORD=$/RESTIC_PASSWORD=$(gen)/" \
    .env.example > .env
echo "Created .env (readable only by you)."
echo "  First login:      $(grep '^USG_ADMIN_USER=' .env | cut -d= -f2) / $(grep '^USG_ADMIN_PASSWORD=' .env | cut -d= -f2)"
echo "  Backup password:  $(grep '^RESTIC_PASSWORD=' .env | cut -d= -f2)"
echo "Store the backup password somewhere safe OFF this server: without it backups cannot be restored."
