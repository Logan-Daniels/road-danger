"""Berlin from the statistical offices' accident atlas (Unfallatlas), by the city's 542 LOR planning areas
(Planungsräume, 2021), with registered residents from the Amt für Statistik Berlin-Brandenburg.

The atlas has one row per accident with personal injury, classed by its worst injury (killed, seriously injured,
slightly injured), not one row per person, and it lacks the roughly 10% of accidents without coordinates. So the map
counts accidents, each by its worst injury, while the city's totals of people killed and injured, which feed the
comparison across cities, come from the statistical office's own counts (Table 11 of its monthly report
SB H I 1 - m 11/25 for 2018 to 2024, and Table 1.1 of its annual report SB H I 2 - j/25 for 2025), transcribed below.

    .venv/bin/python -m pipeline.cities.berlin
"""
from __future__ import annotations

import io
import zipfile

import geopandas as gpd
import numpy as np
import pandas as pd
import requests

from ..common.export import flat_counts, report, write_areas, write_json
from ..common.fetch import UA
from ..common.geo import points_in_areas
from ..common.schema import SCHEMA_VERSION, SEVERITIES, USERS, dirs
from ..common.summary import summarize

SLUG, CRS, START, LAST = "berlin", 25833, 2018, 2025
ATLAS = "https://www.opengeodata.nrw.de/produkte/transport_verkehr/unfallatlas/Unfallorte{y}_EPSG25832_CSV.zip"
PLR = ("https://gdi.berlin.de/services/wfs/lor_2021?SERVICE=WFS&VERSION=2.0.0&REQUEST=GetFeature&TYPENAMES=lor_2021:a_lor_plr_2021"
       "&OUTPUTFORMAT=application/json&SRSNAME=EPSG:4326")
EWR = "https://download.statistik-berlin-brandenburg.de/1df9da7ea6dbfa3a/f6ac408f14cd/SB_A01-16-00_2025h02_BE.xlsx"
REPORT = "https://download.statistik-berlin-brandenburg.de/88c3fec9a5a34524/b8da07cf61ba/SB_H01-01-00_2025m11_BE.pdf"
ANNUAL = "https://download.statistik-berlin-brandenburg.de/eaa91d722426712b/529975472ed3/SB_H01-02-00_2025j01_BE.pdf"
# Table 11 of SB H I 1 - m 11/25 (2018 to 2024) and Table 1.1 of SB H I 2 - j/25 (2025: 37 killed, 1,840 seriously and
# 15,127 slightly injured): people killed, injured, and seriously injured among the injured, each year
OFFICIAL = {2018: (45, 18171, 2541), 2019: (40, 17771, 2301), 2020: (50, 15326, 2055), 2021: (40, 14742, 1980),
            2022: (34, 16281, 2159), 2023: (33, 16212, 2073), 2024: (55, 16421, 1919), 2025: (37, 16967, 1840)}
POPULATION = (3_685_265, 2024)  # official population (Bevölkerungsfortschreibung, Census 2022 basis), 31 December 2024
POP_URL = "https://www.berlin.de/umweltatlas/nutzung/einwohnerdichte/2024/datengrundlage/"
DTV = ("https://gdi.berlin.de/services/wfs/ua_verkehrsmengen_2019?SERVICE=WFS&VERSION=2.0.0&REQUEST=GetFeature"
       "&TYPENAMES=ua_verkehrsmengen_2019:verkehrsmengen_2019&OUTPUTFORMAT=application/json&SRSNAME=EPSG:25833")
NEAR = 20  # metres: a collision this close to a counted road counts as on it


def traffic_links(raw) -> gpd.GeoDataFrame:
    """Berlin's 2019 traffic volume map (Umweltatlas): average daily motor vehicles (DTV) on each main-road link."""
    f = raw / "dtv_2019.geojson"
    if not f.exists():
        r = requests.get(DTV, headers=UA, timeout=600)
        r.raise_for_status()
        f.write_bytes(r.content)
    g = gpd.read_file(f).to_crs(CRS)
    g["dtv"] = pd.to_numeric(g["dtv"], errors="coerce").fillna(0)
    return g[g.dtv > 0]


def accidents(raw) -> pd.DataFrame:
    path = raw / "unfallorte_berlin.csv"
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
            frames.append(d[d["ULAND"].str.strip().str.lstrip("0") == "11"].assign(year_file=y))
        pd.concat(frames).to_csv(path, index=False)
    return frame(pd.read_csv(path, dtype=str), START, LAST)


def frame(d: pd.DataFrame, start: int, last: int) -> pd.DataFrame:
    """Accident atlas rows as one row per accident: year, coordinates, its worst injury and its most vulnerable party."""
    coord = lambda s: pd.to_numeric(s.str.replace(",", ".", regex=False), errors="coerce")
    k = d["UKATEGORIE"].astype(int)
    # the atlas says who was involved, not who was hurt: take the most vulnerable party, who is usually the worst hurt
    flag = lambda *cols: pd.concat([d[c].fillna("0").astype(str).str.strip() == "1" for c in cols if c in d.columns], axis=1).any(axis=1)
    user = np.select([flag("IstFuss"), flag("IstRad"), flag("IstKrad"), flag("IstSonstig", "IstSonstige"), flag("IstPKW")],
                     ["Pedestrian", "Cyclist", "Motorcyclist", "Other", "Car occupant"], "Other")
    a = pd.DataFrame({"year": d["UJAHR"].astype(int), "lon": coord(d["XGCSWGS84"]), "lat": coord(d["YGCSWGS84"]),
                      "fatal": (k == 1).astype(int), "serious": (k == 2).astype(int), "slight": (k == 3).astype(int), "road_user": user})
    return a[a.year.between(start, last)]


def areas(raw) -> gpd.GeoDataFrame:
    f = raw / "plr_2021.geojson"
    if not f.exists():
        r = requests.get(PLR, headers=UA, timeout=600)
        r.raise_for_status()
        f.write_bytes(r.content)
    z = gpd.read_file(f).to_crs(CRS)
    z["id"], z["name"], z["parent"] = z["plr_id"].astype(str), z["plr_name"], z["bez"].str.split(" - ").str[-1]
    return z


def residents(raw, codes: list[str]) -> pd.Series:
    f = raw / "ewr_plr_2025h02.xlsx"
    if not f.exists():
        r = requests.get(EWR, headers=UA, timeout=600)
        r.raise_for_status()
        f.write_bytes(r.content)
    t = pd.read_excel(f, sheet_name="T1", header=None)
    t = t[pd.to_numeric(t[3], errors="coerce").notna() & pd.to_numeric(t[4], errors="coerce").notna()]
    ids = t.apply(lambda r: f"{int(r[0]):02d}{int(r[1]):02d}{int(r[2]):02d}{int(r[3]):02d}", axis=1)
    return pd.Series(pd.to_numeric(t[4]).values, index=ids.values).reindex(codes).fillna(0)


def build() -> None:
    raw, _, web = dirs(SLUG)
    z = areas(raw)
    codes = list(z["id"])
    res = residents(raw, codes)
    a = accidents(raw)
    years = list(range(START, LAST + 1))
    p, outside = points_in_areas(a.dropna(subset=["lat", "lon"]), "lon", "lat", 4326, z, ["id"], 100)
    counts = flat_counts(p, "id", codes, years, USERS, SEVERITIES)
    links = traffic_links(raw)
    pieces = gpd.overlay(links[["dtv", "geometry"]], z[["id", "geometry"]], how="intersection", keep_geom_type=True)
    mvkm = (pieces.dtv * pieces.length / 1000 * 365 / 1e6).groupby(pieces["id"]).sum()  # million vehicle-km a year
    pts = gpd.GeoDataFrame(p[["id"]].copy(), geometry=gpd.points_from_xy(p.lon, p.lat), crs=4326).to_crs(CRS)
    near = gpd.sjoin_nearest(pts, links[["geometry"]], how="left", max_distance=NEAR, distance_col="d")
    on = near.groupby(level=0).d.min().notna().reindex(p.index, fill_value=False)
    counted = flat_counts(p[on.values], "id", codes, years, USERS, SEVERITIES)
    print(f"Berlin: {len(links):,} counted links, {links.length.sum() / 1000:,.0f} km, {mvkm.sum():,.0f} million vehicle-km a year; "
          f"{int(on.sum()):,} of {len(p):,} collisions within {NEAR} m of them")
    data = {
        "schema": SCHEMA_VERSION, "slug": SLUG, "years": years, "users": USERS, "severities": SEVERITIES, "values": None, "unit": "collisions",
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": 2025, "when": "registered residents, 31 December 2025"}],
        "traffic": [{"key": "t", "label": "Motor traffic", "unit": "vehicle-km", "per": 100}],
        "counted_roads": "main roads on Berlin's 2019 traffic volume map",
        "levels": [{"key": "plr", "label": "Planning areas", "file": "areas.geojson", "roads": {"t": "counted"},
                    "areas": {k: {"pop": [int(res.get(k, 0))], "c": counts[k], "m": counted[k],
                                  "t": [round(float(mvkm.get(k, 0)), 2)] * len(years)} for k in codes}}],
        "extras": {},
    }
    write_json(web / "map.json", data)
    write_areas(z, web / "areas.geojson", "id", "name", parent_col="parent", tolerance=10)
    # the office's yearly totals of people, shared among road users in the proportions the atlas gives each severity
    sh = a.groupby(["year", "road_user"])[["fatal", "serious", "slight"]].sum()
    rows = []
    for y, (k, i, s) in OFFICIAL.items():
        part = sh.loc[y]
        for u in part.index:
            rows.append({"year": y, "road_user": u, **{sev: tot * part.at[u, sev] / max(part[sev].sum(), 1)
                                                       for sev, tot in (("fatal", k), ("serious", s), ("slight", i - s))}})
    off = pd.DataFrame(rows)
    write_json(web / "summary.json", summarize(SLUG, off, years, USERS, POPULATION[0], POPULATION[1], ksi=True), pretty=True)
    write_json(web / "meta.json", meta(years, len(codes), int(res.sum())), pretty=True)
    print(f"Berlin: {len(a):,} injury accidents {years[0]} to {years[-1]}, {len(p):,} placed in {len(codes)} planning areas ({outside:,} outside); "
          f"fatal {int(a.fatal.sum())}, serious {int(a.serious.sum())}, slight {int(a.slight.sum())}; official deaths {sum(v[0] for v in OFFICIAL.values())}; "
          f"registered residents {int(res.sum()):,}")
    report(web)


def meta(years: list[int], n: int, registered: int) -> dict:
    return {
        "schema": SCHEMA_VERSION, "slug": SLUG, "name": "Berlin", "country": "Germany", "country_code": "DE", "nation": None,
        "centre": [52.52, 13.405], "counts": "collisions",
        "boundary": {"description": "The city-state of Berlin, mapped by its 542 LOR planning areas (Planungsräume, 2021)",
                     "source": "Senatsverwaltung für Stadtentwicklung, Bauen und Wohnen Berlin, Lebensweltlich orientierte Räume (LOR) 2021",
                     "url": "https://gdi.berlin.de/services/wfs/lor_2021?service=WFS&request=GetCapabilities"},
        "population": {"value": POPULATION[0], "year": POPULATION[1],
                       "source": "Amt für Statistik Berlin-Brandenburg, official population at 31 December 2024 (Census 2022 basis); the map's areas use "
                                 f"registered residents at 31 December 2025 ({registered:,} in all), the only count by planning area",
                       "url": POP_URL, "when": "31 December 2024"},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Died within 30 days of the accident", "fatal_days": 30,
            "serious": "Seriously injured: admitted to hospital for at least 24 hours",
            "slight": "Slightly injured: all other injuries",
            "reported": "Accidents with personal injury recorded by the police",
            "map": "The map counts accidents, each by its worst injury; the city's totals count people",
        },
        "severity_map": {"fatal": "UKATEGORIE 1 (map); Getötete (totals)", "serious": "UKATEGORIE 2 (map); schwer Verletzte (totals)",
                         "slight": "UKATEGORIE 3 (map); Verletzte minus schwer Verletzte (totals)"},
        "user_map": {"Pedestrian": "accidents involving a pedestrian", "Cyclist": "involving a cyclist (and no pedestrian)",
                     "Motorcyclist": "involving a motorcycle or moped (and no pedestrian or cyclist)",
                     "Other": "involving another kind of road user, such as an e-scooter, bus or tram, and no one more vulnerable",
                     "Car occupant": "involving cars and goods vehicles only"},
        "comparable": {"ksi": None},
        "levels": [{"key": "plr", "label": "Planning areas", "count": n, "boundary": "Berlin's 542 LOR planning areas (Planungsräume), 2021"}],
        "match": "Accidents placed in the planning area their coordinates fall in (within 100 m of an edge)",
        "sources": [
            {"name": "Statistische Ämter des Bundes und der Länder, Unfallatlas (accident locations)", "url": "https://unfallatlas.statistikportal.de/",
             "licence": "Datenlizenz Deutschland – Namensnennung – Version 2.0"},
            {"name": "Amt für Statistik Berlin-Brandenburg, Statistischer Bericht H I 1 - m 11/25 (people killed and injured each year to 2024) and H I 2 - j/25 (2025)", "url": REPORT,
             "licence": "Creative Commons Attribution 3.0 Germany"},
            {"name": "Amt für Statistik Berlin-Brandenburg, Einwohnerbestand Berlin – LOR-Planungsräume, 31 December 2025", "url": EWR,
             "licence": "Creative Commons Attribution 3.0 Germany"},
            {"name": "Geoportal Berlin, Lebensweltlich orientierte Räume (LOR) 2021", "url": "https://gdi.berlin.de/services/wfs/lor_2021?service=WFS&request=GetCapabilities",
             "licence": "Datenlizenz Deutschland – Zero – Version 2.0"},
            {"name": "Geoportal Berlin, Verkehrsmengen DTV 2019 (Umweltatlas): average daily traffic on main roads", "url": "https://gdi.berlin.de/services/wfs/ua_verkehrsmengen_2019?service=WFS&request=GetCapabilities",
             "licence": "Datenlizenz Deutschland – Zero – Version 2.0"},
        ],
        "attribution": "Statistische Ämter des Bundes und der Länder (Unfallatlas), Amt für Statistik Berlin-Brandenburg and Geoportal Berlin.",
        "caveats": [
            "The map counts accidents, each by its worst injury, not people: an accident that killed one person and seriously injured two counts once, as fatal.",
            "The atlas records who was involved, not who was hurt, so each accident goes to its most vulnerable party: pedestrian, then cyclist, motorcyclist, other road users (such as e-scooters, buses and trams), then car. The city's deaths by road user share the statistical office's totals in those proportions.",
            "The accident atlas holds about 90% of the injury accidents the police recorded; the rest have no usable location.",
            "Registered residents (used for the map's areas) run about 5% above the official population, which uses the 2022 Census.",
            f"Traffic is Berlin's 2019 traffic volume map (average daily motor vehicles on main roads), the latest published, held at its 2019 level for every year. The traffic view counts only collisions within {NEAR} m of those roads.",
        ],
    }


if __name__ == "__main__":
    build()
