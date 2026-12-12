import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    database_url: str
    orthanc_url: str
    orthanc_password: str
    worklist_dir: Path
    devices_dir: Path
    admin_user: str
    admin_password: str
    timezone: str
    public_url: str
    sync_interval: int
    dicom_dir: Path
    min_free_disk_pct: float
    session_hours: int = 12


def load() -> Settings:
    env = os.environ
    return Settings(
        database_url=env["USGIS_DATABASE_URL"],
        orthanc_url=env.get("ORTHANC_URL", "http://orthanc:8042"),
        orthanc_password=env["ORTHANC_PASSWORD"],
        worklist_dir=Path(env.get("USGIS_WORKLIST_DIR", "/worklists")),
        devices_dir=Path(env.get("USGIS_DEVICES_DIR", "/devices")),
        admin_user=env["USG_ADMIN_USER"],
        admin_password=env["USG_ADMIN_PASSWORD"],
        timezone=env.get("USG_TIMEZONE", "Asia/Jakarta"),
        public_url=env.get("USG_PUBLIC_URL") or f"https://{env.get('USG_HOSTNAME', 'localhost')}",
        sync_interval=int(env.get("USGIS_SYNC_INTERVAL", "30")),
        dicom_dir=Path(env.get("USGIS_DICOM_DIR", "/dicom")),
        min_free_disk_pct=float(env.get("USGIS_MIN_FREE_DISK_PCT", "10")),
    )
