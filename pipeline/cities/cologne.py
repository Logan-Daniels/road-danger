"""Cologne from the statistical offices' accident atlas (Unfallatlas), by its 86 Stadtteile and 9 Stadtbezirke, with
residents from the City of Cologne's geoportal and official totals from IT.NRW's state database (Landesdatenbank NRW).

As for Berlin, Hamburg and Munich, the map counts accidents, each by its worst injury and given to its most vulnerable
party. The city's totals count people: IT.NRW's table 46241-05i gives people killed, seriously injured and all
casualties for the city every month, so serious injuries are official here (no estimate needed). The table doesn't
split them by road user, so each year's totals are shared out in the atlas's proportions for that severity.

IT.NRW's GENESIS tables download without a login through `online?sequenz=tabelleDownload` (its REST API refuses the
guest account).

    .venv/bin/python -m pipeline.cities.cologne
"""
from __future__ import annotations

import io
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
from .munich import BROWSER, fetch

SLUG, CRS, START, LAST = "cologne", 25832, 2019, 2025  # NRW's accidents enter the atlas in 2019
KREIS = "05315"  # Köln, kreisfreie Stadt (ULAND 05, Regierungsbezirk 3, Kreis 15)
GENESIS = ("https://www.landesdatenbank.nrw.de/ldbnrw/online?sequenz=tabelleDownload&selectionname={table}"
           "&regionalschluessel={code}&format=csv")
GENESIS_PAGE = "https://www.landesdatenbank.nrw.de/ldbnrw/online"
GEO = "https://geoportal.stadt-koeln.de/arcgis/rest/services/statistische_daten/bevoelkerungszahl_stt_stb/MapServer"


def accidents(raw) -> pd.DataFrame:
    path = raw / "unfallorte_cologne.csv"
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
            d = d[(d["ULAND"].str.strip().str.lstrip("0") == "5") & (d["UREGBEZ"].str.strip() == "3")
                  & (d["UKREIS"].str.strip().str.lstrip("0") == "15")]
            print(f"  atlas {y}: {len(d):,} accidents in Cologne", flush=True)
            frames.append(d)
        pd.concat(frames).to_csv(path, index=False)
    return frame(pd.read_csv(path, dtype=str), START, LAST)


def official(raw) -> dict[int, dict[str, int]]:
    """People killed, seriously injured and slightly injured each complete year, from table 46241-05i (monthly by Kreis)."""
    f = fetch(GENESIS.format(table="46241-05i", code=KREIS), raw / "nrw_46241-05i_koeln.csv")
    num = lambda v: int(v) if v.strip().isdigit() else 0
    rows: dict[int, dict[str, int]] = {}
    for line in f.read_text(encoding="latin-1").splitlines():
        p = line.split(";")
        if len(p) >= 14 and p[0].strip().isdigit() and p[2].strip() == KREIS:
            r = rows.setdefault(int(p[0]), {"months": 0, "casualties": 0, "fatal": 0, "serious": 0})
            r["months"] += 1
            r["casualties"] += num(p[11])
            r["fatal"] += num(p[12])
            r["serious"] += num(p[13])
    return {y: {"fatal": r["fatal"], "serious": r["serious"], "slight": r["casualties"] - r["fatal"] - r["serious"]}
            for y, r in rows.items() if r["months"] == 12 and START <= y <= LAST}


def population(raw) -> tuple[int, str]:
    """IT.NRW's official population (Census 2022 basis) on its latest date, from table 12411-01i."""
    f = fetch(GENESIS.format(table="12411-01i", code=KREIS), raw / "nrw_12411-01i_koeln.csv")
    lines = f.read_text(encoding="latin-1").splitlines()
    dates = next(l.split(";") for l in lines if l.startswith(";;31.12."))
    row = next(l.split(";") for l in lines if l.startswith(KREIS + ";"))
    return int(row[2]), dates[2]


def areas(raw) -> tuple[gpd.GeoDataFrame, gpd.GeoDataFrame, str]:
    out = []
    for layer, file in ((1, "stadtteile.geojson"), (0, "stadtbezirke.geojson")):
        f = raw / file
        if not f.exists():
            r = requests.get(f"{GEO}/{layer}/query", params={"where": "1=1", "outFields": "*", "outSR": 4326, "f": "geojson"},
                             headers=BROWSER, timeout=300)
            r.raise_for_status()
            f.write_bytes(r.content)
        g = gpd.read_file(f).set_crs(4326, allow_override=True).to_crs(CRS)
        g["id"] = pd.to_numeric(g["nummer"]).astype(int).astype(str)
        g["resident"] = pd.to_numeric(g["bevoelkerungszahl"], errors="coerce").fillna(0).astype(int)
        g["geometry"] = g.geometry.buffer(0)
        out.append(g)
    stt, stb = out
    stt["parent"] = pd.to_numeric(stt["nr_stadtbezirk"]).astype(int).astype(str)
    stand = pd.to_datetime(int(stt["stand"].iloc[0]), unit="ms")
    return stt, stb, f"{stand.day} {stand.strftime('%B')} {stand.year}"


def totals(off: dict, a: pd.DataFrame, years: list[int]) -> pd.DataFrame:
    """The official people killed and injured each year, shared out by road user in the atlas's proportions."""
    by = a.groupby(["year", "road_user"])[SEVERITIES].sum()
    every = a.groupby("road_user")[SEVERITIES].sum().reindex(USERS).fillna(0)
    rows = []
    for y in years:
        part = by.loc[y].reindex(USERS).fillna(0) if y in by.index.get_level_values(0) else every
        for u in USERS:
            row = {"year": y, "road_user": u}
            for s in SEVERITIES:
                share = part[s] if part[s].sum() > 0 else every[s]
                row[s] = off[y][s] * share[u] / share.sum()
            rows.append(row)
    return pd.DataFrame(rows)


def build() -> None:
    raw, _, web = dirs(SLUG)
    stt, stb, when = areas(raw)
    codes, bez = list(stt["id"]), list(stb["id"])
    a = accidents(raw)
    off = official(raw)
    years = [y for y in range(START, LAST + 1) if y in off and (a.year == y).any()]
    a = a[a.year.isin(years)]
    p, outside = points_in_areas(a.dropna(subset=["lat", "lon"]), "lon", "lat", 4326, stt, ["id"], 100)
    p["bez"] = p["id"].map(stt.set_index("id")["parent"])
    levels = []
    for key, label, file, g, col, ids in (("stadtteile", "Stadtteile", "areas.geojson", stt, "id", codes),
                                          ("stadtbezirke", "Stadtbezirke", "stadtbezirke.geojson", stb, "bez", bez)):
        counts = flat_counts(p, col, ids, years, USERS, SEVERITIES)
        res = g.set_index("id")["resident"]
        levels.append({"key": key, "label": label, "file": file, "roads": {},
                       "areas": {k: {"pop": [int(res.get(k, 0))], "c": counts[k]} for k in ids}})
    data = {
        "schema": SCHEMA_VERSION, "slug": SLUG, "years": years, "users": USERS, "severities": SEVERITIES, "values": None, "unit": "collisions",
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": int(when[-4:]),
                        "when": f"people with a main or second home in Cologne, {when}"}],
        "traffic": [], "levels": levels, "extras": {},
    }
    write_json(web / "map.json", data)
    write_areas(stt, web / "areas.geojson", "id", "name", parent_col="parent", tolerance=10)
    write_areas(stb, web / "stadtbezirke.geojson", "id", "name", tolerance=15)
    pop, pop_date = population(raw)
    tot = totals(off, a, years)
    write_json(web / "summary.json", summarize(SLUG, tot, years, USERS, pop, int(pop_date[-4:]), ksi=True), pretty=True)
    registered = int(stt["resident"].sum())
    write_json(web / "meta.json", meta(years, len(codes), len(bez), pop, pop_date, registered, when), pretty=True)
    print(f"Cologne: {len(a):,} injury accidents {years[0]} to {years[-1]}, {len(p):,} placed in {len(codes)} Stadtteile ({outside:,} outside); "
          f"fatal accidents {int(a.fatal.sum())}; official killed { {y: off[y]['fatal'] for y in years} }; seriously injured "
          f"{ {y: off[y]['serious'] for y in years} }; slightly { {y: off[y]['slight'] for y in years} }; population {pop:,} ({pop_date}); "
          f"register {registered:,} ({when})")
    report(web)


def meta(years: list[int], n: int, nb: int, pop: int, pop_date: str, registered: int, when: str) -> dict:
    day, month, year = pop_date.split(".")
    official_date = f"{int(day)} {pd.Timestamp(int(year), int(month), 1).strftime('%B')} {year}"
    return {
        "schema": SCHEMA_VERSION, "slug": SLUG, "name": "Cologne", "country": "Germany", "country_code": "DE", "nation": "North Rhine-Westphalia",
        "centre": [50.9375, 6.9603], "counts": "collisions",
        "boundary": {"description": f"The City of Cologne (Köln), mapped by its {n} Stadtteile and {nb} Stadtbezirke",
                     "source": "Stadt Köln, Amt für Stadtentwicklung und Statistik: population by Stadtteil and Stadtbezirk (geoportal)", "url": GEO},
        "population": {"value": pop, "year": int(year),
                       "source": f"IT.NRW, official population at {official_date} (Census 2022 basis, table 12411-01i); the map's areas use the "
                                 f"city's count of people with a main or second home there ({registered:,} at {when})",
                       "url": GENESIS_PAGE, "when": official_date},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Died within 30 days of the accident", "fatal_days": 30,
            "serious": "Seriously injured: admitted to hospital for at least 24 hours", "slight": "Slightly injured: all other injuries",
            "reported": "Accidents with personal injury recorded by the police",
            "map": "The map counts accidents, each by its worst injury; the city's totals count people",
        },
        "severity_map": {"fatal": "UKATEGORIE 1 (map); Getötete Personen (totals)", "serious": "UKATEGORIE 2 (map); Schwerverletzte (totals)",
                         "slight": "UKATEGORIE 3 (map); Verunglückte minus the killed and seriously injured (totals)"},
        "user_map": {"Pedestrian": "accidents involving a pedestrian", "Cyclist": "involving a cyclist (and no pedestrian)",
                     "Motorcyclist": "involving a motorcycle or moped", "Other": "other road users, such as e-scooters, buses and trams",
                     "Car occupant": "involving cars and goods vehicles only"},
        "comparable": {"ksi": None},
        "levels": [{"key": "stadtteile", "label": "Stadtteile", "count": n, "boundary": f"Cologne's {n} Stadtteile"},
                   {"key": "stadtbezirke", "label": "Stadtbezirke", "count": nb, "boundary": f"Cologne's {nb} Stadtbezirke"}],
        "match": "Accidents placed in the Stadtteil their coordinates fall in (within 100 m of an edge)",
        "sources": [
            {"name": "Statistische Ämter des Bundes und der Länder, Unfallatlas (accident locations)", "url": "https://unfallatlas.statistikportal.de/",
             "licence": "Datenlizenz Deutschland – Namensnennung – Version 2.0"},
            {"name": "IT.NRW, Landesdatenbank NRW: tables 46241-05i (accidents and casualties by Kreis and month) and 12411-01i (population)",
             "url": GENESIS_PAGE, "licence": "Datenlizenz Deutschland – Namensnennung – Version 2.0"},
            {"name": "Stadt Köln, geoportal: Bevölkerungszahl Stadtteil and Stadtbezirk", "url": GEO,
             "licence": "Datenlizenz Deutschland – Zero – Version 2.0 (Offene Daten Köln)"},
        ],
        "attribution": "Statistische Ämter des Bundes und der Länder (Unfallatlas), IT.NRW and Stadt Köln.",
        "caveats": [
            "The map counts accidents, each by its worst injury, not people: an accident that killed one person and seriously injured two counts once, as fatal.",
            "The atlas records who was involved, not who was hurt, so each accident goes to its most vulnerable party: pedestrian, then cyclist, motorcyclist, other road users (such as e-scooters, buses and trams), then car. The city's totals by road user share IT.NRW's yearly counts of people out in the atlas's proportions.",
            f"The city's count of residents (used for the map's areas) includes people with a second home in Cologne, so it runs {round((registered / pop - 1) * 100)}% above the official population, which uses the 2022 Census.",
            "There are no citywide traffic counts on the same basis, so the map has residents only.",
        ],
    }


if __name__ == "__main__":
    build()
