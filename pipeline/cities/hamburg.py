"""Hamburg from the statistical offices' accident atlas (Unfallatlas), by its 99 Stadtteile, with registered residents
and boundaries from the city's open data (api.hamburg.de, regionalstatistische Daten der Stadtteile).

As for Berlin, the map counts accidents, each by its worst injury and given to its most vulnerable party. The city's
totals of people come from Statistikamt Nord's annual report "Straßenverkehrsunfälle in Hamburg 2023"
(H I 1 - j 23 HH, table "Straßenverkehrsunfälle und Verunglückte in Hamburg 2018 - 2023", inside plus outside
built-up areas), transcribed below, with 2024 and 2025 from the January-to-December sums in Table 1 of
the monthly report for December 2025 (H I 1 - m 12/25 HH). That table has people killed and injured but doesn't split off the seriously
injured, so their yearly numbers are the atlas's accidents with a serious injury, scaled to the report's 701 seriously
injured people in 2023.

    .venv/bin/python -m pipeline.cities.hamburg
"""
from __future__ import annotations

import io
import json
import zipfile

import geopandas as gpd
import pandas as pd
import requests

from ..common.export import flat_counts, report, write_areas, write_json
from ..common.fetch import UA
from ..common.geo import points_in_areas
from ..common.schema import SCHEMA_VERSION, SEVERITIES, USERS, dirs
from ..common.summary import summarize
from .berlin import ATLAS, frame

SLUG, CRS, START, LAST, LAND = "hamburg", 25832, 2018, 2025, "2"
STADTTEILE = "https://api.hamburg.de/datasets/v1/regionalstatistische_daten_stadtteile/collections/regionalstatistische_daten_stadtteile/items"
REPORT = "https://www.statistischebibliothek.de/mir/servlets/MCRFileNodeServlet/HHHeft_derivate_00007959/H_I_1_j_2023_HH.pdf"
MONTHLY = "https://www.statistik-nord.de/fileadmin/Dokumente/H_I_1-m2512_HH.pdf"
POP_REPORT = "https://www.statistischebibliothek.de/mir/servlets/MCRFileNodeServlet/HHHeft_derivate_00008400/A_I_1_j_2024_Zensus2022_HH.pdf"
# killed and injured, inside plus outside built-up areas (H I 1 - j 23 HH; 2024 and 2025 from H I 1 - m 12/25 HH, Table 1)
OFFICIAL = {2018: (26 + 3, 9194 + 497), 2019: (26 + 2, 8685 + 583), 2020: (14 + 1, 7527 + 367), 2021: (17 + 3, 7791 + 336),
            2022: (19 + 5, 8889 + 432), 2023: (23 + 5, 8858 + 445),
            2024: (39, 8902), 2025: (21, 8882)}
SERIOUS_2023 = 701  # seriously injured people in 2023 (same report, table of casualties by age)
POPULATION = (1_862_565, 2024)  # official population, 31 December 2024, Census 2022 basis (A I 1 - j 24 HH)


def accidents(raw) -> pd.DataFrame:
    path = raw / "unfallorte_hamburg.csv"
    if not path.exists():
        frames = []
        for y in range(START, LAST + 1):
            r = requests.get(ATLAS.format(y=y), headers=UA, timeout=600)
            r.raise_for_status()
            z = zipfile.ZipFile(io.BytesIO(r.content))
            member = max((i for i in z.infolist() if i.filename.lower().endswith((".csv", ".txt"))), key=lambda i: i.file_size)
            data = z.read(member.filename)
            try:
                d = pd.read_csv(io.BytesIO(data), sep=";", dtype=str, encoding="utf-8-sig")
            except UnicodeDecodeError:
                d = pd.read_csv(io.BytesIO(data), sep=";", dtype=str, encoding="latin-1")
            d.columns = [c.strip() for c in d.columns]
            frames.append(d[d["ULAND"].str.strip().str.lstrip("0") == LAND])
        pd.concat(frames).to_csv(path, index=False)
    return frame(pd.read_csv(path, dtype=str), START, LAST)


def areas(raw) -> gpd.GeoDataFrame:
    f = raw / "stadtteile_2024.json"
    if not f.exists():
        r = requests.get(STADTTEILE, params={"f": "json", "limit": 2000, "jahr": 2024}, headers=UA, timeout=300)
        r.raise_for_status()
        f.write_bytes(r.content)
    z = gpd.GeoDataFrame.from_features(json.loads(f.read_text())["features"], crs=4326).to_crs(CRS)
    z["id"], z["name"], z["parent"] = z["stadtteil_nr"].astype(str), z["stadtteil"], z["bezirk"]
    z["resident"] = pd.to_numeric(z["bev_insgesamt"], errors="coerce").fillna(0)
    return z


def build() -> None:
    raw, _, web = dirs(SLUG)
    z = areas(raw)
    codes = list(z["id"])
    res = z.set_index("id")["resident"]
    a = accidents(raw)
    years = list(range(START, LAST + 1))
    p, outside = points_in_areas(a.dropna(subset=["lat", "lon"]), "lon", "lat", 4326, z, ["id"], 100)
    counts = flat_counts(p, "id", codes, years, USERS, SEVERITIES)
    data = {
        "schema": SCHEMA_VERSION, "slug": SLUG, "years": years, "users": USERS, "severities": SEVERITIES, "values": None, "unit": "collisions",
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": 2024, "when": "registered residents, 31 December 2024"}],
        "traffic": [],
        "levels": [{"key": "stadtteile", "label": "Stadtteile", "file": "areas.geojson", "roads": {},
                    "areas": {k: {"pop": [int(res.get(k, 0))], "c": counts[k]} for k in codes}}],
        "extras": {},
    }
    write_json(web / "map.json", data)
    write_areas(z, web / "areas.geojson", "id", "name", parent_col="parent", tolerance=10)
    # people: the report's yearly totals, with seriously injured scaled from the atlas, shared among road users in the
    # atlas's proportions by severity
    sh = a.groupby(["year", "road_user"])[["fatal", "serious", "slight"]].sum()
    scale = SERIOUS_2023 / sh.loc[2023, "serious"].sum()
    rows = []
    for y, (k, i) in OFFICIAL.items():
        part = sh.loc[y]
        s = part["serious"].sum() * scale
        for u in part.index:
            rows.append({"year": y, "road_user": u, **{sev: tot * part.at[u, sev] / max(part[sev].sum(), 1)
                                                       for sev, tot in (("fatal", k), ("serious", s), ("slight", i - s))}})
    off = pd.DataFrame(rows)
    write_json(web / "summary.json", summarize(SLUG, off, years, USERS, POPULATION[0], POPULATION[1], ksi=True), pretty=True)
    write_json(web / "meta.json", meta(years, len(codes), int(res.sum())), pretty=True)
    print(f"Hamburg: {len(a):,} injury accidents {years[0]} to {years[-1]}, {len(p):,} placed in {len(codes)} Stadtteile ({outside:,} outside); "
          f"fatal {int(a.fatal.sum())}, serious {int(a.serious.sum())}; official deaths {sum(v[0] for v in OFFICIAL.values())}; "
          f"serious scale {scale:.3f}; registered residents {int(res.sum()):,}")
    report(web)


def meta(years: list[int], n: int, registered: int) -> dict:
    return {
        "schema": SCHEMA_VERSION, "slug": SLUG, "name": "Hamburg", "country": "Germany", "country_code": "DE", "nation": None,
        "centre": [53.5511, 9.9937], "counts": "collisions",
        "boundary": {"description": "The city-state of Hamburg, mapped by its 99 Stadtteile",
                     "source": "Freie und Hansestadt Hamburg, regionalstatistische Daten der Stadtteile (Statistikamt Nord), via api.hamburg.de",
                     "url": "https://api.hamburg.de/datasets/v1/regionalstatistische_daten_stadtteile"},
        "population": {"value": POPULATION[0], "year": POPULATION[1],
                       "source": "Statistikamt Nord, official population at 31 December 2024 (Census 2022 basis); the map's Stadtteile use "
                                 f"registered residents at 31 December 2024 ({registered:,} in all)", "url": POP_REPORT, "when": "31 December 2024"},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Died within 30 days of the accident", "fatal_days": 30,
            "serious": "Seriously injured: admitted to hospital for at least 24 hours", "slight": "Slightly injured: all other injuries",
            "reported": "Accidents with personal injury recorded by the police",
            "map": "The map counts accidents, each by its worst injury; the city's totals count people",
        },
        "severity_map": {"fatal": "UKATEGORIE 1 (map); Getötete (totals)", "serious": "UKATEGORIE 2 (map); seriously injured, estimated (totals)",
                         "slight": "UKATEGORIE 3 (map); Verletzte minus seriously injured (totals)"},
        "user_map": {"Pedestrian": "accidents involving a pedestrian", "Cyclist": "involving a cyclist (and no pedestrian)",
                     "Motorcyclist": "involving a motorcycle or moped (and no pedestrian or cyclist)",
                     "Other": "involving another kind of road user, such as an e-scooter, bus or tram, and no one more vulnerable",
                     "Car occupant": "involving cars and goods vehicles only"},
        "comparable": {"ksi": None},
        "levels": [{"key": "stadtteile", "label": "Stadtteile", "count": n, "boundary": "Hamburg's 99 Stadtteile"}],
        "match": "Accidents placed in the Stadtteil their coordinates fall in (within 100 m of an edge)",
        "sources": [
            {"name": "Statistische Ämter des Bundes und der Länder, Unfallatlas (accident locations)", "url": "https://unfallatlas.statistikportal.de/",
             "licence": "Datenlizenz Deutschland – Namensnennung – Version 2.0"},
            {"name": "Statistikamt Nord, Statistischer Bericht H I 1 - j 23 HH: Straßenverkehrsunfälle in Hamburg 2023", "url": REPORT,
             "licence": "Datenlizenz Deutschland – Namensnennung – Version 2.0"},
            {"name": "Statistikamt Nord, regionalstatistische Daten der Stadtteile (residents and boundaries), via api.hamburg.de",
             "url": "https://api.hamburg.de/datasets/v1/regionalstatistische_daten_stadtteile", "licence": "Datenlizenz Deutschland – Namensnennung – Version 2.0"},
            {"name": "Statistikamt Nord, Statistischer Bericht H I 1 - m 12/25 HH: Straßenverkehrsunfälle in Hamburg, Dezember 2025 (2024 and 2025 totals)", "url": MONTHLY, "licence": "Datenlizenz Deutschland – Namensnennung – Version 2.0"},
            {"name": "Statistikamt Nord, Statistischer Bericht A I 1 - j 24 HH: Bevölkerungsentwicklung in Hamburg 2024", "url": POP_REPORT,
             "licence": "Datenlizenz Deutschland – Namensnennung – Version 2.0"},
        ],
        "attribution": "Statistische Ämter des Bundes und der Länder (Unfallatlas) and Statistisches Amt für Hamburg und Schleswig-Holstein.",
        "caveats": [
            "The map counts accidents, each by its worst injury, not people: an accident that killed one person and seriously injured two counts once, as fatal.",
            "The atlas records who was involved, not who was hurt, so each accident goes to its most vulnerable party: pedestrian, then cyclist, motorcyclist, other road users (such as e-scooters, buses and trams), then car. The city's deaths by road user share the statistical office's totals in those proportions.",
            "The statistical office's yearly table doesn't split off the seriously injured, so they're estimated from the atlas's serious accidents, scaled to the office's count for 2023. Totals for 2024 and 2025 come from the office's monthly report for December 2025 (its January-to-December sums).",
            "Registered residents (used for the map's Stadtteile) run about 6% above the official population, which uses the 2022 Census.",
            "There are no citywide traffic counts on the same basis, so the map has residents only.",
        ],
    }


if __name__ == "__main__":
    build()
