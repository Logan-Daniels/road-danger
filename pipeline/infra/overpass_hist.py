"""The same yearly OpenStreetMap measures of street design as pipeline.infra.ohsome, read from the Overpass API's
history ("attic") instead, since ohsome's API now needs a key. Overpass keeps history from September 2012, so the
snapshots run from 1 January 2013. Checked against ohsome for Cardiff (1 January 2016 and 2024): every measure agrees
to within 0.8 km (roads) or 0.2 km (the rest), and traffic-calming counts match exactly.

Each snapshot is one query per city (about 90 seconds); each year's measures by area are cached as they arrive in
data/raw/<slug>/overpass_hist/<year>.json, so a run can stop and resume. The result is written where ohsome's is,
data/interim/<slug>/infra_wards.parquet, one row per area and year, so pipeline.infra.panel reads either.

    .venv/bin/python -m pipeline.infra.overpass_hist [slug ...]
"""
from __future__ import annotations

import json
import sys
import time

import geopandas as gpd
import pandas as pd
import requests
from shapely.geometry import LineString, Point

from ..common.schema import ROOT
from .ohsome import MEASURES, out_file

API = "https://overpass-api.de/api/interpreter"
HEADERS = {"User-Agent": "road-danger (logan-daniels.com; github.com/Logan-Daniels/road-danger)", "Accept": "*/*"}
YEARS = range(2013, 2027)
ROADS = ("trunk", "primary", "secondary", "tertiary", "unclassified", "residential", "living_street")
SIDES = ("cycleway", "cycleway:both", "cycleway:left", "cycleway:right")


def query(date: str, bbox: str) -> str:
    sides = "\n ".join(f'way["{k}"~"^(track|lane)$"]({bbox});' for k in SIDES)
    return (f'[out:json][timeout:900][date:"{date}T00:00:00Z"];\n'
            f'(way["highway"~"^({"|".join(ROADS)})$"]({bbox});\n way["highway"="cycleway"]({bbox});\n {sides}\n'
            f' node["traffic_calming"]({bbox}););\nout tags geom;')


def fetch(date: str, bbox: str) -> list[dict]:
    """One snapshot. A busy server (502, 429, 504) or a dropped connection is waited out, however long it lasts, up to
    ten minutes between tries; a query the server rejects (400) stops at once, since retrying can't fix it."""
    i = 0
    while True:
        try:
            r = requests.post(API, data={"data": query(date, bbox)}, headers=HEADERS, timeout=1200)
            if r.status_code == 200:
                return r.json()["elements"]
            if r.status_code == 400:
                raise RuntimeError(f"Overpass rejected the query for {date}: {r.text[:200]}")
            why = f"HTTP {r.status_code}"
        except (requests.RequestException, ValueError) as e:
            why = type(e).__name__
        i += 1
        wait = min(60 * i, 600)
        print(f"    {date}: {why}, retrying in {wait} s", flush=True)
        time.sleep(wait)


def measures(els: list[dict], wards: gpd.GeoDataFrame) -> dict[str, dict[str, float]]:
    """Each measure by area: lengths of the ways cut to each area (km), and traffic-calming nodes in each (count)."""
    lines, points = [], []
    for e in els:
        t = e.get("tags", {})
        if e["type"] == "node":
            points.append(Point(e["lon"], e["lat"]))
            continue
        geom = e.get("geometry")
        if not geom or len(geom) < 2:
            continue
        hw, side = t.get("highway", ""), [t.get(k, "") for k in SIDES]
        flags = {"track_km": hw == "cycleway" or "track" in side, "lane_km": "lane" in side,
                 "road_km": hw in ROADS, "limit20_km": hw in ROADS and t.get("maxspeed") == "20 mph"}
        if any(flags.values()):
            lines.append({**flags, "geometry": LineString([(p["lon"], p["lat"]) for p in geom])})
    out = {m: {} for m in MEASURES}
    if lines:
        g = gpd.GeoDataFrame(lines, crs=4326).to_crs(wards.crs)
        cut = gpd.overlay(g, wards[["id", "geometry"]], how="intersection", keep_geom_type=True)
        cut["km"] = cut.length / 1000
        for m in ("track_km", "lane_km", "road_km", "limit20_km"):
            out[m] = cut[cut[m]].groupby("id")["km"].sum().round(4).to_dict()
    if points:
        p = gpd.GeoDataFrame(geometry=points, crs=4326).to_crs(wards.crs)
        out["calming_n"] = gpd.sjoin(p, wards[["id", "geometry"]], predicate="within").groupby("id").size().astype(float).to_dict()
    return out


def run(slug: str) -> None:
    wards = gpd.read_file(ROOT / "data" / "web" / slug / "areas.geojson")[["id", "geometry"]]
    wards["id"] = wards["id"].astype(str)
    wards["geometry"] = wards.geometry.make_valid()
    x0, y0, x1, y1 = wards.total_bounds
    bbox = f"{y0},{x0},{y1},{x1}"
    wards = wards.to_crs(27700)
    cache = ROOT / "data" / "raw" / slug / "overpass_hist"
    cache.mkdir(parents=True, exist_ok=True)
    for y in YEARS:
        f = cache / f"{y}.json"
        if f.exists():
            continue
        t0 = time.time()
        els = fetch(f"{y}-01-01", bbox)
        f.write_text(json.dumps(measures(els, wards)))
        print(f"  {slug} {y}: {len(els):,} elements, {time.time() - t0:.0f} s", flush=True)
        time.sleep(5)  # fair use of the public server
    rows = []
    # 2010 to 2012 repeat the 2013 snapshot, so the panel's before period (2010 to 2014) is the same for every city:
    # a constant can't show a change, so it adds nothing to the estimated effect of one
    for y in [*range(2010, YEARS[0]), *YEARS]:
        d = json.loads((cache / f"{max(y, YEARS[0])}.json").read_text())
        for k in wards["id"]:
            rows.append({"ward": k, "year": y, **{m: d.get(m, {}).get(k, 0.0) for m in MEASURES}})
    df = pd.DataFrame(rows)
    out_file(slug).parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(out_file(slug), index=False)
    print(slug, df.groupby("year")[list(MEASURES)].sum().round(0).iloc[[0, 5, -1]].to_string(), flush=True)


if __name__ == "__main__":
    for s in sys.argv[1:]:
        try:
            run(s)
        except Exception as e:  # noqa: BLE001 (report and carry on with the next city)
            print(f"{s}: FAILED: {e!r}", flush=True)
