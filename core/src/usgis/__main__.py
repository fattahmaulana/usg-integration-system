"""Entry points: serve (API), ingest (Orthanc follower), sync (SIMRS adapter), contract-test (check an adapter),
verify-files (re-hash every stored file)."""

import logging
import os
import sys
import time

import httpx
import uvicorn
from argon2 import PasswordHasher

from . import adapters, config, db, devices, ingest, sync, worklist
from .adapters import contract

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
        ingest.loop(conn, orthanc, s.worklist_dir, device_list)
    elif command == "sync":
        adapter = adapters.load(os.environ)
        log.info("SIMRS adapter: %s", type(adapter).__name__)
        sync.loop(conn, adapter, s.worklist_dir, s.public_url, s.sync_interval)
    elif command == "contract-test":
        failures = contract.run(adapters.load(os.environ))
        for f in failures:
            print("FAIL", f)
        print("adapter conforms" if not failures else f"{len(failures)} contract failure(s)")
        sys.exit(1 if failures else 0)
    elif command == "verify-files":
        # Recompute SHA-256 of every stored file through Orthanc and compare with the hash taken at reception.
        orthanc = httpx.Client(base_url=s.orthanc_url, auth=("orthanc", s.orthanc_password), timeout=60)
        rows = conn.execute("SELECT sop_instance_uid, orthanc_id, sha256 FROM instance ORDER BY received_at").fetchall()
        bad = [r["sop_instance_uid"] for r in rows if ingest.sha256_of(orthanc, r["orthanc_id"])[0] != r["sha256"]]
        for uid in bad:
            print("MISMATCH", uid)
        print(f"checked {len(rows)} files, {len(bad)} mismatches")
        sys.exit(1 if bad else 0)
    else:
        sys.exit("usage: python -m usgis serve|ingest|sync|contract-test|verify-files")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
