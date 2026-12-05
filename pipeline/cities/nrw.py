"""More cities in North Rhine-Westphalia on Cologne's pattern: the accident atlas (NRW is in it from 2019), IT.NRW's
yearly totals by Kreis (table 46241-05i, people killed and seriously injured), OpenStreetMap's district boundaries
(admin levels 10 and 9) and the 2022 Census's 100 m grid for their residents.

Each city gets its small districts (admin level 10) as the first map level when they cover it without overlaps, and its
Stadtbezirke (admin level 9) as the second; a city with only one usable level gets that one.

    .venv/bin/python -m pipeline.cities.nrw [slug ...]
"""
from __future__ import annotations

import io
import shutil
import sys
import zipfile

import geopandas as gpd
import pandas as pd
import requests

from ..common.export import flat_counts, report, write_areas, write_json
from ..common.fetch import UA
from ..common.geo import points_in_areas
from ..common.germany import ZENSUS_PAGE, census_population, districts, districts_pbf
from ..common.schema import ROOT, SCHEMA_VERSION, SEVERITIES, USERS, dirs
from ..common.summary import summarize
from .berlin import ATLAS, frame
from .cologne import GENESIS, GENESIS_PAGE, totals
from .munich import fetch

START, LAST, CRS = 2019, 2025, 25832
CITIES = {
    "dusseldorf": {"name": "Düsseldorf", "ags": "05111000", "centre": [51.2277, 6.7735]},
    "dortmund": {"name": "Dortmund", "ags": "05913000", "centre": [51.5136, 7.4653]},
    "essen": {"name": "Essen", "ags": "05113000", "centre": [51.4556, 7.0116]},
    "duisburg": {"name": "Duisburg", "ags": "05112000", "centre": [51.4344, 6.7623], "small": "Ortsteile"},
    "bochum": {"name": "Bochum", "ags": "05911000", "centre": [51.4818, 7.2162]},
    "bottrop": {"name": "Bottrop", "ags": "05512000", "centre": [51.5232, 6.9285]},
    "remscheid": {"name": "Remscheid", "ags": "05120000", "centre": [51.1787, 7.1897], "exclude": ["Cronenberg"],
                  "note": "OpenStreetMap gives Wuppertal's Cronenberg district Remscheid's municipality key, so it's left out; Remscheid's four Stadtbezirke cover the whole city."},
    "wuppertal": {"name": "Wuppertal", "ags": "05124000", "centre": [51.2562, 7.1508], "small": "Gemarkungen", "big": None,
                  "note": "OpenStreetMap maps Wuppertal's cadastral districts (Gemarkungen) at its finest level and only 9 of the 10 Stadtbezirke, so the map uses the 10 Gemarkungen, which cover the whole city."},
    "bielefeld": {"name": "Bielefeld", "ags": "05711000", "centre": [52.0302, 8.5325]},
    "bonn": {"name": "Bonn", "ags": "05314000", "centre": [50.7374, 7.0982], "small": "Ortsteile"},
    "munster": {"name": "Münster", "ags": "05515000", "centre": [51.9607, 7.6261]},
    "monchengladbach": {"name": "Mönchengladbach", "ags": "05116000", "centre": [51.1805, 6.4428]},
    "gelsenkirchen": {"name": "Gelsenkirchen", "ags": "05513000", "centre": [51.5177, 7.0857]},
    "krefeld": {"name": "Krefeld", "ags": "05114000", "centre": [51.3388, 6.5853]},
    "oberhausen": {"name": "Oberhausen", "ags": "05119000", "centre": [51.4963, 6.8638]},
    "hagen": {"name": "Hagen", "ags": "05914000", "centre": [51.3671, 7.4633], "promote": ["Haspe"]},  # OSM maps the Stadtbezirk Haspe at level 10
    "hamm": {"name": "Hamm", "ags": "05915000", "centre": [51.6739, 7.8159]},
    "mulheim": {"name": "Mülheim an der Ruhr", "ags": "05117000", "centre": [51.4275, 6.8825]},
    "leverkusen": {"name": "Leverkusen", "ags": "05316000", "centre": [51.0459, 7.0192]},
    "solingen": {"name": "Solingen", "ags": "05122000", "centre": [51.1652, 7.0671]},
    "herne": {"name": "Herne", "ags": "05916000", "centre": [51.5369, 7.2009]},
    "krefeld": {"name": "Krefeld", "ags": "05114000", "centre": [51.3388, 6.5853], "pbf": "nordrhein-westfalen/duesseldorf-regbez"},
    "solingen": {"name": "Solingen", "ags": "05122000", "centre": [51.1652, 7.0671], "pbf": "nordrhein-westfalen/duesseldorf-regbez",
                 "small": "Stadtbezirke", "exclude": ["Burg an der Wupper"]},  # OSM maps Solingen's Stadtbezirke at level 10, with Burg inside one
}
SHARED = ROOT / "data" / "raw" / "nrw"
FILES = ["areas.geojson", "districts.geojson"]


def kreis(c: dict) -> tuple[str, str]:
    """Regierungsbezirk and Kreis as the atlas writes them: 05111000 -> ("1", "11")."""
    return c["ags"][2], c["ags"][3:5]


def atlas_all() -> pd.DataFrame:
    """The atlas's accidents in every city in CITIES, cut once from the yearly national files (and cut again when a
    city is added that the saved cut doesn't hold)."""
    path = SHARED / "unfallorte_nrw_cities.csv"
    want = {kreis(c) for c in CITIES.values()}
    if path.exists():
        d = pd.read_csv(path, dtype=str)
        if want <= set(zip(d["UREGBEZ"].str.strip(), d["UKREIS"].str.strip().str.zfill(2))):
            return d
        print("  the saved atlas cut lacks a city in CITIES, so it's cut again", flush=True)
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
        d = d[d["ULAND"].str.strip().str.lstrip("0") == "5"]
        keys = list(zip(d["UREGBEZ"].str.strip(), d["UKREIS"].str.strip().str.zfill(2)))
        d = d[[k in want for k in keys]]
        print(f"  atlas {y}: {len(d):,} accidents in the {len(want)} cities", flush=True)
        frames.append(d)
    SHARED.mkdir(parents=True, exist_ok=True)
    pd.concat(frames).to_csv(path, index=False)
    return pd.read_csv(path, dtype=str)


def official(raw, k5: str) -> dict[int, dict[str, int]]:
    """People killed, seriously and slightly injured each complete year, from IT.NRW's table 46241-05i."""
    f = fetch(GENESIS.format(table="46241-05i", code=k5), raw / "nrw_46241-05i.csv")
    num = lambda v: int(v) if v.strip().isdigit() else 0
    rows: dict[int, dict[str, int]] = {}
    for line in f.read_text(encoding="latin-1").splitlines():
        p = line.split(";")
        if len(p) >= 14 and p[0].strip().isdigit() and p[2].strip() == k5:
            r = rows.setdefault(int(p[0]), {"months": 0, "casualties": 0, "fatal": 0, "serious": 0})
            r["months"] += 1
            r["casualties"] += num(p[11])
            r["fatal"] += num(p[12])
            r["serious"] += num(p[13])
    return {y: {"fatal": r["fatal"], "serious": r["serious"], "slight": r["casualties"] - r["fatal"] - r["serious"]}
            for y, r in rows.items() if r["months"] == 12 and START <= y <= LAST}


def population(raw, k5: str) -> tuple[int, str]:
    """IT.NRW's official population (Census 2022 basis) on its latest date, from table 12411-01i."""
    lines = fetch(GENESIS.format(table="12411-01i", code=k5), raw / "nrw_12411-01i.csv").read_text(encoding="latin-1").splitlines()
    dates = next(l.split(";") for l in lines if l.startswith(";;31.12."))
    row = next(l.split(";") for l in lines if l.startswith(k5 + ";"))
    return int(row[2]), dates[2]


def numbered(x: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Ids from OSM's ref tags when they're unique numbers, otherwise numbers in name order."""
    x = x.copy()
    refs = x["ref"].fillna("").astype(str).str.strip()
    if len(x) and (refs != "").all() and refs.is_unique and refs.str.fullmatch(r"\d+").all():
        x["id"] = refs.astype(int).astype(str)
    else:
        x = x.sort_values("name")
        x["id"] = [str(i + 1) for i in range(len(x))]
    x["name"] = x["name"].fillna(x["id"])
    return x


def levels_for(c: dict, raw) -> list[tuple[str, str, gpd.GeoDataFrame]]:
    if c.get("pbf"):  # a Geofabrik extract instead of the Overpass API
        g = districts_pbf(c["ags"], ("9", "10"), c["pbf"], raw / "osm_districts_pbf.geojson")
    else:
        g = districts(c["ags"], ("9", "10"), raw / "osm_districts.json", c.get("osm_key", "de:amtlicher_gemeindeschluessel"))
    if g.empty:
        return []
    g = g.to_crs(CRS)
    g["geometry"] = g.geometry.buffer(0)
    g = g[~g["name"].isin(c.get("exclude", []))]  # areas that overlap others, such as a locality inside a district
    big, small = g[g.level == "9"], g[g.level == "10"]
    promote = set(c.get("promote", []))  # Stadtbezirke that OSM maps at level 10
    if promote:
        big = gpd.GeoDataFrame(pd.concat([big, small[small["name"].isin(promote)]]), crs=CRS)
        small = small[~small["name"].isin(promote)]
    out = []
    use_big = c.get("big", "Stadtbezirke") is not None and len(big) >= 3
    if use_big:
        big = numbered(big)
    covered = not use_big or small.area.sum() >= 0.9 * big.area.sum()
    overlap = len(small) and small.area.sum() > 1.05 * small.union_all().area
    if len(small) > len(big) and covered and not overlap:
        small = numbered(small)
        if use_big:
            rp = gpd.GeoDataFrame(small[["id"]], geometry=small.representative_point(), crs=CRS)
            hit = gpd.sjoin(rp, big[["id", "geometry"]].rename(columns={"id": "pid"}), predicate="within", how="left")
            small["parent"] = hit[~hit.index.duplicated()]["pid"].reindex(small.index).fillna("").values
        out.append(("small", c.get("small", "Stadtteile"), small))
    if use_big:
        out.append(("big", c.get("big", "Stadtbezirke"), big))
    return out


def build(slug: str) -> None:
    c = CITIES[slug]
    raw, _, web = dirs(slug)
    k5 = c["ags"][:5]
    regbez, kr = kreis(c)
    lv = levels_for(c, raw)
    if not lv:
        raise RuntimeError("no usable OSM district level")
    d = atlas_all()
    d = d[(d["UREGBEZ"].str.strip() == regbez) & (d["UKREIS"].str.strip().str.zfill(2) == kr)]
    a = frame(d, START, LAST)
    off = official(raw, k5)
    years = [y for y in range(START, LAST + 1) if y in off and (a.year == y).any()]
    a = a[a.year.isin(years)]
    first = lv[0][2]
    p, outside = points_in_areas(a.dropna(subset=["lat", "lon"]), "lon", "lat", 4326, first, ["id"], 100)
    if outside > 0.03 * max(len(a), 1):  # OSM's districts don't cover the city
        raise RuntimeError(f"OSM districts miss {outside:,} of {len(a):,} accidents")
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
    pop, pop_date = population(raw, k5)
    grid = int(shapes[0][0]["resident"].sum())
    tot = totals(off, a, years)
    data = {
        "schema": SCHEMA_VERSION, "slug": slug, "years": years, "users": USERS, "severities": SEVERITIES, "values": None, "unit": "collisions",
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": 2022, "when": "2022 Census (15 May 2022), 100 m grid"}],
        "traffic": [], "levels": levels, "extras": {},
    }
    write_json(web / "map.json", data)
    for g, file, parent, tol in shapes:
        write_areas(g, web / file, "id", "name", parent_col=parent, tolerance=tol)
    write_json(web / "summary.json", summarize(slug, tot, years, USERS, pop, int(pop_date[-4:]), ksi=True), pretty=True)
    write_json(web / "meta.json", meta(slug, c, years, [(l["key"], l["label"], len(l["areas"])) for l in levels], pop, pop_date, grid), pretty=True)
    print(f"{c['name']}: {len(a):,} injury accidents {years[0]} to {years[-1]}, {len(p):,} placed in {len(first)} {lv[0][1]} ({outside:,} outside); "
          f"levels {[(l['label'], len(l['areas'])) for l in levels]}; official killed { {y: off[y]['fatal'] for y in years} }; "
          f"seriously injured {sum(off[y]['serious'] for y in years):,}; population {pop:,} ({pop_date}); grid {grid:,}")
    report(web)


def meta(slug, c, years, lv, pop, pop_date, grid) -> dict:
    day, month, year = pop_date.split(".")
    when = f"{int(day)} {pd.Timestamp(int(year), int(month), 1).strftime('%B')} {year}"
    mapped = " and ".join(f"{n} {label}" for _, label, n in lv)
    return {
        "schema": SCHEMA_VERSION, "slug": slug, "name": c["name"], "country": "Germany", "country_code": "DE", "nation": "North Rhine-Westphalia",
        "centre": c["centre"], "counts": "collisions",
        "boundary": {"description": f"The City of {c['name']}, mapped by its {mapped}",
                     "source": "OpenStreetMap's administrative boundaries (admin levels 10 and 9)", "url": "https://www.openstreetmap.org/copyright"},
        "population": {"value": pop, "year": int(year),
                       "source": f"IT.NRW, official population at {when} (Census 2022 basis, table 12411-01i); the map's areas use the "
                                 f"2022 Census's 100 m grid ({grid:,} residents in all)",
                       "url": GENESIS_PAGE, "when": when},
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
        "levels": [{"key": k, "label": label, "count": n, "boundary": f"{c['name']}'s {n} {label} (OpenStreetMap)"} for k, label, n in lv],
        "match": f"Accidents placed in the {lv[0][1][:-1] if lv[0][1].endswith('e') else lv[0][1]} their coordinates fall in (within 100 m of an edge)",
        "sources": [
            {"name": "Statistische Ämter des Bundes und der Länder, Unfallatlas (accident locations)", "url": "https://unfallatlas.statistikportal.de/",
             "licence": "Datenlizenz Deutschland – Namensnennung – Version 2.0"},
            {"name": "IT.NRW, Landesdatenbank NRW: tables 46241-05i (accidents and casualties by Kreis and month) and 12411-01i (population)",
             "url": GENESIS_PAGE, "licence": "Datenlizenz Deutschland – Namensnennung – Version 2.0"},
            {"name": "OpenStreetMap, administrative boundaries via the Overpass API", "url": "https://www.openstreetmap.org/copyright",
             "licence": "Open Database License 1.0"},
            {"name": "Statistische Ämter des Bundes und der Länder, Zensus 2022: population in 100 m grid cells", "url": ZENSUS_PAGE,
             "licence": "Datenlizenz Deutschland – Namensnennung – Version 2.0"},
        ],
        "attribution": "Statistische Ämter des Bundes und der Länder (Unfallatlas, Zensus 2022), IT.NRW and © OpenStreetMap contributors.",
        "caveats": [
            "The map counts accidents, each by its worst injury, not people: an accident that killed one person and seriously injured two counts once, as fatal.",
            "The atlas records who was involved, not who was hurt, so each accident goes to its most vulnerable party: pedestrian, then cyclist, motorcyclist, other road users (such as e-scooters, buses and trams), then car. The city's totals by road user share IT.NRW's yearly counts of people out in the atlas's proportions.",
            f"The map's areas are OpenStreetMap's administrative boundaries, and their residents come from the 2022 Census's 100 m grid (each cell placed by its centre): {grid:,} in all, against the official {pop:,} at {when}.",
            "There are no citywide traffic counts on the same basis, so the map has residents only.",
        ] + ([c["note"]] if c.get("note") else []),
    }


if __name__ == "__main__":
    for s in sys.argv[1:] or list(CITIES):
        try:
            build(s)
        except Exception as e:  # noqa: BLE001 (report and carry on with the next city)
            print(f"{s}: FAILED: {e!r}")
            web = ROOT / "data" / "web" / s
            if web.exists() and not (web / "meta.json").exists():
                shutil.rmtree(web)
