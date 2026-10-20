"""Check cities' web files against the schema (SCHEMA.md).

    .venv/bin/python -m pipeline.common.validate            # every city in data/web/
    .venv/bin/python -m pipeline.common.validate london     # one city
"""
from __future__ import annotations

import json
import sys

from .schema import MAX_WEB_FILE, SCHEMA_VERSION, SEVERITIES, USERS, WARN_CITY_WEB, WEB

META = ["schema", "slug", "name", "country", "country_code", "centre", "boundary", "population", "years",
        "definitions", "severity_map", "user_map", "sources", "attribution", "caveats"]


def ordered_subset(items, allowed) -> bool:
    pos = [allowed.index(x) for x in items if x in allowed]
    return len(pos) == len(items) and pos == sorted(pos)


def check(slug: str) -> tuple[list[str], list[str]]:
    d, errors, warnings = WEB / slug, [], []
    load = lambda name: json.loads((d / name).read_text(encoding="utf-8"))
    meta = load("meta.json")
    errors += [f"meta.json: no {k}" for k in META if k not in meta]
    if meta.get("schema") != SCHEMA_VERSION:
        errors.append(f"meta.json: schema {meta.get('schema')}, expected {SCHEMA_VERSION}")
    errors += [f"meta.json: boundary has no {k}" for k in ("description", "source") if k not in meta.get("boundary", {})]
    errors += [f"meta.json: population has no {k}" for k in ("value", "year", "source") if k not in meta.get("population", {})]

    s = load("summary.json")
    n = len(s["years"])
    for k in ("deaths", "deaths_per_100k", "ksi", "ksi_per_100k"):
        if k in s and len(s[k]) != n:
            errors.append(f"summary.json: {k} has {len(s[k])} values for {n} years")

    if (d / "map.json").exists():
        m = load("map.json")
        Y, U, S = len(m["years"]), len(m["users"]), len(m["severities"])
        if not ordered_subset(m["users"], USERS):
            errors.append(f"map.json: users {m['users']} aren't the standard groups in order")
        if not ordered_subset(m["severities"], SEVERITIES):
            errors.append(f"map.json: severities {m['severities']} aren't standard")
        traffic = [t["key"] for t in m.get("traffic", [])]
        for level in m["levels"]:
            geo = load(level["file"])
            ids = {str(f["properties"]["id"]) for f in geo["features"]}
            missing = set(level["areas"]) - ids
            if missing:
                errors.append(f"{level['file']}: no shape for {len(missing)} areas, e.g. {sorted(missing)[:3]}")
            if ids - set(level["areas"]):
                warnings.append(f"{level['key']}: {len(ids - set(level['areas']))} shapes have no data")
            keys = [p["key"] for p in m.get("population", [])]
            headline = meta.get("population", {}).get("value") or 0
            if "r" in keys and headline:  # area residents should add up to roughly the city's published population
                total = sum((a.get("pop") or [0] * len(keys))[keys.index("r")] for a in level["areas"].values())
                if not 0.5 <= total / headline <= 2:
                    errors.append(f"{level['key']}: residents add up to {total:,}, against a headline population of {headline:,}")
            for k, r in level.get("roads", {}).items():
                if k not in traffic or r not in ("counted", "all"):
                    errors.append(f"{level['key']}: bad roads entry {k}: {r}")
            for code, a in level["areas"].items():
                bad = [k for k in ("c", "m") if k in a and len(a[k]) != Y * U * S]
                bad += [k for k in traffic if k in a and len(a[k]) != Y]
                if len(a.get("pop", [])) != len(m.get("population", [])):
                    bad.append("pop")
                if bad:
                    errors.append(f"{level['key']} {code}: wrong length for {bad}")
                    break

    total = 0
    for f in d.iterdir():
        size = f.stat().st_size
        total += size
        if size > MAX_WEB_FILE:
            errors.append(f"{f.name}: {size / 1e6:.1f} MB is over Cloudflare's 25 MiB limit")
    if total > WARN_CITY_WEB:
        warnings.append(f"web data is {total / 1e6:.1f} MB; aim for a few MB a city")
    return errors, warnings


def main(slugs: list[str]) -> int:
    slugs = slugs or sorted(p.name for p in WEB.iterdir() if (p / "meta.json").exists())
    failed = 0
    for slug in slugs:
        errors, warnings = check(slug)
        print(f"{slug}: {'OK' if not errors else 'FAILED'}")
        for e in errors:
            print(f"  error: {e}")
        for w in warnings:
            print(f"  warning: {w}")
        failed += bool(errors)
    return failed


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
