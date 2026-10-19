"""Downloads shared by every city: resumable files, ArcGIS feature services and Socrata open data portals.

API keys live in ~/.config/road-danger/keys.env, outside the repo. Their values are never printed or written anywhere."""
from __future__ import annotations

import csv
import io
import shutil
import subprocess
import time
from pathlib import Path

import requests

KEYS = Path.home() / ".config" / "road-danger" / "keys.env"
UA = {"User-Agent": "road-danger research pipeline (logan-daniels.com)"}


def keys() -> dict[str, str]:
    """Keys from keys.env, if it exists. Empty values are left out."""
    out = {}
    if KEYS.exists():
        for line in KEYS.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                if v.strip():
                    out[k.strip()] = v.strip().strip("\"'")
    return out


def fetch(url: str, dest: Path, mirror: Path | None = None) -> Path:
    """Download `url` to `dest` with curl (resumes if the connection drops), unless `dest` already exists.

    If `mirror` is a local copy of the same file (for example, in the London v1 repo), clone it instead:
    an APFS clone takes no extra disk space until one copy changes."""
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    if mirror is not None and mirror.exists():
        if subprocess.run(["cp", "-c", str(mirror), str(dest)]).returncode != 0:
            shutil.copy2(mirror, dest)
        print(f"  {dest.name}: copied from {mirror.parent}")
        return dest
    part = dest.with_name(dest.name + ".part")
    print(f"  downloading {dest.name}", flush=True)
    subprocess.run(["curl", "-fL", "--retry", "3", "-C", "-", "-sS", "-A", UA["User-Agent"], "-o", str(part), url], check=True)
    part.rename(dest)
    return dest


def get_json(url: str, params: dict | None = None, tries: int = 4, timeout: int = 180) -> dict:
    """GET JSON with retries and a polite back-off."""
    for i in range(tries):
        try:
            r = requests.get(url, params=params, headers=UA, timeout=timeout)
            r.raise_for_status()
            return r.json()
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(5 * (i + 1))
    raise RuntimeError("unreachable")


def arcgis(layer: str, where: str = "1=1", fields: str = "*", geometry: bool = False, page: int = 2000) -> list[dict]:
    """Every record of an ArcGIS feature service layer, page by page. Point geometry, if asked for, is
    returned as _lon and _lat (WGS84)."""
    rows, offset = [], 0
    while True:
        q = get_json(layer.rstrip("/") + "/query", {
            "where": where, "outFields": fields, "f": "json", "returnGeometry": str(geometry).lower(), "outSR": 4326,
            "resultOffset": offset, "resultRecordCount": page})
        if "error" in q:
            raise RuntimeError(f"{layer}: {q['error']}")
        feats = q.get("features", [])
        for f in feats:
            row = dict(f["attributes"])
            g = f.get("geometry") or {}
            if geometry and "x" in g:
                row["_lon"], row["_lat"] = g["x"], g["y"]
            rows.append(row)
        if not feats or (len(feats) < page and not q.get("exceededTransferLimit")):
            return rows
        offset += len(feats)


def socrata(domain: str, dataset: str, dest: Path, select: str | None = None, where: str | None = None,
            page: int = 50_000) -> Path:
    """Page through a Socrata dataset into a CSV file, using Logan's app token when keys.env has one."""
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    token = keys().get("SOCRATA_APP_TOKEN")
    headers = {**UA, **({"X-App-Token": token} if token else {})}
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    offset, header_written = 0, False
    with open(part, "w", newline="") as out:
        while True:
            params = {"$limit": page, "$offset": offset, "$order": ":id"}
            if select:
                params["$select"] = select
            if where:
                params["$where"] = where
            r = requests.get(f"https://{domain}/resource/{dataset}.csv", params=params, headers=headers, timeout=300)
            r.raise_for_status()
            rows = list(csv.reader(io.StringIO(r.text)))
            if not rows or len(rows) == 1:
                break
            w = csv.writer(out)
            w.writerows(rows if not header_written else rows[1:])
            header_written = True
            if len(rows) - 1 < page:
                break
            offset += page
    part.rename(dest)
    return dest
