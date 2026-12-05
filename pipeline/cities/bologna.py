"""Bologna from the Comune di Bologna's open data: people killed and injured in road accidents each year (2018 to 2024)
in each of 25 zones, by road user (pedestrians, cyclists, motorcyclists, e-scooter riders and drivers), with the
zones' own boundaries. The six quartieri's residents come from the City's population register; the zones' are shared
out from Eurostat's 2021 Census 1 km grid and scaled to their quartiere's total.

    .venv/bin/python -m pipeline.cities.bologna
"""
from __future__ import annotations

import io
import json
import re

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely

from ..common.export import report, write_areas, write_json
from ..common.fetch import fetch
from ..common.schema import ROOT, SCHEMA_VERSION, USERS, dirs
from ..common.summary import summarize

SLUG, CRS, SEVS = "bologna", 32632, ["fatal", "slight"]
OD = "https://opendata.comune.bologna.it/api/explore/v2.1/catalog/datasets"
ACC = f"{OD}/incidenti_new/exports/geojson"
ACC_PAGE = "https://opendata.comune.bologna.it/explore/dataset/incidenti_new/"
POP = f"{OD}/popolazione-per-quartiere-zona-sesso-eta-cittadinanza-provincia-di-nascita-serie/exports/json"
POP_PAGE = "https://web.archive.org/web/20260715134330/https://opendata.comune.bologna.it/explore/dataset/popolazione-per-quartiere-zona-sesso-eta-cittadinanza-provincia-di-nascita-serie/"
GRID = ROOT / "data" / "raw" / "eu" / "ESTAT_Census_2021_V3.parquet"
GRID_PAGE = "https://ec.europa.eu/eurostat/web/gisco/geodata/population-distribution/population-grids"
# (killed, injured) columns by road user; passengers are what's left of the totals
PARTS = {"Pedestrian": ("n_pedoni_m", "n_pedoni_f"), "Cyclist": ("n_cicl_m", "n_cicl_f"), "Motorcyclist": ("n_motoc_m", "n_motoc_f"),
         "Other": ("n_monop_m", "n_monop_f"), "Car occupant": ("n_autist_m", "n_autist_f")}
slug = lambda s: re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:40]  # noqa: E731


def zones(raw) -> tuple[gpd.GeoDataFrame, pd.DataFrame]:
    g = gpd.read_file(fetch(ACC, raw / "incidenti_new.geojson")).to_crs(CRS)
    g["year"] = pd.to_numeric(g["anno"].astype(str).str[:4], errors="coerce").astype(int)
    for c in [c for cols in PARTS.values() for c in cols] + ["totale_mor", "totale_fer"]:
        g[c] = pd.to_numeric(g[c], errors="coerce").fillna(0)
    rows = []
    for _, r in g.iterrows():
        named = {"fatal": 0.0, "slight": 0.0}
        for user, (m, f) in PARTS.items():
            rows.append({"zone": r["nomezona"], "year": r["year"], "road_user": user, "fatal": r[m], "slight": r[f]})
            named["fatal"] += r[m]
            named["slight"] += r[f]
        rows.append({"zone": r["nomezona"], "year": r["year"], "road_user": "Car occupant",  # passengers and anyone else
                     "fatal": max(r["totale_mor"] - named["fatal"], 0), "slight": max(r["totale_fer"] - named["slight"], 0)})
    people = pd.DataFrame(rows)
    shapes = g.sort_values("year").drop_duplicates("nomezona", keep="last")[["nomezona", "nomequart", "geometry"]]
    shapes = shapes.rename(columns={"nomezona": "name", "nomequart": "quartiere"}).reset_index(drop=True)
    shapes["name"] = shapes["name"].str.title().str.replace(" - ", " – ", regex=False)
    shapes["zone"] = g.sort_values("year").drop_duplicates("nomezona", keep="last")["nomezona"].values
    shapes["id"] = shapes["zone"].map(slug)
    return shapes, people


def residents(shapes: gpd.GeoDataFrame, raw) -> tuple[pd.Series, pd.Series, int]:
    p = pd.read_json(io.BytesIO(fetch(POP, raw / "popolazione.json").read_bytes()))
    year = max(int(c) for c in p.columns if str(c).isdigit())
    quart = p.groupby("quartiere")[str(year)].sum() if str(year) in p.columns else p.groupby("quartiere")[year].sum()
    e = pd.read_parquet(GRID, columns=["GRD_ID", "T", "CNTR_ID"])
    e = e[e["CNTR_ID"].astype(str).str.contains("IT") & (e["T"] > 0)]
    n = e["GRD_ID"].str.extract(r"N(\d+)E(\d+)").astype(float)
    x, y = n[1].values, n[0].values
    cells = gpd.GeoDataFrame({"T": e["T"].values}, geometry=shapely.box(x, y, x + 1000, y + 1000), crs=3035)
    a = shapes.to_crs(3035)
    cells = cells[cells.intersects(a.union_all().envelope)]
    pieces = gpd.overlay(cells, a[["id", "geometry"]], how="intersection")
    est = (pieces["T"] * pieces.area / 1e6).groupby(pieces["id"]).sum()
    z = shapes.set_index("id").assign(est=est).fillna({"est": 0})
    scale = z["quartiere"].map(quart) / z.groupby("quartiere")["est"].transform("sum")
    return (z["est"] * scale).round().astype(int), quart.astype(int), year


def build() -> None:
    raw, _, web = dirs(SLUG)
    raw.mkdir(parents=True, exist_ok=True)
    shapes, people = zones(raw)
    zres, qres, pop_year = residents(shapes, raw)
    years = sorted(int(y) for y in people.year.unique())
    people["id"] = people["zone"].map(slug)
    quarters = shapes.dissolve(by="quartiere").reset_index()
    quarters["id"], quarters["name"] = quarters["quartiere"].map(slug), quarters["quartiere"]
    qmap = dict(zip(shapes["id"], shapes["quartiere"].map(slug)))
    by = people.groupby(["id", "year", "road_user"])[SEVS].sum()
    byq = people.assign(q=people["id"].map(qmap)).groupby(["q", "year", "road_user"])[SEVS].sum()

    def cells(table, key):
        c = []
        for y in years:
            for u in USERS:
                for s in SEVS:
                    c.append(float(table.at[(key, y, u), s]) if (key, y, u) in table.index else 0.0)
        return c

    data = {
        "schema": SCHEMA_VERSION, "slug": SLUG, "years": years, "users": USERS, "severities": SEVS, "values": None,
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": pop_year, "when": f"{pop_year} (Comune di Bologna; zones estimated)"}],
        "traffic": [],
        "levels": [
            {"key": "zona", "label": "Zones", "file": "areas.geojson", "roads": {},
             "areas": {k: {"pop": [int(zres.get(k, 0))], "c": cells(by, k)} for k in shapes["id"]}},
            {"key": "quartiere", "label": "Quartieri", "file": "districts.geojson", "roads": {},
             "areas": {k: {"pop": [int(qres.get(n, 0))], "c": cells(byq, k)} for k, n in zip(quarters["id"], quarters["quartiere"])}},
        ],
        "extras": {},
    }
    write_json(web / "map.json", data)
    write_areas(shapes, web / "areas.geojson", "id", "name", tolerance=10)
    write_areas(quarters, web / "districts.geojson", "id", "name", tolerance=10)
    tot = people.groupby(["year", "road_user"])[SEVS].sum().reset_index()
    total = int(qres.sum())
    write_json(web / "summary.json", summarize(SLUG, tot, years, USERS, total, pop_year, ksi=False), pretty=True)
    write_json(web / "meta.json", meta(years, total, pop_year, len(shapes)), pretty=True)
    print(f"Bologna: {years[0]} to {years[-1]}; killed by year {tot.groupby('year').fatal.sum().astype(int).to_dict()}; injured "
          f"{int(tot.slight.sum()):,}; residents {total:,} ({pop_year}) in {len(quarters)} quartieri and {len(shapes)} zones; "
          f"deaths by road user {tot.groupby('road_user').fatal.sum().astype(int).to_dict()}")
    report(web)


def meta(years, pop, pop_year, nz) -> dict:
    return {
        "schema": SCHEMA_VERSION, "slug": SLUG, "name": "Bologna", "country": "Italy", "country_code": "IT",
        "centre": [44.4949, 11.3426], "counts": "people",
        "boundary": {"description": "The Comune di Bologna, mapped by 25 zones and its six quartieri", "source": "Comune di Bologna, the zones published with the accident data",
                     "url": ACC_PAGE},
        "population": {"value": pop, "year": pop_year, "source": f"Comune di Bologna, residents by quartiere from the population register, {pop_year}", "url": POP_PAGE, "when": str(pop_year)},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Killed in a road accident, as the City's statistics record it", "fatal_days": None,
            "slight": "Injured: everyone hurt but not killed (the tables don't separate serious injuries)",
            "reported": "Road accidents with injuries recorded by the City of Bologna",
        },
        "severity_map": {"fatal": "totale_mor and the *_m columns", "slight": "totale_fer and the *_f columns"},
        "user_map": {"Pedestrian": "pedoni", "Cyclist": "ciclisti", "Motorcyclist": "motociclisti", "Other": "monopattini (e-scooter riders)",
                     "Car occupant": "autisti (drivers) and the rest of the totals (passengers)", "Bus passenger": "not separated"},
        "comparable": {"ksi": None},
        "levels": [{"key": "zona", "label": "Zones", "count": nz, "boundary": "the City's 25 zones, as published with the accident data"},
                   {"key": "quartiere", "label": "Quartieri", "count": 6, "boundary": "the six quartieri, joined from the zones"}],
        "match": "The City's own zone for each accident",
        "sources": [
            {"name": "Comune di Bologna, Incidenti stradali (incidenti_new), 2018 to 2024", "url": ACC_PAGE, "licence": "CC BY 4.0"},
            {"name": "Comune di Bologna, popolazione per quartiere e zona, serie storica", "url": POP_PAGE, "licence": "CC BY 4.0"},
            {"name": "Eurostat, Census 2021 population grid (1 km), version 3, for the zones' shares", "url": GRID_PAGE, "licence": "Free reuse with attribution"},
        ],
        "attribution": "Comune di Bologna (CC BY 4.0); Eurostat (Census 2021 grid).",
        "caveats": [
            "The City's tables count people killed and injured by road user: pedestrians, cyclists, motorcyclists, e-scooter riders and drivers. Passengers are what's left of each zone's totals and count as car occupants.",
            f"The quartieri's residents are the City's own ({pop_year}); the zones' are shared out from Eurostat's 1 km Census grid by area and scaled to add up to their quartiere, so they're estimates.",
            "The tables don't separate serious injuries, so the map has deaths and all injuries.",
            "There are no citywide traffic counts on the same basis, so the map has residents only.",
        ],
    }


if __name__ == "__main__":
    build()
