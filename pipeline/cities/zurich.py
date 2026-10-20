"""Zurich from the Federal Roads Office's (ASTRA) accident locations, cut to the City of Zurich, by
statistical Quartier and Stadtkreis, with residents from Statistik Stadt Zürich, and the people killed and injured each
year from the Kantonspolizei's Verkehrsunfallstatistik (VUSTA), whose table by Gemeinde has the City's own row.

    .venv/bin/python -m pipeline.cities.zurich
"""
from __future__ import annotations

import geopandas as gpd
import pandas as pd

from ..common.export import flat_counts, report, write_areas, write_json
from ..common.fetch import fetch
from ..common.geo import points_in_areas
from ..common.schema import SCHEMA_VERSION, SEVERITIES, USERS, dirs
from ..common.summary import summarize
from ..common.switzerland import ASTRA_PAGE, accidents
from .cologne import totals

SLUG = "zurich"
POP = "https://data.stadt-zuerich.ch/dataset/bev_bestand_jahr_quartier_od3240/download/BEV324OD3240.csv"
POP_PAGE = "https://data.stadt-zuerich.ch/dataset/bev_bestand_jahr_quartier_od3240"
WFS = ("https://www.ogd.stadt-zuerich.ch/wfs/geoportal/Statistische_Quartiere?service=WFS&version=1.1.0&request=GetFeature"
       "&typename=adm_statistische_quartiere_map&outputFormat=GeoJSON")
WFS_PAGE = "https://data.stadt-zuerich.ch/dataset/geo_statistische_quartiere"
VUSTA_PAGE = "https://www.zh.ch/de/sicherheit-justiz/sicher-unterwegs/verkehrsunfallstatistiken.html"
VUSTA = "https://www.zh.ch/content/dam/zhweb/bilder-dokumente/themen/sicherheit-justiz/sicher-unterwegs/vusta/{}/vusta{}.pdf"
# The row "Zürich" in each VUSTA's table "Unfälle und Verunfallte nach Unfallfolgen und Gemeinde": people killed,
# seriously injured (life-threatening plus other serious injuries) and slightly injured in the City of Zurich.
OFFICIAL = {2021: (5, 176, 1208), 2022: (8, 161, 1464), 2023: (4, 179, 1310), 2024: (10, 166, 1186), 2025: (5, 200, 1304)}
START, LAST, CRS = 2021, 2025, 2056
FILES = ["areas.geojson", "districts.geojson"]


def build() -> None:
    raw, _, web = dirs(SLUG)
    a = accidents(261)  # the City of Zurich's BFS number
    years = [y for y in range(START, LAST + 1) if y in OFFICIAL and (a.year == y).any()]
    a = a[a.year.isin(years)]
    q = gpd.read_file(fetch(WFS, raw / "quartiere.geojson")).to_crs(CRS)
    q["geometry"] = q.geometry.make_valid().buffer(0)  # a few rings cross themselves
    q["id"] = q["qnr"].astype(int).astype(str)
    q["name"] = q["qname"]
    q["parent"] = q["knr"].astype(int).astype(str)
    k = q.dissolve(by="parent", as_index=False)[["parent", "geometry"]].rename(columns={"parent": "id"})
    k["name"] = "Kreis " + k["id"]
    pop = pd.read_csv(fetch(POP, raw / "BEV324OD3240.csv"))
    last = int(pop["StichtagDatJahr"].max())
    res = pop[pop["StichtagDatJahr"] == last].assign(id=lambda d: d["QuarSort"].astype(int).astype(str)).groupby("id")["AnzBestWir"].sum()
    q["resident"] = q["id"].map(res).fillna(0).astype(int)
    k["resident"] = k["id"].map(q.groupby("parent")["resident"].sum()).fillna(0).astype(int)
    p, outside = points_in_areas(a, "E", "N", CRS, q[["id", "geometry"]], ["id"], 100)
    p["pid"] = p["id"].map(q.set_index("id")["parent"])
    levels = []
    for g, key, label, col, file in ((q, "quartier", "Quartiere", "id", FILES[0]), (k, "kreis", "Stadtkreise", "pid", FILES[1])):
        ids = sorted(g["id"], key=int)
        counts = flat_counts(p, col, ids, years, USERS, SEVERITIES)
        r = g.set_index("id")["resident"]
        levels.append({"key": key, "label": label, "file": file, "roads": {},
                       "areas": {i: {"pop": [int(r.get(i, 0))], "c": counts[i]} for i in ids}})
    data = {
        "schema": SCHEMA_VERSION, "slug": SLUG, "years": years, "users": USERS, "severities": SEVERITIES, "values": None, "unit": "collisions",
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": last, "when": f"end of {last} (Statistik Stadt Zürich)"}],
        "traffic": [], "levels": levels, "extras": {},
    }
    write_json(web / "map.json", data)
    write_areas(q, web / FILES[0], "id", "name", parent_col="parent", tolerance=8)
    write_areas(k, web / FILES[1], "id", "name", tolerance=12)
    off = {y: dict(zip(SEVERITIES, OFFICIAL[y])) for y in years}
    tot = totals(off, a, years)
    total = int(q["resident"].sum())
    write_json(web / "summary.json", summarize(SLUG, tot, years, USERS, total, last, ksi=True), pretty=True)
    write_json(web / "meta.json", meta(years, total, last, len(q), len(k)), pretty=True)
    print(f"Zurich: {len(a):,} injury accidents {years[0]} to {years[-1]}, {len(p):,} placed in {len(q)} Quartiere ({outside:,} outside); "
          f"users {a.groupby('road_user').size().to_dict()}; official killed { {y: OFFICIAL[y][0] for y in years} }; residents {total:,} (end of {last})")
    report(web)


def meta(years, pop, last, nq, nk) -> dict:
    return {
        "schema": SCHEMA_VERSION, "slug": SLUG, "name": "Zurich", "country": "Switzerland", "country_code": "CH",
        "centre": [47.3769, 8.5417], "counts": "collisions",
        "boundary": {"description": "The City of Zurich, mapped by its statistical Quartiere and Stadtkreise",
                     "source": "City of Zurich, statistical Quartiere (Geoportal)", "url": WFS_PAGE},
        "population": {"value": pop, "year": last, "source": f"Statistik Stadt Zürich, population by Stadtquartier (BEV324OD3240), end of {last}",
                       "url": POP_PAGE, "when": f"31 December {last}"},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Died within 30 days of the accident", "fatal_days": 30,
            "serious": "Seriously injured, as the police recorded it (life-threatening and other serious injuries)",
            "slight": "Slightly injured: all other injuries",
            "reported": "Accidents with personal injury registered by the police",
            "map": "The map counts accidents, each by its worst injury; the city's totals count people",
        },
        "severity_map": {"fatal": "AccidentSeverityCategory as1 (map); Getötete (totals)", "serious": "as2 (map); Schwerverletzte (totals)",
                         "slight": "as3 (map); Leichtverletzte (totals)"},
        "user_map": {"Pedestrian": "accidents involving a pedestrian", "Cyclist": "involving a bicycle or e-bike (and no pedestrian)",
                     "Motorcyclist": "involving a motorcycle (and no pedestrian or bicycle)",
                     "Car occupant": "every other accident: cars, goods vehicles, buses, trams and the rest",
                     "Bus passenger": "not separated", "Other": "not separated"},
        "comparable": {"ksi": None},
        "levels": [{"key": "quartier", "label": "Quartiere", "count": nq, "boundary": f"Zurich's {nq} statistical Quartiere"},
                   {"key": "kreis", "label": "Stadtkreise", "count": nk, "boundary": f"Zurich's {nk} Stadtkreise (made of whole Quartiere)"}],
        "match": "Accidents placed in the Quartier their coordinates fall in (within 100 m of an edge)",
        "sources": [
            {"name": "Federal Roads Office (ASTRA), road traffic accident locations with personal injury since 2011", "url": ASTRA_PAGE,
             "licence": "Open use with attribution (opendata.swiss)"},
            {"name": f"Kantonspolizei Zürich, Verkehrsunfallstatistik (VUSTA) {years[0]} to {years[-1]}: accidents and casualties by Gemeinde", "url": VUSTA_PAGE,
             "licence": "Free use with attribution (Kanton Zürich)"},
            {"name": "Statistik Stadt Zürich, population by Stadtquartier since 1970", "url": POP_PAGE, "licence": "Creative Commons CC0"},
            {"name": "City of Zurich, statistical Quartiere", "url": WFS_PAGE, "licence": "Creative Commons CC0"},
        ],
        "attribution": "City of Zurich (Dienstabteilung Verkehr, Statistik Stadt Zürich, Geomatik + Vermessung), Kantonspolizei Zürich and the Federal Roads Office (ASTRA).",
        "caveats": [
            "The map counts accidents, each by its worst injury, not people: an accident that killed one person and seriously injured two counts once, as fatal.",
            "The accident records say whether a pedestrian, bicycle or motorcycle was involved, not who was hurt, so each accident goes to its most vulnerable party: pedestrian, then cyclist, then motorcyclist; all others count as car occupants.",
            "The city's yearly totals are the Kantonspolizei's figures for the City of Zurich, shared out by road user in the proportions of the mapped accidents.",
            f"Quartier populations are the residents at the end of {last}, used for every year.",
            "There are no citywide traffic counts on the same basis, so the map has residents only.",
        ],
    }


if __name__ == "__main__":
    build()
