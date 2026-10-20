"""Barcelona from the Guàrdia Urbana's records of people involved in accidents, by neighbourhood (barri), with
residents from the municipal register (Padró). The Guàrdia Urbana counts a death only within 24 hours.

    .venv/bin/python -m pipeline.cities.barcelona
"""
from __future__ import annotations

import io
import re

import geopandas as gpd
import pandas as pd
from shapely import wkt

from ..common.export import flat_counts, report, write_areas, write_json
from ..common.fetch import fetch, get_json
from ..common.schema import SCHEMA_VERSION, SEVERITIES, USERS, dirs
from ..common.summary import summarize

SLUG = "barcelona"
CKAN = "https://opendata-ajuntament.barcelona.cat/data/api/3/action/package_show"
START = 2010


def resources(pid: str) -> list[dict]:
    return get_json(CKAN, {"id": pid})["result"]["resources"]


def read(path) -> pd.DataFrame:
    for enc in ("utf-8", "latin-1"):
        try:
            df = pd.read_csv(path, dtype=str, encoding=enc, sep=None, engine="python")
            df.columns = [re.sub(r"\W+", "_", c.strip().lower()) for c in df.columns]
            return df
        except UnicodeDecodeError:
            continue
    raise RuntimeError(f"can't read {path}")


def col(df: pd.DataFrame, *pats: str) -> str | None:
    return next((c for p in pats for c in df.columns if re.search(p, c)), None)


def people(raw) -> pd.DataFrame:
    rows = []
    for r in resources("accidents-persones-gu-bcn"):
        m = re.match(r"(\d{4})_", r["name"])
        if not m or r["format"].upper() != "CSV" or int(m.group(1)) < START:
            continue
        y = int(m.group(1))
        df = read(fetch(r["url"], raw / f"persones_{y}.csv"))
        c = {"barri": col(df, r"^codi_barri"), "type": col(df, r"tipus_persona"), "victim": col(df, r"victimitzacio"),
             "vehicle": col(df, r"tipus_vehicle")}
        if None in c.values():
            print(f"  {y}: missing {[k for k, v in c.items() if v is None]}, skipped")
            continue
        rows.append(df[list(c.values())].set_axis(list(c), axis=1).assign(year=y))
    return pd.concat(rows, ignore_index=True)


def road_user(p: pd.DataFrame) -> pd.Series:
    t, v = p["type"].fillna("").str.lower(), p["vehicle"].fillna("").str.lower()
    out = pd.Series("Car occupant", index=p.index)
    out[v.str.contains("cami|tractor|grua|maquinària|maquinaria|patinet|vmp|altres|tren|tramvia")] = "Other"
    out[v.str.contains("autob|autocar|microb")] = "Bus passenger"
    out[v.str.contains("moto|ciclomotor|tricicle|quadricicle >|quad")] = "Motorcyclist"
    out[v.str.contains("bicicleta|bicicle")] = "Cyclist"
    out[t.str.contains("vianant")] = "Pedestrian"
    return out


def main() -> None:
    raw, _, web = dirs(SLUG)
    bf = raw / "barris.geojson"
    if not bf.exists():
        r = next(x for x in resources("20170706-districtes-barris") if "barris" in x["name"].lower() and x["format"].upper() == "CSV")
        b = read(fetch(r["url"], raw / "barris.csv"))
        g = gpd.GeoDataFrame(b, geometry=b[col(b, r"geometria_etrs89|^geometria")].map(wkt.loads), crs=25831)
        g.to_crs(4326).to_file(bf, driver="GeoJSON")
    barris = gpd.read_file(bf).to_crs(25831)
    barris["id"] = barris[col(barris, r"^barri$|codi_barri")].astype(int).astype(str)
    barris["name"] = barris[col(barris, r"^nom$|nom_barri")]
    barris["p"] = barris[col(barris, r"nom_districte")] if col(barris, r"nom_districte") else None

    pads = [(int(re.match(r"(\d{4})", r["name"]).group(1)), r) for r in resources("pad_mdbas")
            if re.match(r"\d{4}_pad_mdbas", r["name"]) and r["format"].upper() == "CSV"]
    pyear, pr = max(pads, key=lambda x: x[0])
    pad = read(fetch(pr["url"], raw / f"pad_{pyear}.csv"))
    pop = pad.groupby(pad[col(pad, r"codi_barri")].astype(int).astype(str))[col(pad, r"^valor|^nombre")].apply(
        lambda s: pd.to_numeric(s, errors="coerce").sum())

    p = people(raw)
    v = p["victim"].fillna("").str.lower()
    p["fatal"], p["serious"] = v.str.contains("mort").astype(float), v.str.contains("greu").astype(float)
    p["slight"] = v.str.contains("lleu").astype(float)
    p = p[p[["fatal", "serious", "slight"]].sum(axis=1) > 0].copy()
    p["road_user"] = road_user(p)
    p["id"] = pd.to_numeric(p["barri"], errors="coerce").astype("Int64").astype(str)
    known = p["id"].isin(set(barris["id"]))
    last = int(p["year"].max())
    years = list(range(int(p["year"].min()), last + 1))
    codes = list(barris["id"])
    counts = flat_counts(p[known], "id", codes, years, USERS, SEVERITIES)
    data = {
        "schema": SCHEMA_VERSION, "slug": SLUG, "years": years, "users": USERS, "severities": SEVERITIES, "values": None,
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": pyear, "when": f"municipal register, 1 January {pyear}"}],
        "traffic": [],
        "levels": [{"key": "barris", "label": "Neighbourhoods", "file": "areas.geojson", "roads": {},
                    "areas": {k: {"pop": [int(pop.get(k, 0))], "c": counts[k]} for k in codes}}],
        "extras": {},
    }
    write_json(web / "map.json", data)
    write_areas(barris, web / "areas.geojson", "id", "name", "p" if barris["p"].notna().all() else None, tolerance=10)
    total = int(pop.sum())
    write_json(web / "summary.json", summarize(SLUG, p, years, USERS, total, pyear, ksi=True), pretty=True)
    write_json(web / "meta.json", meta(years, len(codes), total, pyear), pretty=True)
    print(f"Barcelona: {len(p):,} people hurt, {known.mean() * 100:.1f}% with a known neighbourhood, {years[0]} to {years[-1]}; "
          f"killed {int(p['fatal'].sum())}, serious {int(p['serious'].sum())}, slight {int(p['slight'].sum())}; "
          f"deaths by user {p.groupby('road_user')['fatal'].sum().astype(int).to_dict()}; residents {total:,} ({pyear})")
    report(web)


def meta(years: list[int], n: int, pop: int, pyear: int) -> dict:
    return {
        "schema": SCHEMA_VERSION, "slug": SLUG, "name": "Barcelona", "country": "Spain", "country_code": "ES", "nation": "Catalonia",
        "centre": [41.3874, 2.1686],
        "boundary": {"description": "The municipality of Barcelona: its 10 districts and 73 neighbourhoods",
                     "source": "Ajuntament de Barcelona, Open Data BCN: districts and neighbourhoods", "url": "https://opendata-ajuntament.barcelona.cat/"},
        "population": {"value": pop, "year": pyear, "source": f"Ajuntament de Barcelona, municipal register (Padró), 1 January {pyear}",
                       "url": "https://opendata-ajuntament.barcelona.cat/data/en/dataset/pad_mdbas"},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Died within 24 hours of the accident, as the Guàrdia Urbana records it: later deaths aren't counted, so deaths are lower than under the 30-day standard",
            "fatal_days": 1,
            "serious": "Seriously injured: in hospital for more than 24 hours", "slight": "Slightly injured, with or without treatment",
            "reported": "Accidents in Barcelona handled by the Guàrdia Urbana (the city police)",
        },
        "severity_map": {"fatal": "Mort (dins 24h)", "serious": "Ferit greu", "slight": "Ferit lleu"},
        "user_map": {"Pedestrian": "Vianant", "Cyclist": "riders of bicycles", "Motorcyclist": "riders and passengers of motorcycles and mopeds",
                     "Car occupant": "occupants of cars, vans and taxis", "Bus passenger": "occupants of buses and coaches",
                     "Other": "occupants of goods vehicles, e-scooters and everything else"},
        "comparable": {"ksi": None},
        "levels": [{"key": "barris", "label": "Neighbourhoods", "count": n, "boundary": "Barcelona's 73 neighbourhoods (barris)"}],
        "match": "People placed in the neighbourhood the Guàrdia Urbana recorded for the accident",
        "sources": [
            {"name": "Ajuntament de Barcelona, People involved in accidents managed by the Guàrdia Urbana", "url": "https://opendata-ajuntament.barcelona.cat/data/en/dataset/accidents-persones-gu-bcn",
             "licence": "Creative Commons Attribution 4.0"},
            {"name": "Ajuntament de Barcelona, districts and neighbourhoods, and the municipal register (Padró)", "url": "https://opendata-ajuntament.barcelona.cat/",
             "licence": "Creative Commons Attribution 4.0"},
        ],
        "attribution": "Ajuntament de Barcelona, Open Data BCN (CC BY 4.0).",
        "caveats": [
            "The Guàrdia Urbana counts a death only within 24 hours of the accident, so Barcelona's deaths are lower than a 30-day count would be.",
            "There are no citywide traffic counts on the same basis, so the map has residents only.",
        ],
    }


if __name__ == "__main__":
    main()
