"""Shared German and OpenStreetMap helpers for cities without their own district data.

`districts()` turns OpenStreetMap's administrative boundary relations inside a German municipality (found by its 8-digit
Amtlicher Gemeindeschlüssel) into polygons, through the Overpass API. `census_population()` sums the 2022 Census's
100 m grid (Destatis) into any polygons, each cell by its centre.

OpenStreetMap data are © OpenStreetMap contributors (ODbL 1.0); the Census grid is under the Datenlizenz Deutschland –
Namensnennung – Version 2.0.
"""
from __future__ import annotations

import json
import time
import zipfile
from pathlib import Path

import geopandas as gpd
import pandas as pd
import requests
from shapely.geometry import LineString
from shapely.ops import polygonize, unary_union

from .fetch import fetch
from .schema import ROOT

# overpass-api.de is often at capacity; the mail.ru instance answered when the others didn't (October 2026)
OVERPASS = ["https://maps.mail.ru/osm/tools/overpass/api/interpreter", "https://overpass-api.de/api/interpreter",
            "https://overpass.private.coffee/api/interpreter"]
AGENT = {"User-Agent": "road-danger research pipeline (logan-daniels.com)"}
ZENSUS = "https://www.destatis.de/static/DE/zensus/gitterdaten/Zensus2022_Bevoelkerungszahl.zip"
ZENSUS_PAGE = "https://www.zensus2022.de/DE/Ergebnisse-des-Zensus/_inhalt.html"


def overpass(q: str, dest: Path) -> dict:
    """An Overpass query, cached in `dest`, retried across public servers."""
    if dest.exists() and dest.stat().st_size > 0:
        return json.loads(dest.read_text())
    dest.parent.mkdir(parents=True, exist_ok=True)
    last = None
    for attempt in range(6):
        try:
            r = requests.post(OVERPASS[attempt % len(OVERPASS)], data={"data": q}, headers=AGENT, timeout=150)
            if r.status_code == 200 and r.text.lstrip().startswith("{"):
                dest.write_text(r.text)
                return r.json()
            last = f"HTTP {r.status_code}"
        except Exception as e:  # noqa: BLE001 (any network failure: try the next server)
            last = str(e)
        time.sleep(10 * (attempt + 1))
    raise RuntimeError(f"Overpass failed: {last}")


def _rings(members: list[dict], role: str):
    lines = [LineString([(p["lon"], p["lat"]) for p in m["geometry"]]) for m in members
             if m.get("type") == "way" and m.get("role", "") == role and len(m.get("geometry") or []) > 1]
    return unary_union(list(polygonize(unary_union(lines)))) if lines else None


def districts(ags: str, levels: tuple[str, ...], dest: Path, key: str = "de:amtlicher_gemeindeschluessel") -> gpd.GeoDataFrame:
    """Administrative relations at the given admin levels inside a municipality, as WGS84 polygons (inner rings cut out).
    The municipality is found by `key` (the Amtlicher Gemeindeschlüssel by default; Swiss cities use swisstopo:BFS_NUMMER)."""
    q = (f'[out:json][timeout:240];area["{key}"="{ags}"]["boundary"="administrative"]->.a;'
         f'relation(area.a)["boundary"="administrative"]["admin_level"~"^({"|".join(levels)})$"];out geom;')
    rows = []
    for e in overpass(q, dest).get("elements", []):
        if e.get("type") != "relation":
            continue
        shell = _rings(e.get("members", []), "outer")
        if shell is None or shell.is_empty:
            continue
        hole = _rings(e.get("members", []), "inner")
        geom = shell.difference(hole) if hole is not None and not hole.is_empty else shell
        t = e.get("tags", {})
        rows.append({"osm_id": int(e["id"]), "level": t.get("admin_level"), "name": t.get("name"), "ref": t.get("ref"), "geometry": geom})
    return gpd.GeoDataFrame(rows, geometry="geometry", crs=4326)


def census_cells() -> pd.DataFrame:
    """Populated 100 m cells of the 2022 Census (15 May 2022): centres in ETRS89-LAEA (EPSG:3035) and residents."""
    lean = ROOT / "data" / "interim" / "de" / "zensus2022_100m.parquet"
    if not lean.exists():
        z = fetch(ZENSUS, ROOT / "data" / "raw" / "de" / "Zensus2022_Bevoelkerungszahl.zip")
        with zipfile.ZipFile(z) as zf:
            name = next(n for n in zf.namelist() if "100m" in n and n.endswith(".csv"))
            d = pd.read_csv(zf.open(name), sep=";", usecols=["x_mp_100m", "y_mp_100m", "Einwohner"])
        d["Einwohner"] = pd.to_numeric(d["Einwohner"], errors="coerce").fillna(0).clip(lower=0)
        d = d[d["Einwohner"] > 0].astype({"x_mp_100m": "int32", "y_mp_100m": "int32", "Einwohner": "int32"})
        lean.parent.mkdir(parents=True, exist_ok=True)
        d.to_parquet(lean, index=False)
    return pd.read_parquet(lean)


def census_population(areas: gpd.GeoDataFrame, id_col: str = "id") -> pd.Series:
    """Census 2022 residents in each area, summing the 100 m cells whose centres fall inside it."""
    a = areas.to_crs(3035)
    x0, y0, x1, y1 = a.total_bounds
    c = census_cells()
    c = c[c["x_mp_100m"].between(x0 - 100, x1 + 100) & c["y_mp_100m"].between(y0 - 100, y1 + 100)]
    pts = gpd.GeoDataFrame(c, geometry=gpd.points_from_xy(c["x_mp_100m"], c["y_mp_100m"]), crs=3035)
    hit = gpd.sjoin(pts, a[[id_col, "geometry"]], predicate="within", how="inner")
    hit = hit[~hit.index.duplicated()]
    return hit.groupby(id_col)["Einwohner"].sum().reindex(areas[id_col]).fillna(0).astype(int)


GEOFABRIK = "https://download.geofabrik.de/europe/germany/{}-latest.osm.pbf"  # region such as "bayern/schwaben"


def districts_pbf(ags: str, levels: tuple[str, ...], region: str, dest: Path) -> gpd.GeoDataFrame:
    """The same as `districts()`, but from a Geofabrik extract, for when the Overpass servers are down (October 2026).

    The municipality is the admin_level 6 or 8 area with this Amtlicher Gemeindeschlüssel (kreisfreie Städte are
    level 6 in OSM); districts are the areas at `levels` whose representative point falls inside it. The result is
    cached in `dest`, so the extract (often 100 MB or more) can be deleted afterwards."""
    if dest.exists() and dest.stat().st_size > 0:
        return gpd.read_file(dest)
    import osmium
    from osmium.filter import TagFilter
    from shapely import wkb as swkb
    pbf = fetch(GEOFABRIK.format(region), ROOT / "data" / "raw" / "osm" / f"{region.split('/')[-1]}-latest.osm.pbf")
    fac, rows, city = osmium.geom.WKBFactory(), [], None
    admin = TagFilter(("boundary", "administrative"))
    for o in osmium.FileProcessor(str(pbf)).with_areas(admin).with_filter(admin):
        if not isinstance(o, osmium.osm.Area) or o.from_way():
            continue
        lv = o.tags.get("admin_level")
        if lv not in set(levels) | {"6", "8"}:
            continue
        try:
            geom = swkb.loads(fac.create_multipolygon(o), hex=True)
        except Exception:  # noqa: BLE001 (an area osmium can't build: skip it)
            continue
        if lv in ("6", "8") and o.tags.get("de:amtlicher_gemeindeschluessel") == ags:
            city = geom
        if lv in levels:
            rows.append({"osm_id": int(o.orig_id()), "level": lv, "name": o.tags.get("name"), "ref": o.tags.get("ref"), "geometry": geom})
    empty = gpd.GeoDataFrame({"osm_id": [], "level": [], "name": [], "ref": []}, geometry=[], crs=4326)
    if city is None or not rows:
        return empty
    g = gpd.GeoDataFrame(rows, geometry="geometry", crs=4326)
    g = g[g.representative_point().within(city)].reset_index(drop=True)
    dest.parent.mkdir(parents=True, exist_ok=True)
    g.to_file(dest, driver="GeoJSON")
    return g
