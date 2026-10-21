"""More German cities from the statistical offices' accident atlas (Unfallatlas) alone, for states whose offices publish
no open yearly counts of people killed and injured by city (the GENESIS databases need an account): the map and the
totals both count accidents, each by its worst injury and given to its most vulnerable party, as the Dutch cities do.
Districts come from OpenStreetMap, residents from the 2022 Census's 100 m grid, the headline population from Destatis.

    .venv/bin/python -m pipeline.cities.germany_atlas [slug ...]
"""
from __future__ import annotations

import io
import sys
import zipfile

import geopandas as gpd
import pandas as pd
import requests

from ..common.export import flat_counts, report, write_areas, write_json
from ..common.fetch import UA
from ..common.geo import points_in_areas
from ..common.germany import ZENSUS_PAGE, census_population
from ..common.schema import ROOT, SCHEMA_VERSION, SEVERITIES, USERS, dirs
from ..common.summary import summarize
from .berlin import ATLAS, frame
from .frankfurt import GV_PAGE, official_population
from ..common.germany import districts
from .nrw import levels_for, numbered

START, LAST, CRS = 2018, 2025, 25832
CUT = ROOT / "data" / "raw" / "de" / "atlas_more.parquet"
FILES = ["areas.geojson", "districts.geojson"]
CITIES = {
    "stuttgart": {"name": "Stuttgart", "ags": "08111000", "centre": [48.7758, 9.1829]},
    "hanover": {"name": "Hanover", "local": "Hannover", "ags": "03241001", "centre": [52.3759, 9.7320]},
    "bremen": {"name": "Bremen", "ags": "04011000", "centre": [53.0793, 8.8017]},
    "mannheim": {"name": "Mannheim", "ags": "08222000", "centre": [49.4875, 8.4660]},
    # flat: OSM maps the inner Stadtteile at level 10 and the incorporated villages at level 9, so the two together, without
    # overlap, are the city's districts
    "karlsruhe": {"name": "Karlsruhe", "ags": "08212000", "centre": [49.0069, 8.4037], "flat": True},
    "wiesbaden": {"name": "Wiesbaden", "ags": "06414000", "centre": [50.0782, 8.2398]},
    "kassel": {"name": "Kassel", "ags": "06611000", "centre": [51.3127, 9.4797]},
    "mainz": {"name": "Mainz", "ags": "07315000", "centre": [49.9929, 8.2473]},
    "kiel": {"name": "Kiel", "ags": "01002000", "centre": [54.3233, 10.1228]},
    "chemnitz": {"name": "Chemnitz", "ags": "14511000", "centre": [50.8278, 12.9214], "flat": True},
    "magdeburg": {"name": "Magdeburg", "ags": "15003000", "centre": [52.1205, 11.6276], "big": None},  # OSM's level 9 is three slivers
    "halle": {"name": "Halle (Saale)", "ags": "15002000", "centre": [51.4969, 11.9688], "flat": True},  # some Stadtteile overlap
    "erfurt": {"name": "Erfurt", "ags": "16051000", "centre": [50.9848, 11.0299]},
    "rostock": {"name": "Rostock", "ags": "13003000", "centre": [54.0924, 12.0991]},
    "braunschweig": {"name": "Braunschweig", "ags": "03101000", "centre": [52.2689, 10.5268]},
    "freiburg": {"name": "Freiburg im Breisgau", "ags": "08311000", "centre": [47.9990, 7.8421], "flat": True},
    "lubeck": {"name": "Lübeck", "ags": "01003000", "centre": [53.8655, 10.6866]},
}


def key(ags: str) -> tuple[str, str, str, str]:
    return ags[:2].lstrip("0"), ags[2], ags[3:5].lstrip("0"), ags[5:].lstrip("0") or "0"


def cut() -> pd.DataFrame:
    """The atlas's accidents in every city above, from each year's national file, downloaded once."""
    if not CUT.exists():
        want = {key(c["ags"]) for c in CITIES.values()}
        frames = []
        for y in range(START, LAST + 1):
            r = requests.get(ATLAS.format(y=y), headers=UA, timeout=900)
            r.raise_for_status()
            z = zipfile.ZipFile(io.BytesIO(r.content))
            member = max((i for i in z.infolist() if i.filename.lower().endswith((".csv", ".txt"))), key=lambda i: i.file_size)
            data = z.read(member.filename)
            try:
                d = pd.read_csv(io.BytesIO(data), sep=";", dtype=str, encoding="utf-8-sig")
            except UnicodeDecodeError:
                d = pd.read_csv(io.BytesIO(data), sep=";", dtype=str, encoding="latin-1")
            d.columns = [c.strip() for c in d.columns]
            k = list(zip(d["ULAND"].str.strip().str.lstrip("0"), d["UREGBEZ"].str.strip(), d["UKREIS"].str.strip().str.lstrip("0"),
                         d["UGEMEINDE"].str.strip().str.lstrip("0").replace("", "0")))
            d = d[[t in want for t in k]].copy()
            print(f"  atlas {y}: {len(d):,} accidents in the {len(want)} cities", flush=True)
            frames.append(d)
        pd.concat(frames).to_parquet(CUT, index=False)
    return pd.read_parquet(CUT)


def flat_level(c: dict, raw) -> list:
    """Level 10 districts plus what's left of the level 9 ones outside them, as one level of Stadtteile."""
    g = districts(c["ags"], ("9", "10"), raw / "osm_districts.json").to_crs(CRS)
    g["geometry"] = g.geometry.buffer(0)
    # smallest first, each keeping only what no smaller area already covers, so nested or overlapping areas don't
    # count the same ground twice (level 9 villages around level 10 Stadtteile, or Stadtteile drawn over each other)
    g = g.assign(size=g.area).sort_values("size").reset_index(drop=True)
    taken = None
    for i in g.index:
        geom = g.at[i, "geometry"]
        if taken is not None:
            geom = geom.difference(taken)
        g.at[i, "geometry"] = geom
        taken = geom if taken is None else taken.union(geom)
    g = g[g.area > 10_000]
    return [("small", "Stadtteile", numbered(gpd.GeoDataFrame(g.drop(columns="size"), crs=CRS).reset_index(drop=True)))]


def build(slug: str, all_rows: pd.DataFrame) -> None:
    c = CITIES[slug]
    raw, _, web = dirs(slug)
    raw.mkdir(parents=True, exist_ok=True)
    land, regbez, kreis, gem = key(c["ags"])
    d = all_rows[(all_rows["ULAND"].str.strip().str.lstrip("0") == land) & (all_rows["UREGBEZ"].str.strip() == regbez)
                 & (all_rows["UKREIS"].str.strip().str.lstrip("0") == kreis)
                 & (all_rows["UGEMEINDE"].str.strip().str.lstrip("0").replace("", "0") == gem)]
    a = frame(d, START, LAST)
    years = [y for y in range(START, LAST + 1) if (a.year == y).sum() > 0]
    years = years[next(i for i in range(len(years)) if years[i:] == list(range(years[i], years[-1] + 1))):]  # no gaps
    a = a[a.year.isin(years)]
    lv = flat_level(c, raw) if c.get("flat") else levels_for(c, raw)
    if not lv:
        print(f"{c['name']}: no usable OpenStreetMap district level, skipped")
        return
    first = lv[0][2]
    p, outside = points_in_areas(a.dropna(subset=["lat", "lon"]), "lon", "lat", 4326, first, ["id"], 100)
    if outside > 0.03 * max(len(a), 1) and len(lv) == 2:  # the smaller areas leave gaps: try the larger ones alone
        lv = lv[1:]
        first = lv[0][2]
        p, outside = points_in_areas(a.dropna(subset=["lat", "lon"]), "lon", "lat", 4326, first, ["id"], 100)
    if outside > 0.03 * max(len(a), 1):
        print(f"{c['name']}: OSM districts miss {outside:,} of {len(a):,} accidents, skipped")
        return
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
    data = {"schema": SCHEMA_VERSION, "slug": slug, "years": years, "users": USERS, "severities": SEVERITIES, "values": None,
            "unit": "collisions", "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": 2022, "when": "2022 Census (15 May 2022), 100 m grid"}],
            "traffic": [], "levels": levels, "extras": {}}
    write_json(web / "map.json", data)
    for g, file, parent, tol in shapes:
        write_areas(g, web / file, "id", "name", parent_col=parent, tolerance=tol)
    tot = a.groupby(["year", "road_user"])[SEVERITIES].sum().reset_index()
    pop, when = official_population(raw, c["ags"])
    grid = int(shapes[0][0]["resident"].sum())
    write_json(web / "summary.json", summarize(slug, tot, years, USERS, pop, int(when[-4:]), ksi=True), pretty=True)
    write_json(web / "meta.json", meta(slug, c, years, [(l["key"], l["label"], len(l["areas"])) for l in levels], pop, when, grid, len(a), len(p)), pretty=True)
    print(f"{c['name']}: {len(a):,} injury accidents {years[0]} to {years[-1]}, {len(p):,} placed ({outside:,} outside); levels "
          f"{[(l['label'], len(l['areas'])) for l in levels]}; fatal by year {a.groupby('year').fatal.sum().to_dict()}; population {pop:,}; grid {grid:,}")
    report(web)


def meta(slug, c, years, lv, pop, when, grid, n, placed) -> dict:
    return {
        "schema": SCHEMA_VERSION, "slug": slug, "name": c["name"], "country": "Germany", "country_code": "DE",
        "centre": c["centre"], "counts": "collisions", "totals": "collisions",
        "boundary": {"description": f"The city of {c.get('local', c['name'])} (municipality {c['ags']})", "source": "OpenStreetMap's administrative boundaries",
                     "url": "https://www.openstreetmap.org/copyright"},
        "population": {"value": pop, "year": int(when[-4:]), "source": f"Destatis, Gemeindeverzeichnis: official population at {when} (Census 2022 basis)",
                       "url": GV_PAGE, "when": when},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Fatal accident: someone died within 30 days", "fatal_days": 30,
            "serious": "Accident with someone seriously injured (in hospital for at least 24 hours)", "slight": "Accident with only slight injuries",
            "reported": "Road accidents with personal injury recorded by the police, in the statistical offices' accident atlas",
            "map": "The map and the totals count accidents, each by its worst injury, not people",
        },
        "severity_map": {"fatal": "UKATEGORIE 1", "serious": "UKATEGORIE 2", "slight": "UKATEGORIE 3"},
        "user_map": {"Pedestrian": "IstFuss", "Cyclist": "IstRad (and no pedestrian)", "Motorcyclist": "IstKrad", "Other": "IstSonstig",
                     "Car occupant": "IstPKW", "Bus passenger": "not separated"},
        "comparable": {"ksi": None},
        "levels": [{"key": k, "label": label, "count": count, "boundary": "OpenStreetMap's administrative boundaries"} for k, label, count in lv],
        "match": "Accidents placed in the district their coordinates fall in (within 100 m of an edge)",
        "sources": [
            {"name": "Statistische Ämter des Bundes und der Länder, Unfallatlas (accident locations)", "url": "https://unfallatlas.statistikportal.de/", "licence": "Data licence Germany – attribution – 2.0"},
            {"name": "Destatis, Gemeindeverzeichnis (official population)", "url": GV_PAGE, "licence": "Data licence Germany – attribution – 2.0"},
            {"name": "Statistische Ämter des Bundes und der Länder, Zensus 2022, 100 m grid", "url": ZENSUS_PAGE, "licence": "Data licence Germany – attribution – 2.0"},
            {"name": "OpenStreetMap, administrative boundaries via the Overpass API", "url": "https://www.openstreetmap.org/copyright", "licence": "Open Database License 1.0"},
        ],
        "attribution": "Statistische Ämter des Bundes und der Länder (Unfallatlas, Zensus 2022), Destatis, © OpenStreetMap contributors.",
        "caveats": [
            "The state statistics office publishes no open yearly count of people killed and injured in the city, so this map and its totals count accidents, each by its worst injury: the deaths here are fatal accidents, a little below the number of people killed.",
            "The atlas says who was involved in each accident, not who was hurt, so each accident goes to its most vulnerable party: pedestrian, then cyclist, motorcyclist, other, then car occupant.",
            f"The map's areas are OpenStreetMap's administrative boundaries, and their residents come from the 2022 Census's 100 m grid: {grid:,} in all, against the official {pop:,} at {when}.",
            "There are no citywide traffic counts on the same basis, so the map has residents only.",
        ],
    }


if __name__ == "__main__":
    rows = cut()
    for s in sys.argv[1:] or list(CITIES):
        try:
            build(s, rows)
        except Exception as e:  # one city's OpenStreetMap or population problem shouldn't stop the others
            print(f"{CITIES[s]['name']}: failed ({type(e).__name__}: {str(e)[:160]})")
