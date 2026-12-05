"""Drop road-user groups that a city's map lists but its source doesn't separate, so the page never offers an empty
choice. A group goes when it has no casualties in any area, year or severity on the map (counts on all roads and on
counted roads); the same group goes from summary.json's deaths by road user when its deaths there are all zero too.
pipeline.index runs this for every city before writing cities.json, so a rebuilt city is tidied on the next index run.

    .venv/bin/python -m pipeline.tidy            # every city in data/web/
"""
from __future__ import annotations

import json

from .common.export import write_json
from .common.schema import WEB


def tidy(slug: str) -> list[str]:
    """Remove empty road-user groups from one city's map.json and summary.json; return the groups removed."""
    d = WEB / slug
    if not (d / "map.json").exists():
        return []
    m = json.loads((d / "map.json").read_text(encoding="utf-8"))
    users, NY, NS = m["users"], len(m["years"]), len(m["severities"])
    NU = len(users)
    if NU < 2:
        return []
    seen = [False] * NU
    for lv in m["levels"]:
        for a in lv["areas"].values():
            for k in ("c", "m"):
                arr = a.get(k)
                if not arr:
                    continue
                for y in range(NY):
                    for u in range(NU):
                        if not seen[u] and any(arr[(y * NU + u) * NS:(y * NU + u + 1) * NS]):
                            seen[u] = True
    keep = [u for u in range(NU) if seen[u]]
    if len(keep) == NU or not keep:
        return []
    for lv in m["levels"]:
        for a in lv["areas"].values():
            for k in ("c", "m"):
                arr = a.get(k)
                if arr:
                    a[k] = [arr[(y * NU + u) * NS + s] for y in range(NY) for u in keep for s in range(NS)]
    dropped = [users[u] for u in range(NU) if u not in keep]
    m["users"] = [users[u] for u in keep]
    write_json(d / "map.json", m)
    if (d / "summary.json").exists():
        s = json.loads((d / "summary.json").read_text(encoding="utf-8"))
        gone = [u for u in dropped if not any(s.get("deaths_by_user", {}).get(u, []))]
        if gone:
            s["deaths_by_user"] = {k: v for k, v in s["deaths_by_user"].items() if k not in gone}
            s["death_shares"] = {k: v for k, v in s["death_shares"].items() if k not in gone}
            write_json(d / "summary.json", s, pretty=True)
    return dropped


def main() -> None:
    changed = {}
    for d in sorted(p for p in WEB.iterdir() if p.is_dir()):
        dropped = tidy(d.name)
        if dropped:
            changed[d.name] = dropped
    for slug, dropped in changed.items():
        print(f"tidy {slug}: dropped {', '.join(dropped)} (no casualties on the map)")
    print(f"tidy: {len(changed)} cities changed")


if __name__ == "__main__":
    main()
