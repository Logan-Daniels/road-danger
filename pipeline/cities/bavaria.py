"""Nuremberg from the statistical offices' accident atlas (Unfallatlas), by OpenStreetMap's districts with residents
from the 2022 Census's 100 m grid, and official totals from the Bavarian statistics office (LfStat), on Munich's pattern.

LfStat's annual reports (H1100D, table 18) give people killed and injured by the vehicle they used for every
kreisfreie Stadt, so deaths by road user are official here. They don't split off the seriously injured, so, as for
Munich, the city's 2024 monthly reports (H1101C, table 3) give the seriously injured share of everyone hurt, and the
atlas's serious accidents, scaled to that, give each year's. The headline population is Destatis's Gemeindeverzeichnis.

    .venv/bin/python -m pipeline.cities.bavaria [slug ...]
"""
from __future__ import annotations

import re
import sys
import warnings

import openpyxl
import pandas as pd

from ..common.export import flat_counts, report, write_areas, write_json
from ..common.geo import points_in_areas
from ..common.germany import ZENSUS_PAGE, census_population
from ..common.schema import ROOT, SCHEMA_VERSION, SEVERITIES, USERS, dirs
from ..common.summary import summarize
from .frankfurt import GV_PAGE, official_population
from .leipzig import atlas
from .munich import LFSTAT, MODES, fetch
from .nrw import levels_for

START, LAST, CRS = 2018, 2025, 25832
SHARED = ROOT / "data" / "raw" / "munich"  # LfStat's statewide reports, already downloaded for Munich
CITIES = {
    "nuremberg": {"name": "Nuremberg", "local": "Nürnberg", "ags": "09564000", "centre": [49.4521, 11.0767],
                  "col": r"N[üu]rn-?\s*berg\s*\(KFS\)", "row": r"Nürnberg(\s*$|\s*,|\s*\(KFS\))"},
    "augsburg": {"pbf": "bayern/schwaben", "name": "Augsburg", "local": "Augsburg", "ags": "09761000", "centre": [48.3705, 10.8978],
                 "col": r"Augs-?\s*burg\s*\(KFS\)", "row": r"Augsburg, Stadt$"},
    "regensburg": {"pbf": "bayern/oberpfalz", "name": "Regensburg", "local": "Regensburg", "ags": "09362000", "centre": [49.0134, 12.1016],
                   "col": r"Regens-?\s*burg\s*\(KFS\)", "row": r"Regensburg, Stadt$"},
    "ingolstadt": {"pbf": "bayern/oberbayern", "name": "Ingolstadt", "local": "Ingolstadt", "ags": "09161000", "centre": [48.7665, 11.4258],
                   "col": r"Ingol-?\s*stadt\s*\(KFS\)", "row": r"Ingolstadt, Stadt$"},
    "wurzburg": {"pbf": "bayern/unterfranken", "name": "Würzburg", "local": "Würzburg", "ags": "09663000", "centre": [49.7913, 9.9534],
                 "col": r"W[üu]rz-?\s*burg\s*\(KFS\)", "row": r"Würzburg, Stadt$"},
}
FILES = ["areas.geojson", "districts.geojson"]


def annual(year: int, col_re: str) -> dict:
    """People killed and injured in one kreisfreie Stadt by the vehicle they used, from LfStat's annual report."""
    warnings.filterwarnings("ignore")
    wb = openpyxl.load_workbook(fetch(f"{LFSTAT}/h1100d_{year}00.xlsx", SHARED / f"h1100d_{year}.xlsx"), read_only=True, data_only=True)
    for name in wb.sheetnames:
        rows = [list(r) for r in wb[name].iter_rows(values_only=True)]
        col = next((j for r in rows[:12] for j, c in enumerate(r)
                    if isinstance(c, str) and re.search(col_re, c.replace("\n", " ").replace("- ", "-"))), None)
        if col is None:
            continue
        out, block = {"killed": {}, "injured": {}}, None
        for r in rows:
            lab = " ".join(c for c in r[:2] if isinstance(c, str)).strip()
            if lab.startswith("Getötete Benutzer"):
                block = "killed"
                continue
            if lab.startswith("Verletzte Benutzer"):
                block = "injured"
                continue
            if block:
                user = next((u for key, u in MODES if lab.startswith(key)), None)
                if user is None:
                    if lab:
                        block = None
                    continue
                v = r[col] if col < len(r) else None
                n = int(v) if isinstance(v, (int, float)) or (isinstance(v, str) and v.strip().isdigit()) else 0
                out[block][user] = out[block].get(user, 0) + n
                if lab.startswith("Übrige"):
                    block = None
        if out["killed"] and out["injured"]:
            return out
    raise RuntimeError(f"no column matching {col_re} in the {year} annual report")


def serious_share(row_re: str, year: int = 2024) -> float:
    """Seriously injured as a share of everyone injured in the city in a year's monthly reports (table 3, by Kreis)."""
    ser = inj = 0
    for m in range(1, 13):
        x = pd.ExcelFile(fetch(f"{LFSTAT}/h1101c_{year}{m:02d}.xlsx", SHARED / f"h1101c_{year}{m:02d}.xlsx"))
        for s in x.sheet_names:
            d = x.parse(s, header=None)
            hit = None
            for _, r in d.iterrows():
                vals = [v for v in r.tolist() if not (isinstance(v, float) and pd.isna(v))]
                if vals and isinstance(vals[0], str) and re.match(row_re, vals[0].strip()):
                    hit = [0 if str(v).strip() in ("-", "") else int(v) for v in vals[1:8]]
                    break
            if hit:
                ser += hit[5]
                inj += hit[5] + hit[6]
                break
    return ser / inj


def build(slug: str) -> None:
    c = CITIES[slug]
    raw, _, web = dirs(slug)
    lv = levels_for(c, raw)
    if not lv:
        raise SystemExit(f"{c['name']}: no usable OpenStreetMap district level")
    land, regbez, kreis = c["ags"][:2].lstrip("0"), c["ags"][2], c["ags"][3:5]
    a = atlas(raw, f"unfallorte_{slug}.csv", land, regbez, kreis, START, LAST)
    years = [y for y in range(START, LAST + 1) if (a.year == y).any()]
    a = a[a.year.isin(years)]
    first = lv[0][2]
    p, outside = points_in_areas(a.dropna(subset=["lat", "lon"]), "lon", "lat", 4326, first, ["id"], 100)
    if outside > 0.03 * max(len(a), 1):
        raise SystemExit(f"{c['name']}: OSM districts miss {outside:,} of {len(a):,} accidents")
    two = len(lv) == 2
    if two:
        p["pid"] = p["id"].map(first.set_index("id")["parent"])
    levels, shapes = [], []
    for i, (kind, label, g) in enumerate(lv):
        g = g.copy()
        g["resident"] = census_population(g).values
        ids = sorted(g["id"], key=int)
        counts = flat_counts(p, "id" if i == 0 else "pid", ids, years, USERS, SEVERITIES)
        res = g.set_index("id")["resident"]
        levels.append({"key": kind, "label": label, "file": FILES[i], "roads": {},
                       "areas": {k: {"pop": [int(res.get(k, 0))], "c": counts[k]} for k in ids}})
        shapes.append((g, FILES[i], "parent" if (i == 0 and two) else None, 10 if i == 0 else 15))
    data = {
        "schema": SCHEMA_VERSION, "slug": slug, "years": years, "users": USERS, "severities": SEVERITIES, "values": None, "unit": "collisions",
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": 2022, "when": "2022 Census (15 May 2022), 100 m grid"}],
        "traffic": [], "levels": levels, "extras": {},
    }
    write_json(web / "map.json", data)
    for g, file, parent, tol in shapes:
        write_areas(g, web / file, "id", "name", parent_col=parent, tolerance=tol)
    off = {y: annual(y, c["col"]) for y in years}
    share = serious_share(c["row"])
    sh = a.groupby(["year", "road_user"])[["fatal", "serious", "slight"]].sum()
    scale = share * sum(off[2024]["injured"].values()) / sh.loc[2024, "serious"].sum()
    rows = []
    for y in years:
        part = sh.loc[y].reindex(USERS).fillna(0)
        serious = part["serious"].sum() * scale
        for u in USERS:
            s_u = serious * part.at[u, "serious"] / max(part["serious"].sum(), 1)
            injured_u = off[y]["injured"].get(u, 0)
            rows.append({"year": y, "road_user": u, "fatal": off[y]["killed"].get(u, 0),
                         "serious": min(s_u, injured_u) if injured_u else s_u, "slight": max(injured_u - s_u, 0)})
    tot = pd.DataFrame(rows)
    pop, when = official_population(raw, c["ags"])
    grid = int(shapes[0][0]["resident"].sum())
    write_json(web / "summary.json", summarize(slug, tot, years, USERS, pop, int(when[-4:]), ksi=True), pretty=True)
    lvs = [(l["key"], l["label"], len(l["areas"])) for l in levels]
    write_json(web / "meta.json", meta(slug, c, years, lvs, pop, when, grid, share), pretty=True)
    print(f"{c['name']}: {len(a):,} injury accidents {years[0]} to {years[-1]}, {len(p):,} placed in {len(first)} {lv[0][1]} ({outside:,} outside); "
          f"levels {[(l['label'], len(l['areas'])) for l in levels]}; official deaths { {y: sum(off[y]['killed'].values()) for y in years} }; "
          f"serious share {share:.3f}, scale {scale:.3f}; population {pop:,} ({when}); grid {grid:,}")
    report(web)


def meta(slug, c, years, lv, pop, when, grid, share) -> dict:
    mapped = " and ".join(f"{n} {label}" for _, label, n in lv)
    return {
        "schema": SCHEMA_VERSION, "slug": slug, "name": c["name"], "country": "Germany", "country_code": "DE", "nation": "Bavaria",
        "centre": c["centre"], "counts": "collisions",
        "boundary": {"description": f"The City of {c['local']}, mapped by its {mapped}",
                     "source": "OpenStreetMap's administrative boundaries (admin levels 10 and 9)", "url": "https://www.openstreetmap.org/copyright"},
        "population": {"value": pop, "year": int(when[-4:]),
                       "source": f"Destatis, Gemeindeverzeichnis: official population at {when} (Census 2022 basis); the map's areas use the "
                                 f"2022 Census's 100 m grid ({grid:,} residents in all)",
                       "url": GV_PAGE, "when": when},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Died within 30 days of the accident", "fatal_days": 30,
            "serious": "Seriously injured: admitted to hospital for at least 24 hours", "slight": "Slightly injured: all other injuries",
            "reported": "Accidents with personal injury recorded by the police",
            "map": "The map counts accidents, each by its worst injury; the city's totals count people",
        },
        "severity_map": {"fatal": "UKATEGORIE 1 (map); Getötete (totals)", "serious": "UKATEGORIE 2 (map); seriously injured, estimated (totals)",
                         "slight": "UKATEGORIE 3 (map); Verletzte minus seriously injured (totals)"},
        "user_map": {"Pedestrian": "accidents involving a pedestrian; in the totals, pedestrians killed or hurt",
                     "Cyclist": "involving a cyclist (and no pedestrian); in the totals, people on bicycles and pedelecs",
                     "Motorcyclist": "involving a motorcycle or moped; in the totals, people on motorcycles and mopeds",
                     "Other": "other road users, such as e-scooters, buses and trams; in the totals, goods vehicles and others",
                     "Car occupant": "involving cars and goods vehicles only; in the totals, people in cars"},
        "comparable": {"ksi": None},
        "levels": [{"key": k, "label": label, "count": n, "boundary": f"{c['local']}'s {n} {label} (OpenStreetMap)"} for k, label, n in lv],
        "match": f"Accidents placed in the {lv[0][1][:-1]} their coordinates fall in (within 100 m of an edge)",
        "sources": [
            {"name": "Statistische Ämter des Bundes und der Länder, Unfallatlas (accident locations)", "url": "https://unfallatlas.statistikportal.de/",
             "licence": "Datenlizenz Deutschland – Namensnennung – Version 2.0"},
            {"name": f"Bayerisches Landesamt für Statistik, Straßenverkehrsunfälle in Bayern (H1100D annual reports {years[0]} to {years[-1]}; H1101C monthly reports 2024)",
             "url": "https://www.statistik.bayern.de/statistik/wirtschaft_handel/verkehr/index.html", "licence": "Creative Commons Attribution 4.0"},
            {"name": "Destatis, Gemeindeverzeichnis (GV-ISys), municipalities by area and population", "url": GV_PAGE,
             "licence": "Datenlizenz Deutschland – Namensnennung – Version 2.0"},
            {"name": "OpenStreetMap, administrative boundaries via the Overpass API", "url": "https://www.openstreetmap.org/copyright",
             "licence": "Open Database License 1.0"},
            {"name": "Statistische Ämter des Bundes und der Länder, Zensus 2022: population in 100 m grid cells", "url": ZENSUS_PAGE,
             "licence": "Datenlizenz Deutschland – Namensnennung – Version 2.0"},
        ],
        "attribution": "Statistische Ämter des Bundes und der Länder (Unfallatlas, Zensus 2022), Bayerisches Landesamt für Statistik, Destatis and © OpenStreetMap contributors.",
        "caveats": [
            "The map counts accidents, each by its worst injury, not people: an accident that killed one person and seriously injured two counts once, as fatal.",
            "The atlas records who was involved, not who was hurt, so each accident goes to its most vulnerable party: pedestrian, then cyclist, motorcyclist, other road users (such as e-scooters, buses and trams), then car. The city's deaths by road user are the statistical office's own counts by vehicle.",
            f"The statistical office's annual tables don't split off the seriously injured, so they're estimated: {share * 100:.1f}% of people hurt in the city's 2024 monthly reports were seriously injured, and other years scale the atlas's serious accidents to match.",
            f"The map's areas are OpenStreetMap's administrative boundaries, and their residents come from the 2022 Census's 100 m grid (each cell placed by its centre): {grid:,} in all, against the official {pop:,} at {when}.",
            "There are no citywide traffic counts on the same basis, so the map has residents only.",
        ],
    }


if __name__ == "__main__":
    for s in sys.argv[1:] or list(CITIES):
        build(s)
