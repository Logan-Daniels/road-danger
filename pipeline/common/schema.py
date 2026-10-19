"""The common output schema (version 1). SCHEMA.md describes every file; this module holds the shared constants."""
from __future__ import annotations

from pathlib import Path

SCHEMA_VERSION = 1

# Road-user groups, in display order. A city lists only the groups its source separates; anyone else goes into Other.
USERS = ["Pedestrian", "Cyclist", "Motorcyclist", "Car occupant", "Bus passenger", "Other"]
# Severities, in display order. A source that only separates killed from injured exports "fatal" only.
SEVERITIES = ["fatal", "serious", "slight"]

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
RAW, INTERIM, WEB = DATA / "raw", DATA / "interim", DATA / "web"

# Limits from HANDOVER.md, section 0
MAX_WEB_FILE = 25 * 1024 * 1024   # Cloudflare's per-file limit
WARN_CITY_WEB = 8 * 1024 * 1024    # aim for a few MB of web data per city
MAX_REPO_FILE = 50 * 1024 * 1024   # GitHub's hard per-file warning


def dirs(slug: str, web: bool = True) -> tuple[Path, Path, Path]:
    """Raw, interim and web folders for one city, created if missing. Shared sources (such as "gb") pass web=False."""
    out = (RAW / slug, INTERIM / slug, WEB / slug)
    for d in out[:3 if web else 2]:
        d.mkdir(parents=True, exist_ok=True)
    return out


def flat_index(year: int, user: int, severity: int, n_users: int, n_severities: int) -> int:
    """Position in a flat count array laid out as year x road user x severity."""
    return (year * n_users + user) * n_severities + severity
