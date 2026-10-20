"""Ljubljana from the Slovenian police's records of road accidents (one row per person involved, a file a year), by
the City of Ljubljana's četrtne skupnosti (district communities), with residents shared out from Eurostat's 2021
Census population grid (1 km cells), since no open table gives the districts' residents.

OpenStreetMap maps 14 of the 17 četrtne skupnosti; the other three (Črnuče, Šmarna gora and Sostro, on the city's
northern and eastern edges) are taken together as the rest of the municipality.

    .venv/bin/python -m pipeline.cities.ljubljana
"""
from __future__ import annotations

import re
import zipfile

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely

from ..common.export import flat_counts, report, write_areas, write_json
from ..common.fetch import fetch
from ..common.geo import points_in_areas
from ..common.germany import _rings, overpass
from ..common.schema import ROOT, SCHEMA_VERSION, SEVERITIES, USERS, dirs
from ..common.summary import summarize

SLUG, CRS, START, LAST = "ljubljana", 3794, 2015, 2025  # D96/TM; the latest full year
PN = "https://www.policija.si/baza/pn{year}.zip"
PN_PAGE = "https://www.policija.si/o-slovenski-policiji/statistika/prometna-varnost"
GRID = ROOT / "data" / "raw" / "eu" / "ESTAT_Census_2021_V3.parquet"
GRID_PAGE = "https://ec.europa.eu/eurostat/web/gisco/geodata/population-distribution/population-grids"
REST = "Črnuče, Šmarna gora and Sostro"
HURT = {"SMRT": "fatal", "HUDA TELESNA POŠKODBA": "serious", "LAŽJA TELESNA POŠKODBA": "slight"}
USER = {"PEŠEC": "Pedestrian", "KOLESAR": "Cyclist", "VOZNIK KOLESA S POMOŽNIM ELEKTRIČNIM MOTORJEM": "Cyclist",
        "VOZNIK MOTORNEGA KOLESA": "Motorcyclist", "VOZNIK MOPEDA": "Motorcyclist", "VOZNIK MOPEDA DO 25 KM/H": "Motorcyclist",
        "VOZNIK TRIKOLESA": "Motorcyclist", "VOZNIK LAHKEGA ŠTIRIKOLESA": "Motorcyclist", "VOZNIK ŠTIRIKOLESA": "Motorcyclist",
        "VOZNIK LAHKEGA MOTORNEGA VOZILA": "Other", "VOZNIK AVTOBUSA": "Bus passenger", "OSTALO": "Other"}  # the rest: car occupant


def people(raw) -> pd.DataFrame:
    parts = []
    for year in range(START, LAST + 1):
        z = fetch(PN.format(year=year), raw / f"pn{year}.zip")
        if not zipfile.is_zipfile(z):  # the server answers a missing year with a web page
            z.unlink()
            raise SystemExit(f"pn{year}.zip isn't published yet: lower LAST")
        with zipfile.ZipFile(z) as f:
            d = pd.read_csv(f.open(f.namelist()[0]), sep=";", encoding="cp1250", low_memory=False, dtype=str)
        d = d[d["UpravnaEnotaStoritve"].str.strip() == "LJUBLJANA"].assign(year=year)
        parts.append(d)
    p = pd.concat(parts, ignore_index=True)
    sev = p["PoskodbaUdelezenca"].str.strip().map(HURT)
    for s in SEVERITIES:
        p[s] = (sev == s).astype(int)
    p = p[sev.notna()].copy()
    p["road_user"] = p["VrstaUdelezenca"].str.strip().map(USER).fillna("Car occupant")
    p["x"] = pd.to_numeric(p["GeoKoordinataY"], errors="coerce").replace(0, np.nan)  # the file's Y is easting
    p["y"] = pd.to_numeric(p["GeoKoordinataX"], errors="coerce").replace(0, np.nan)
    return p


def areas(raw) -> gpd.GeoDataFrame:
    q = ('[out:json][timeout:180];area["name"="Ljubljana"]["boundary"="administrative"]["admin_level"="8"]->.a;'
         '(relation(area.a)["boundary"="place"]["name"~"^Četrtna skupnost"];relation["name"="Ljubljana"]["boundary"="administrative"]["admin_level"="8"];);out geom;')
    rows, city = [], None
    for e in overpass(q, raw / "osm_cs.json").get("elements", []):
        if e.get("type") != "relation":
            continue
        members = [{**m, "role": m.get("role") or "outer"} for m in e.get("members", []) if m.get("type") == "way"]  # some ways lack a role
        shell, hole = _rings(members, "outer"), _rings(members, "inner")
        geom = shell.difference(hole) if hole is not None and not hole.is_empty else shell
        if e["tags"].get("admin_level") == "8":
            city = geom
        else:
            rows.append({"name": e["tags"]["name"].replace("Četrtna skupnost ", ""), "geometry": geom})
    g = gpd.GeoDataFrame(rows, geometry="geometry", crs=4326).to_crs(CRS)
    c = gpd.GeoSeries([city], crs=4326).to_crs(CRS).iloc[0].buffer(0)
    g["geometry"] = g.geometry.buffer(0).intersection(c)
    rest = c.difference(g.union_all())
    g = pd.concat([g, gpd.GeoDataFrame([{"name": REST, "geometry": rest}], crs=CRS)], ignore_index=True)
    g["id"] = [re.sub(r"[^a-z]", "", n.lower().replace("č", "c").replace("š", "s").replace("ž", "z"))[:20] for n in g["name"]]
    return g, c


def residents(g: gpd.GeoDataFrame) -> pd.Series:
    """Census 2021 residents from Eurostat's 1 km grid, each cell shared out by the share of it inside each area."""
    e = pd.read_parquet(GRID, columns=["GRD_ID", "T", "CNTR_ID"])
    e = e[e["CNTR_ID"].astype(str).str.contains("SI") & (e["T"] > 0)]
    n = e["GRD_ID"].str.extract(r"N(\d+)E(\d+)").astype(float)
    x, y = n[1].values, n[0].values  # each cell's south-west corner
    cells = gpd.GeoDataFrame({"T": e["T"].values}, geometry=shapely.box(x, y, x + 1000, y + 1000), crs=3035)
    a = g.to_crs(3035)
    pieces = gpd.overlay(cells.assign(cell=range(len(cells))), a[["id", "geometry"]], how="intersection")
    pieces["share"] = pieces.area / 1e6
    return (pieces["T"] * pieces["share"]).groupby(pieces["id"]).sum().round().astype(int)


def build() -> None:
    raw, _, web = dirs(SLUG)
    raw.mkdir(parents=True, exist_ok=True)
    p = people(raw)
    g, city = areas(raw)
    res = residents(g)
    g["resident"] = g["id"].map(res).fillna(0).astype(int)
    located = p.dropna(subset=["x", "y"])
    pts, outside = points_in_areas(located, "x", "y", CRS, g[["id", "geometry"]], ["id"], 100)
    years = sorted(int(y) for y in pts.year.unique())
    ids = list(g["id"])
    counts = flat_counts(pts, "id", ids, years, USERS, SEVERITIES)
    data = {
        "schema": SCHEMA_VERSION, "slug": SLUG, "years": years, "users": USERS, "severities": SEVERITIES, "values": None,
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": 2021, "when": "2021 Census (Eurostat's 1 km grid)"}],
        "traffic": [], "levels": [{"key": "cs", "label": "Četrtne skupnosti", "file": "areas.geojson", "roads": {},
                                   "areas": {k: {"pop": [int(g.set_index("id").at[k, "resident"])], "c": counts[k]} for k in ids}}],
        "extras": {},
    }
    write_json(web / "map.json", data)
    write_areas(g, web / "areas.geojson", "id", "name", tolerance=10)
    tot = pts.groupby(["year", "road_user"])[SEVERITIES].sum().reset_index()
    total = int(g["resident"].sum())
    write_json(web / "summary.json", summarize(SLUG, tot, years, USERS, total, 2021, ksi=True), pretty=True)
    write_json(web / "meta.json", meta(years, total, len(g), int(p["year"].isin(years).sum()), len(pts)), pretty=True)
    print(f"Ljubljana: {len(pts):,} people killed or injured {years[0]} to {years[-1]} placed in {len(g)} areas ({outside:,} of the "
          f"administrative unit's located casualties outside the city); killed by year {pts.groupby('year').fatal.sum().to_dict()}; "
          f"residents {total:,}; areas {dict(zip(g['name'], g['resident']))}")
    report(web)


def meta(years, pop, n_areas, n_unit, n_city) -> dict:
    return {
        "schema": SCHEMA_VERSION, "slug": SLUG, "name": "Ljubljana", "country": "Slovenia", "country_code": "SI",
        "centre": [46.0569, 14.5058], "counts": "people",
        "boundary": {"description": "The City Municipality of Ljubljana (Mestna občina Ljubljana), mapped by its četrtne skupnosti",
                     "source": "OpenStreetMap's municipal boundary and district communities", "url": "https://www.openstreetmap.org/copyright"},
        "population": {"value": pop, "year": 2021, "source": "Eurostat, 2021 Census population grid (1 km), shared out over the city's areas",
                       "url": GRID_PAGE, "when": "1 January 2021"},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Killed in the accident, as the police record it", "fatal_days": None,
            "serious": "Seriously injured (huda telesna poškodba)", "slight": "Slightly injured (lažja telesna poškodba)",
            "reported": "Road accidents recorded by the Slovenian police",
        },
        "severity_map": {"fatal": "PoskodbaUdelezenca SMRT", "serious": "HUDA TELESNA POŠKODBA", "slight": "LAŽJA TELESNA POŠKODBA"},
        "user_map": {"Pedestrian": "PEŠEC", "Cyclist": "KOLESAR and e-bike riders", "Motorcyclist": "motorcycle, moped and quadricycle riders",
                     "Bus passenger": "bus drivers (passengers aren't told apart by vehicle)", "Car occupant": "car, van and lorry drivers and every passenger",
                     "Other": "light electric vehicles such as e-scooters, and others"},
        "comparable": {"ksi": None},
        "levels": [{"key": "cs", "label": "Četrtne skupnosti", "count": n_areas, "boundary": f"14 četrtne skupnosti from OpenStreetMap, and {REST} together as the rest of the city"}],
        "match": "Each person placed at their accident's coordinates, in the area they fall in (within 100 m of an edge)",
        "sources": [
            {"name": "Policija (Slovenian police), road accident data, one file a year (pn<year>.zip)", "url": PN_PAGE, "licence": "Public information, free reuse with attribution"},
            {"name": "Eurostat, Census 2021 population grid (1 km), version 3", "url": GRID_PAGE, "licence": "Free reuse with attribution (© EuroGeographics for the administrative boundaries)"},
            {"name": "OpenStreetMap, municipal boundary and district communities via the Overpass API", "url": "https://www.openstreetmap.org/copyright", "licence": "Open Database License 1.0"},
        ],
        "attribution": "Policija (Republic of Slovenia); Eurostat (Census 2021 grid); © OpenStreetMap contributors.",
        "caveats": [
            f"The police files are for the Ljubljana administrative unit, which is wider than the city; only the {n_city:,} people whose accident's coordinates fall inside the City Municipality of Ljubljana are counted, out of {n_unit:,} in the unit.",
            f"No open table gives the četrtne skupnosti residents, so they're shared out from Eurostat's 1 km Census grid by area, and three of the seventeen ({REST}) aren't mapped separately in OpenStreetMap, so they're one area here.",
            "Passengers aren't told apart by vehicle in the files, so every passenger counts as a car occupant.",
            "There are no citywide traffic counts on the same basis, so the map has residents only.",
        ],
    }


if __name__ == "__main__":
    build()
