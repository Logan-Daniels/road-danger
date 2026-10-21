"""Dutch cities from BRON (Bestand geRegistreerde Ongevallen in Nederland), the police-registered road accidents that
Rijkswaterstaat publishes with their locations, 2016 to 2025: fatal and injury accidents, each with its parties, by
CBS wijk (district), with the districts' residents and boundaries from CBS's Wijk- en buurtkaart 2024 (PDOK).

The public file says whether an accident was fatal, caused injuries or only damage, but not how many people were
killed or hurt, or how badly, so the map counts accidents: fatal ones and injury ones.

    .venv/bin/python -m pipeline.cities.netherlands amsterdam rotterdam thehague utrecht eindhoven groningen
"""
from __future__ import annotations

import json
import sys
import urllib.parse
import zipfile

import geopandas as gpd
import pandas as pd

from ..common.export import flat_counts, report, write_areas, write_json
from ..common.fetch import fetch
from ..common.geo import points_in_areas
from ..common.schema import ROOT, SCHEMA_VERSION, USERS, dirs
from ..common.summary import summarize

BRON = "https://downloads.rijkswaterstaatdata.nl/bron/01-01-2016_31-12-2025.zip"
BRON_PAGE = "https://data.overheid.nl/dataset/9841-verkeersongevallen---bestand-geregistreerde-ongevallen-nederland"
WFS = "https://service.pdok.nl/cbs/wijkenbuurten/2024/wfs/v1_0"
WFS_PAGE = "https://www.cbs.nl/nl-nl/dossier/nederland-regionaal/geografische-data/wijk-en-buurtkaart-2024"
RAW = ROOT / "data" / "raw" / "nl"
CRS, SEVS = 28992, ["fatal", "slight"]
# gme: the CBS municipality code. BRON files every year's accidents under today's municipalities (no accident carries
# the codes of Weesp, Haren or Ten Boer, merged into Amsterdam and Groningen since 2016), so one code is enough; a list
# lets a city take in others if a future file keeps old codes.
CITIES = {
    "amsterdam": {"name": "Amsterdam", "gme": [363], "centre": [52.3676, 4.9041]},
    "rotterdam": {"name": "Rotterdam", "gme": [599], "centre": [51.9244, 4.4777]},
    "thehague": {"name": "The Hague", "gme": [518], "centre": [52.0705, 4.3007]},
    "utrecht": {"name": "Utrecht", "gme": [344], "centre": [52.0907, 5.1214]},
    "eindhoven": {"name": "Eindhoven", "gme": [772], "centre": [51.4416, 5.4697]},
    "groningen": {"name": "Groningen", "gme": [14], "centre": [53.2194, 6.5665]},
    "tilburg": {"name": "Tilburg", "gme": [855], "centre": [51.5555, 5.0913]},
    "almere": {"name": "Almere", "gme": [34], "centre": [52.3508, 5.2647]},
    "breda": {"name": "Breda", "gme": [758], "centre": [51.5719, 4.7683]},
    "nijmegen": {"name": "Nijmegen", "gme": [268], "centre": [51.8126, 5.8372]},
    "apeldoorn": {"name": "Apeldoorn", "gme": [200], "centre": [52.2112, 5.9699]},
    "haarlem": {"name": "Haarlem", "gme": [392], "centre": [52.3874, 4.6462]},
    "arnhem": {"name": "Arnhem", "gme": [202], "centre": [51.9851, 5.8987]},
    "enschede": {"name": "Enschede", "gme": [153], "centre": [52.2215, 6.8937]},
    "amersfoort": {"name": "Amersfoort", "gme": [307], "centre": [52.1561, 5.3878]},
}
WALK, CYCLE, RIDE = {71}, {64, 65, 66}, {31, 61, 62}  # pedestrian; bicycle, mobility scooter, e-bike; motorcycle, moped
MOTOR = {1, 11, 21, 22, 23, 24, 41, 51, 63}  # car, van, lorry, tractor units, bus, farm vehicle, train or tram, microcar


def road_user(parties: set) -> str:
    """The most vulnerable party named in the accident."""
    if parties & WALK:
        return "Pedestrian"
    if parties & CYCLE:
        return "Cyclist"
    if parties & RIDE:
        return "Motorcyclist"
    if parties & MOTOR:
        return "Car occupant"
    return "Other"


def accidents() -> pd.DataFrame:
    """The cities' fatal and injury accidents with coordinates and road users, cut once to Parquet (the 307 MB
    national zip is deleted afterwards)."""
    out = RAW / "bron_cities.parquet"
    if not out.exists():
        RAW.mkdir(parents=True, exist_ok=True)
        z = fetch(BRON, RAW / "bron_2016_2025.zip")
        gmes = {g for c in CITIES.values() for g in c["gme"]}
        with zipfile.ZipFile(z) as f:
            base = next(n for n in f.namelist() if n.endswith("Ongevallengegevens/ongevallen.txt")).rsplit("Ongevallengegevens/", 1)[0]
            o = pd.read_csv(f.open(base + "Ongevallengegevens/ongevallen.txt"), low_memory=False,
                            usecols=["VKL_NUMMER", "JAAR_VKL", "AP3_CODE", "GME_ID", "FK_VELD5"])
            o = o[o.GME_ID.isin(gmes) & o.AP3_CODE.isin(["DOD", "LET"])]
            pt = pd.read_csv(f.open(base + "Netwerkgegevens/puntlocaties.txt"), usecols=["FK_VELD5", "X_COORD", "Y_COORD"])
            o = o.merge(pt.drop_duplicates("FK_VELD5"), on="FK_VELD5", how="left")
            pj = pd.read_csv(f.open(base + "Ongevallengegevens/partijen.txt"), usecols=["VKL_NUMMER", "OTE_ID"], low_memory=False)
        pj = pj[pj.VKL_NUMMER.isin(set(o.VKL_NUMMER))]
        users = pj.groupby("VKL_NUMMER").OTE_ID.apply(lambda s: road_user(set(pd.to_numeric(s, errors="coerce").dropna().astype(int))))
        o["road_user"] = o.VKL_NUMMER.map(users).fillna("Other")
        o.to_parquet(out, index=False)
        z.unlink()
    a = pd.read_parquet(out)
    a["year"] = a.JAAR_VKL.astype(int)
    a["fatal"], a["slight"] = (a.AP3_CODE == "DOD").astype(int), (a.AP3_CODE == "LET").astype(int)
    return a


def wijken(gme: int) -> gpd.GeoDataFrame:
    flt = (f"<Filter><PropertyIsEqualTo><ValueReference>gemeentecode</ValueReference><Literal>GM{gme:04d}</Literal>"
           "</PropertyIsEqualTo></Filter>")
    url = (f"{WFS}?request=GetFeature&service=WFS&version=2.0.0&typeNames=wijkenbuurten:wijken&outputFormat=application/json"
           f"&srsName=EPSG:{CRS}&filter={urllib.parse.quote(flt)}")
    g = gpd.read_file(fetch(url, RAW / f"wijken_2024_{gme}.geojson"))
    g = g.set_crs(CRS, allow_override=True)
    g["id"], g["name"] = g.wijkcode, g.wijknaam
    g["resident"] = pd.to_numeric(g.aantalInwoners, errors="coerce").where(lambda v: v > 0, 0).fillna(0).astype(int)
    return g


def build(slug: str) -> None:
    cfg = CITIES[slug]
    _, _, web = dirs(slug)
    a = accidents()
    a = a[a.GME_ID.isin(cfg["gme"])]
    years = sorted(int(y) for y in a.year.unique())
    g = wijken(cfg["gme"][0])
    placed = a.dropna(subset=["X_COORD", "Y_COORD"])
    pts, outside = points_in_areas(placed, "X_COORD", "Y_COORD", CRS, g[["id", "geometry"]], ["id"], 150)
    ids = sorted(g["id"])
    counts = flat_counts(pts, "id", ids, years, USERS, SEVS)
    res = g.set_index("id")["resident"]
    data = {
        "schema": SCHEMA_VERSION, "slug": slug, "years": years, "users": USERS, "severities": SEVS, "values": None, "unit": "collisions",
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": 2024, "when": "1 January 2024 (CBS)"}],
        "traffic": [], "levels": [{"key": "wijk", "label": "Wijken", "file": "areas.geojson", "roads": {},
                                   "areas": {k: {"pop": [int(res.get(k, 0))], "c": counts[k]} for k in ids}}],
        "extras": {},
    }
    write_json(web / "map.json", data)
    write_areas(g, web / "areas.geojson", "id", "name", tolerance=10)
    tot = a.groupby(["year", "road_user"])[SEVS].sum().reset_index()
    total = int(res.sum())
    write_json(web / "summary.json", summarize(slug, tot, years, USERS, total, 2024, ksi=False), pretty=True)
    write_json(web / "meta.json", meta(slug, cfg, years, total, len(g), len(a), len(placed), a), pretty=True)
    print(f"{cfg['name']}: {len(a):,} fatal and injury accidents {years[0]} to {years[-1]}, {len(placed):,} with coordinates, "
          f"{len(pts):,} placed in {len(g)} wijken ({outside:,} outside); fatal by year {a.groupby('year').fatal.sum().to_dict()}; "
          f"residents {total:,}")
    report(web)


def meta(slug, cfg, years, pop, n_areas, n, placed, a) -> dict:
    inj = a.groupby("year").slight.sum()
    return {
        "schema": SCHEMA_VERSION, "slug": slug, "name": cfg["name"], "country": "Netherlands", "country_code": "NL",
        "centre": cfg["centre"], "counts": "collisions", "totals": "collisions",
        "boundary": {"description": f"The municipality of {cfg['name']}, mapped by its CBS wijken (districts)",
                     "source": "CBS, Wijk- en buurtkaart 2024, via PDOK", "url": WFS_PAGE},
        "population": {"value": pop, "year": 2024, "source": "CBS, Kerncijfers wijken en buurten 2024 (residents on 1 January 2024)",
                       "url": WFS_PAGE, "when": "1 January 2024"},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Fatal accident: someone died within 30 days (BRON's 'dodelijk')", "fatal_days": 30,
            "slight": "Injury accident: someone was hurt and nobody died (the public file doesn't separate serious injuries)",
            "reported": "Road accidents registered by the police in BRON, published by Rijkswaterstaat",
            "map": "The map and the totals count accidents, each by its worst outcome, not people",
        },
        "severity_map": {"fatal": "AP3_CODE DOD", "slight": "AP3_CODE LET (damage-only accidents, UMS, are left out)"},
        "user_map": {"Pedestrian": "accidents with a pedestrian among the parties", "Cyclist": "with a bicycle, e-bike or mobility scooter (and no pedestrian)",
                     "Motorcyclist": "with a motorcycle or moped", "Car occupant": "every other accident between motor vehicles, buses and trams included",
                     "Other": "no vehicle or person recorded", "Bus passenger": "not separated"},
        "comparable": {"ksi": None},
        "levels": [{"key": "wijk", "label": "Wijken", "count": n_areas, "boundary": "CBS wijken 2024 (PDOK)"}],
        "match": "Accidents placed in the wijk their coordinates fall in (within 150 m of an edge), from BRON's location keys",
        "sources": [
            {"name": "Rijkswaterstaat, Verkeersongevallen: Bestand geRegistreerde Ongevallen in Nederland (BRON), 2016 to 2025", "url": BRON_PAGE, "licence": "CC0 1.0"},
            {"name": "CBS, Wijk- en buurtkaart 2024 with Kerncijfers wijken en buurten, via PDOK", "url": WFS_PAGE, "licence": "CC BY 4.0"},
        ],
        "attribution": "Rijkswaterstaat (BRON) and CBS (Wijk- en buurtkaart 2024).",
        "caveats": [
            "The map and the totals count accidents, not people: an accident that killed one person and injured two counts once, as fatal. The deaths here are fatal accidents registered by the police; Statistics Netherlands' fuller count of people killed, which adds deaths from other sources, isn't published by municipality.",
            f"The police register injury accidents far less completely than fatal ones, and their registration has changed over time: {cfg['name']}'s injury accidents went from {int(inj.get(years[0], 0)):,} in {years[0]} to {int(inj.get(years[-1], 0)):,} in {years[-1]}.",
            f"BRON names each accident's parties, not who was hurt, so each accident goes to its most vulnerable party: pedestrian, then cyclist, then motorcyclist or moped rider, then car occupant. {n - placed:,} of the {n:,} accidents have no location and are left off the map, but not out of the totals.",
            "District populations are the residents on 1 January 2024, used for every year.",
            "There are no citywide traffic counts on the same basis, so the map has residents only.",
        ],
    }


if __name__ == "__main__":
    for s in sys.argv[1:] or list(CITIES):
        build(s)
