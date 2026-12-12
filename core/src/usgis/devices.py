"""Devices live in devices/*.yaml; Orthanc's modality list is kept equal to them (AE title + IP whitelist)."""

import ipaddress
import re
from dataclasses import dataclass
from pathlib import Path

import httpx
import yaml

AET = re.compile(r"^[A-Za-z0-9_\-. ]{1,16}$")


@dataclass(frozen=True)
class Device:
    name: str
    ae_title: str
    host: str
    port: int


def load(folder: Path) -> list[Device]:
    devices = []
    for f in sorted(folder.glob("*.yaml")):
        raw = yaml.safe_load(f.read_text(encoding="utf-8"))
        try:
            d = Device(name=f.stem, ae_title=str(raw["ae_title"]), host=str(raw["host"]), port=int(raw["port"]))
            # An IP, not a hostname: Orthanc compares it with the caller's address.
            ipaddress.ip_address(d.host)
        except (KeyError, TypeError, ValueError) as e:
            raise ValueError(f"{f.name}: needs ae_title, host (IP address) and port: {e}") from e
        if not AET.match(d.ae_title):
            raise ValueError(f"{f.name}: ae_title must be 1-16 characters of A-Z 0-9 _ - . space")
        devices.append(d)
    if len({d.ae_title for d in devices}) != len(devices):
        raise ValueError("two device files use the same ae_title")
    return devices


def sync(orthanc: httpx.Client, devices: list[Device]) -> None:
    for d in devices:
        orthanc.put(
            f"/modalities/{d.name}",
            json={
                "AET": d.ae_title,
                "Host": d.host,
                "Port": d.port,
                "AllowEcho": True,
                "AllowStore": True,
                "AllowFindWorklist": True,
                "AllowFind": False,
                "AllowGet": False,
                "AllowMove": False,
            },
        ).raise_for_status()
    for name in set(orthanc.get("/modalities").raise_for_status().json()) - {d.name for d in devices}:
        orthanc.delete(f"/modalities/{name}").raise_for_status()
