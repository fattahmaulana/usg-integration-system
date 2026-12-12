#!/bin/sh
# Runs once, on an empty data volume: a separate, non-superuser role and database for the core app.
set -eu
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" -v pw="$USGIS_DB_PASSWORD" <<'EOSQL'
CREATE ROLE usgis LOGIN PASSWORD :'pw';
CREATE DATABASE usgis OWNER usgis;
EOSQL
