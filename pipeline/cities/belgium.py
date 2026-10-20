"""Belgian cities other than Brussels from Statbel's geolocated road accidents with casualties (2017 to 2024), mapped
by their districts or former municipalities (deelgemeenten, sections) built from Statbel's statistical sectors, with
the sectors' residents on 1 January 2024.

Statbel publishes people killed and injured by region only, so for these cities the map and the totals count
accidents, each by its worst injury and given to the most vulnerable of its two named parties (as Brussels' map does).

    .venv/bin/python -m pipeline.cities.belgium antwerp ghent charleroi liege
"""
from __future__ import annotations

import sys
import zipfile

import geopandas as gpd
import pandas as pd
import pyogrio

from ..common.export import flat_counts, report, write_areas, write_json
from ..common.fetch import fetch
from ..common.geo import points_in_areas
from ..common.schema import ROOT, SCHEMA_VERSION, SEVERITIES, USERS, dirs
from ..common.summary import summarize
from .brussels import CLASS, COLS, MAP, MAP_PAGE

RAW = ROOT / "data" / "raw" / "belgium"
SB = "https://statbel.fgov.be/sites/default/files/files/opendata"
SECTORS = f"{SB}/Statistische%20sectoren/sh_statbel_statistical_sectors_31370_20240101.geojson.zip"  # the year of the populations
SECTORS_PAGE = "https://statbel.fgov.be/en/open-data/statistical-sectors-2024"
POP = f"{SB}/bevolking/sectoren/OPENDATA_SECTOREN_2024.zip"
POP_PAGE = "https://statbel.fgov.be/en/open-data/population-statistical-sector-10"
CRS = 31370
ACCENTS = {"Liege": "Liège", "Chenee": "Chênée", "Grivegnee": "Grivegnée"}
# area: "district" uses Antwerp's districts (tx_munty_dstr), "section" the deelgemeenten or sections (cd_sub_munty)
CITIES = {
    "antwerp": {"name": "Antwerp", "nis": "11002", "area": "district", "label": "Districts", "centre": [51.2194, 4.4025]},
    "ghent": {"name": "Ghent", "nis": "44021", "area": "section", "label": "Deelgemeenten", "centre": [51.0543, 3.7174]},
    "charleroi": {"name": "Charleroi", "nis": "52011", "area": "section", "label": "Sections", "centre": [50.4108, 4.4446]},
    "liege": {"name": "Liège", "nis": "62063", "area": "section", "label": "Sections", "centre": [50.6326, 5.5797]},
}


def accidents() -> pd.DataFrame:
    cut = RAW / "map_cities.parquet"
    if not cut.exists():
        RAW.mkdir(parents=True, exist_ok=True)
        z = fetch(MAP, RAW / "OPENDATA_MAP_2017-2024.zip")
        with zipfile.ZipFile(z) as f:
            d = pd.read_csv(f.open("OPENDATA_MAP_2017-2024.txt"), sep="|", encoding="utf-8-sig", usecols=COLS, low_memory=False)
        d = d[d["CD_NIS"].astype(str).isin({c["nis"] for c in CITIES.values()})].copy()
        for c in ("MS_X_COORD", "MS_Y_COORD"):
            d[c] = pd.to_numeric(d[c].astype(str).str.replace(",", "."), errors="coerce")
        d.to_parquet(cut, index=False)
        z.unlink()
    a = pd.read_parquet(cut)
    a["year"] = a["DT_YEAR_COLLISION"].astype(int)
    sev = a["CD_CLASS_ACCIDENTS"].map(CLASS)
    for s in SEVERITIES:
        a[s] = (sev == s).astype(int)
    kinds = (a["TX_ROAD_USR_TYPE1_FR"].fillna("") + "|" + a["TX_ROAD_USR_TYPE2_FR"].fillna("")).str.lower()
    a["road_user"] = "Car occupant"
    a.loc[kinds.str.contains("autres"), "road_user"] = "Other"
    a.loc[kinds.str.contains("motocyclette|cyclomoteur"), "road_user"] = "Motorcyclist"
    a.loc[kinds.str.contains("bicyclette"), "road_user"] = "Cyclist"
    a.loc[kinds.str.contains("piéton"), "road_user"] = "Pedestrian"
    return a


def areas(cfg: dict) -> gpd.GeoDataFrame:
    f = RAW / "sh_statbel_statistical_sectors_31370_20240101.geojson"
    if not f.exists():
        with zipfile.ZipFile(fetch(SECTORS, RAW / "sectors_2024.geojson.zip")) as z:
            name = next(n for n in z.namelist() if n.endswith(".geojson"))
            f.write_bytes(z.read(name))
    s = pyogrio.read_dataframe(f, where=f"cd_munty_refnis = '{cfg['nis']}'")
    with zipfile.ZipFile(fetch(POP, RAW / "pop_sectors_2024.zip")) as z:
        p = pd.read_csv(z.open(z.namelist()[0]), sep="|", encoding="utf-8-sig", low_memory=False)
    pop = p.set_index("CD_SECTOR")["TOTAL"]
    s["resident"] = s["cd_sector"].map(pop).fillna(0)
    # official section labels carry notes ("+ Partie De ...", "*", "&"); keep the place's own name
    pretty = lambda v: (v.str.strip().str.replace("_", "-").str.split(r"\s*\+\s*| & ", regex=True).str[0].str.replace("*", "", regex=False)  # noqa: E731
                        .str.replace(r"\s*\(", " (", regex=True).str.strip().str.title())
    if cfg["area"] == "district":
        s["id"], s["name"] = s["tx_munty_dstr"].str.strip(), pretty(s["tx_munty_dstr"])
    else:
        french = cfg["nis"].startswith(("5", "6", "8", "9"))  # Walloon provinces' NIS codes
        s["id"], s["name"] = s["cd_sub_munty"], pretty(s["tx_sub_munty_fr" if french else "tx_sub_munty_nl"])
    s = s[s["id"].astype(str).str.len() > 0]
    g = s.dissolve(by="id", aggfunc={"name": "first", "resident": "sum"}).reset_index()
    # slivers ("Partie de ...", a boundary change) join the area they share the longest border with
    sliver = g["name"].str.match(r"(?i)partie |modification de limite")
    for i in g.index[sliver]:
        others = g[~sliver]
        shared = others.geometry.intersection(g.at[i, "geometry"].boundary).length
        j = shared.idxmax()
        g.at[j, "geometry"] = g.at[j, "geometry"].union(g.at[i, "geometry"])
        g.at[j, "resident"] += g.at[i, "resident"]
        s.loc[s["id"] == g.at[i, "id"], "id"] = g.at[j, "id"]
    g = g[~sliver].reset_index(drop=True)
    g["resident"] = g["resident"].astype(int)
    for plain, accented in ACCENTS.items():  # Statbel's labels are upper case without accents
        g["name"] = g["name"].str.replace(plain, accented, regex=False)
    unmatched = int((~s["cd_sector"].isin(pop.index)).sum())
    return g.set_crs(CRS, allow_override=True), unmatched


def build(slug: str, a: pd.DataFrame) -> None:
    cfg = CITIES[slug]
    _, _, web = dirs(slug)
    a = a[a["CD_NIS"].astype(str) == cfg["nis"]]
    years = sorted(int(y) for y in a.year.unique())
    g, unmatched = areas(cfg)
    placed = a.dropna(subset=["MS_X_COORD", "MS_Y_COORD"])
    pts, outside = points_in_areas(placed, "MS_X_COORD", "MS_Y_COORD", CRS, g[["id", "geometry"]], ["id"], 100)
    ids = sorted(g["id"])
    counts = flat_counts(pts, "id", ids, years, USERS, SEVERITIES)
    res = g.set_index("id")["resident"]
    data = {
        "schema": SCHEMA_VERSION, "slug": slug, "years": years, "users": USERS, "severities": SEVERITIES, "values": None, "unit": "collisions",
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": 2024, "when": "1 January 2024 (Statbel)"}],
        "traffic": [], "levels": [{"key": cfg["area"], "label": cfg["label"], "file": "areas.geojson", "roads": {},
                                   "areas": {k: {"pop": [int(res.get(k, 0))], "c": counts[k]} for k in ids}}],
        "extras": {},
    }
    write_json(web / "map.json", data)
    write_areas(g, web / "areas.geojson", "id", "name", tolerance=10)
    tot = a.groupby(["year", "road_user"])[SEVERITIES].sum().reset_index()
    total = int(res.sum())
    write_json(web / "summary.json", summarize(slug, tot, years, USERS, total, 2024, ksi=True), pretty=True)
    write_json(web / "meta.json", meta(slug, cfg, years, total, len(g), len(a), len(placed)), pretty=True)
    print(f"{cfg['name']}: {len(a):,} injury accidents {years[0]} to {years[-1]}, {len(placed):,} with coordinates, {len(pts):,} placed in "
          f"{len(g)} {cfg['label'].lower()} ({outside:,} outside); fatal by year {a.groupby('year').fatal.sum().to_dict()}; residents {total:,} "
          f"({unmatched} sectors without a 2024 population); areas {sorted(g['name'])}")
    report(web)


def meta(slug, cfg, years, pop, n_areas, n, placed) -> dict:
    return {
        "schema": SCHEMA_VERSION, "slug": slug, "name": cfg["name"], "country": "Belgium", "country_code": "BE",
        "centre": cfg["centre"], "counts": "collisions", "totals": "collisions",
        "boundary": {"description": f"The municipality of {cfg['name']}, mapped by its {cfg['label'].lower()}, built from Statbel's statistical sectors",
                     "source": "Statbel, statistical sectors on 1 January 2024", "url": SECTORS_PAGE},
        "population": {"value": pop, "year": 2024, "source": "Statbel, population by statistical sector, 1 January 2024", "url": POP_PAGE, "when": "1 January 2024"},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Fatal accident: someone was killed at the scene or died within 30 days", "fatal_days": 30,
            "serious": "Accident with someone seriously injured (in hospital for more than 24 hours)", "slight": "Accident with only slight injuries",
            "reported": "Road accidents with casualties on public roads, recorded by the police and completed by Statbel",
            "map": "The map and the totals count accidents, each by its worst injury, not people",
        },
        "severity_map": {"fatal": "CD_CLASS_ACCIDENTS 1 and 2", "serious": "CD_CLASS_ACCIDENTS 3", "slight": "CD_CLASS_ACCIDENTS 4"},
        "user_map": {"Pedestrian": "accidents involving a pedestrian", "Cyclist": "involving a bicycle (and no pedestrian)",
                     "Motorcyclist": "involving a motorcycle or moped", "Other": "involving another light vehicle, such as an e-scooter",
                     "Car occupant": "every other accident: cars, vans, lorries and buses", "Bus passenger": "not separated"},
        "comparable": {"ksi": None},
        "levels": [{"key": cfg["area"], "label": cfg["label"], "count": n_areas, "boundary": "Statbel's statistical sectors, joined into "
                    + ("Antwerp's districts" if cfg["area"] == "district" else "the former municipalities they belong to")}],
        "match": "Accidents placed in the area their coordinates fall in (within 100 m of an edge)",
        "sources": [
            {"name": "Statbel, geolocation of road traffic accidents 2017 to 2024", "url": MAP_PAGE, "licence": "Statbel open data (Licence Ouverte)"},
            {"name": "Statbel, statistical sectors 2024", "url": SECTORS_PAGE, "licence": "Statbel open data"},
            {"name": "Statbel, population by statistical sector, 1 January 2024", "url": POP_PAGE, "licence": "Statbel open data"},
        ],
        "attribution": "Statbel (Directorate-General Statistics, Statistics Belgium).",
        "caveats": [
            "Statbel publishes the people killed and injured for Belgium's three regions only, so this map and its totals count accidents, each by its worst injury: the deaths here are fatal accidents, a little below the number of people killed.",
            f"Statbel's file names the two main parties in each accident, not who was hurt, so each accident goes to its most vulnerable party. {n - placed:,} of the {n:,} accidents have no coordinates and are left off the map, but not out of the totals.",
            "Areas and residents are Statbel's statistical sectors (residents on 1 January 2024), used for every year.",
            "There are no citywide traffic counts on the same basis, so the map has residents only.",
        ],
    }


if __name__ == "__main__":
    acc = accidents()
    for s in sys.argv[1:] or list(CITIES):
        build(s, acc)
