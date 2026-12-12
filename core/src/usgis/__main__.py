"""Entry points: `python -m usgis serve` (API) and `python -m usgis ingest` (Orthanc follower)."""

import logging
import sys
import time

import httpx
import uvicorn
from argon2 import PasswordHasher

from . import config, db, devices, ingest, worklist

log = logging.getLogger("usgis")


def bootstrap_admin(conn: db.Conn, s: config.Settings) -> None:
    """First start only: create the admin from .env. There is no built-in default password."""
    with conn.transaction():
        if conn.execute("SELECT 1 FROM users LIMIT 1").fetchone() is None:
            conn.execute(
                "INSERT INTO users (username, password_hash, role) VALUES (%s, %s, 'admin')",
                (s.admin_user, PasswordHasher().hash(s.admin_password)),
            )
            log.info("created initial admin user %s", s.admin_user)


def main(command: str) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    s = config.load()
    conn = db.connect(s.database_url, s.timezone)
    for name in db.migrate(conn):
        log.info("applied migration %s", name)

    if command == "serve":
        bootstrap_admin(conn, s)
        conn.close()
        uvicorn.run("usgis.api:app", host="0.0.0.0", port=8000, proxy_headers=True)  # noqa: S104
    elif command == "ingest":
        orthanc = httpx.Client(base_url=s.orthanc_url, auth=("orthanc", s.orthanc_password), timeout=60)
        device_list = devices.load(s.devices_dir)
        while True:
            try:
                devices.sync(orthanc, device_list)
                break
            except httpx.HTTPError as e:
                log.warning("waiting for Orthanc: %s", e)
                time.sleep(3)
        log.info("registered %d device(s) in Orthanc", len(device_list))
        worklist.sync(conn, s.worklist_dir)
        ingest.loop(conn, orthanc, s.worklist_dir)
    else:
        sys.exit("usage: python -m usgis serve|ingest")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
