"""Motor traffic on US roads from the Federal Highway Administration's Highway Performance Monitoring System (HPMS),
as published on geo.dot.gov: the road sections each state reports, with their annual average daily traffic (AADT).
States must report AADT on every federal-aid road (arterials and collectors) and may on local roads, so these are the
city's "counted roads". Vehicle-km a year = AADT x section length x 365. A year with no published layer takes the
nearest year's (the later one on a tie)."""
from __future__ import annotations

import re

import geopandas as gpd
import pandas as pd
import requests

from .fetch import UA
from .schema import ROOT

HOSTED = "https://geo.dot.gov/server/rest/services/Hosted"
CACHE = ROOT / "data" / "raw" / "us" / "hpms"
NEAR = 20  # metres: a crash this close to a counted section counts as on it
SOURCE = {"name": "Federal Highway Administration, Highway Performance Monitoring System (HPMS) road sections with AADT, via geo.dot.gov",
          "url": HOSTED, "licence": "Public domain (U.S. government work)"}
COUNTED = "arterials and major collectors, with traffic counts in the federal Highway Performance Monitoring System"
ROADS = 5  # functional systems 1 to 5 (interstates to major collectors), which states report every year; local roads come and go


def layers(st: str) -> dict[int, str]:
    r = requests.get(HOSTED, params={"f": "json"}, headers=UA, timeout=120)
    r.raise_for_status()
    out = {}
    for s in r.json()["services"]:
        m = re.search(r"HPMS_FULL_([A-Z]{2})_(\d{4})$", s["name"], re.I)
        if m and m.group(1).upper() == st.upper() and s.get("type") == "FeatureServer":
            out[int(m.group(2))] = f"https://geo.dot.gov/server/rest/services/{s['name']}/FeatureServer/0"
    return out


def sections(url: str, bbox, path) -> gpd.GeoDataFrame:
    if not path.exists():
        feats, offset = [], 0
        while True:
            for attempt in range(4):
                try:
                    r = requests.get(url + "/query", headers=UA, timeout=600, params={
                        "where": "aadt > 0", "geometry": ",".join(f"{v:.5f}" for v in bbox), "geometryType": "esriGeometryEnvelope",
                        "inSR": 4326, "spatialRel": "esriSpatialRelIntersects", "outFields": "aadt,f_system,facility_type", "outSR": 4326,
                        "f": "geojson", "resultOffset": offset, "resultRecordCount": 2000, "orderByFields": "objectid"})
                    r.raise_for_status()
                    got = r.json().get("features", [])
                    break
                except (requests.RequestException, ValueError):
                    if attempt == 3:
                        raise
            feats += got
            if len(got) < 2000:
                break
            offset += len(got)
        path.parent.mkdir(parents=True, exist_ok=True)
        gpd.GeoDataFrame.from_features(feats, crs=4326).to_file(path, driver="GeoJSON")
    return gpd.read_file(path)


def caveat(used: dict) -> str:
    ys = sorted(set(used.values()))
    first, last = ys[0], ys[-1]
    notes = []
    if min(used) < first:
        notes.append(f"years before {first} use {first}'s traffic")
    if max(used) > last:
        notes.append(f"{last + 1} onward uses {last}'s")
    held = f" No earlier layer is consistent with these, so {' and '.join(notes)}." if notes else ""
    return (f"Motor traffic is annual average daily traffic on {COUNTED}, from the Federal Highway Administration's HPMS layers for "
            f"{', '.join(map(str, ys))} (layers whose road network doesn't match the others', such as 2020's, are left out).{held} "
            f"The traffic view counts only casualties within {NEAR} m of those roads.")


def nearest(avail, y: int) -> int:
    return min(avail, key=lambda a: (abs(a - y), -a))


def traffic(areas: gpd.GeoDataFrame, st: str, years: list[int], slug: str, crs: int) -> tuple[pd.DataFrame, gpd.GeoDataFrame, dict]:
    """Million vehicle-km a year on HPMS roads in each area (index id, columns years), the latest year's sections, and
    which HPMS year stands in for each map year."""
    avail = layers(st)
    if not avail:
        raise RuntimeError(f"no HPMS layers for {st}")
    bbox = areas.to_crs(4326).total_bounds
    used = {y: nearest(avail, y) for y in years}
    nets = {}
    for a in sorted(set(used.values())):
        try:
            g = sections(avail[a], bbox, CACHE / f"{slug}_{a}.geojson").to_crs(crs)
        except requests.HTTPError as e:  # a few listed layers don't answer (Texas 2021): use the others
            if e.response is not None and (e.response.status_code == 404 or e.response.status_code >= 500):
                print(f"  HPMS {st} {a}: layer not found or failing (HTTP {e.response.status_code}), skipped")
                continue
            raise
        g["aadt"] = pd.to_numeric(g["aadt"], errors="coerce").fillna(0)
        g = g[(g.aadt > 0) & (pd.to_numeric(g["f_system"], errors="coerce") <= ROADS)]
        # some years' layers repeat a section several times: keep one of each
        nets[a] = g[~g.geometry.normalize().to_wkb().duplicated()]
    for a in sorted(avail, key=lambda a: -a):  # if every wanted layer failed, try the others, newest first
        if nets:
            break
        try:
            g = sections(avail[a], bbox, CACHE / f"{slug}_{a}.geojson").to_crs(crs)
        except requests.HTTPError:
            continue
        g["aadt"] = pd.to_numeric(g["aadt"], errors="coerce").fillna(0)
        g = g[(g.aadt > 0) & (pd.to_numeric(g["f_system"], errors="coerce") <= ROADS)]
        nets[a] = g[~g.geometry.normalize().to_wkb().duplicated()]
    if not nets:
        raise RuntimeError(f"no usable HPMS layers for {st}")
    used = {y: nearest(list(nets), y) for y in years}
    # a layer whose counted network is far longer or shorter than the others' is a different inventory, not a change
    # in traffic (the 2020 layers carry many sections twice over; San Francisco's 2019 is half missing), so it's
    # dropped and its years take the nearest kept layer's
    lengths = pd.Series({a: g.length.sum() for a, g in nets.items()})
    if len(lengths) >= 3:
        ok = lengths.between(0.75 * lengths.median(), 1.25 * lengths.median())
        nets = {a: g for a, g in nets.items() if ok[a]}
        used = {y: nearest(list(nets), y) for y in years}
    per, latest = {}, None
    for a in sorted(nets):
        g = nets[a]
        pieces = gpd.overlay(g[["aadt", "geometry"]], areas[["id", "geometry"]], how="intersection", keep_geom_type=True)
        per[a] = (pieces.aadt * pieces.length / 1000 * 365 / 1e6).groupby(pieces["id"]).sum()
        latest = g
    table = pd.DataFrame({y: per[used[y]] for y in years}).reindex(areas["id"]).fillna(0)
    return table, latest, used


def on_counted(df: pd.DataFrame, lon: str, lat: str, links: gpd.GeoDataFrame, crs: int) -> pd.Series:
    """Whether each row's location lies within NEAR metres of a counted section."""
    pts = gpd.GeoDataFrame(index=df.index, geometry=gpd.points_from_xy(df[lon], df[lat]), crs=4326).to_crs(crs)
    near = gpd.sjoin_nearest(pts, links[["geometry"]], how="left", max_distance=NEAR, distance_col="d")
    return near.groupby(level=0).d.min().notna().reindex(df.index, fill_value=False)
