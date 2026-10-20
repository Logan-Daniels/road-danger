"""Canada: census tract and municipal boundaries (Statistics Canada's ArcGIS service) and 2021 Census populations
(Statistics Canada's Web Data Service full tables; the www12 site refuses automated downloads)."""
from __future__ import annotations

import io
import json
import zipfile

import geopandas as gpd
import pandas as pd
import requests

from .fetch import UA, fetch, get_json
from .schema import dirs

GEO = "https://geo.statcan.gc.ca/geo_wa/rest/services/2021/Cartographic_boundary_files/MapServer"
WDS = "https://www150.statcan.gc.ca/t1/wds/rest/getFullTableDownloadCSV/{}/en"
CT, CSD = 11, 9


def layer(n: int, where: str, page: int = 150) -> gpd.GeoDataFrame:
    """Every feature of a Statistics Canada boundary layer matching `where`, page by page, in WGS84. The server
    sometimes fails on a page of large polygons, so a failing page is retried in smaller pieces."""
    import time
    feats, offset, size = [], 0, page
    while True:
        try:
            r = requests.get(f"{GEO}/{n}/query", headers=UA, timeout=300, params={
                "where": where, "outFields": "*", "f": "geojson", "outSR": 4326, "resultOffset": offset,
                "resultRecordCount": size, "maxAllowableOffset": 0.00005})  # about 5 m
            r.raise_for_status()
        except requests.HTTPError:
            if size <= 5:
                raise
            size = max(size // 3, 5)
            time.sleep(2)
            continue
        got = r.json().get("features", [])
        feats += got
        if len(got) < size and size == page:
            break
        if not got:
            break
        offset += len(got)
        size = page
    return gpd.GeoDataFrame.from_features(feats, crs=4326)


def population(table: str) -> pd.Series:
    """2021 Census population by DGUID from a Statistics Canada full table (98100015 tracts, 98100002 municipalities)."""
    raw, _, _ = dirs("ca", web=False)
    z = fetch(get_json(WDS.format(table))["object"], raw / f"{table}-eng.zip")
    with zipfile.ZipFile(z) as f:
        name = next(n for n in f.namelist() if n.endswith(".csv") and "MetaData" not in n)
        df = pd.read_csv(io.BytesIO(f.read(name)), dtype=str, encoding="utf-8-sig")
    col = next(c for c in df.columns if c.lower().startswith("population and dwelling counts") and "Population, 2021" in c)
    return pd.to_numeric(df.set_index("DGUID")[col], errors="coerce").dropna()  # census tables are wide: one column each


def city_tracts(csduid: str, cmauid: str, crs: int) -> tuple[gpd.GeoDataFrame, gpd.GeoDataFrame, int]:
    """Census tracts whose interior point lies inside a municipality, with 2021 populations, the municipality, and
    the municipality's 2021 population."""
    raw, _, _ = dirs("ca", web=False)
    f = raw / f"tracts_{cmauid}.geojson"
    if not f.exists():
        layer(CT, f"CTUID LIKE '{cmauid}%'").to_file(f, driver="GeoJSON")  # a tract's ID starts with its CMA's
    cf = raw / f"csd_{csduid}.geojson"
    if not cf.exists():
        layer(CSD, f"CSDUID = '{csduid}'").to_file(cf, driver="GeoJSON")
    city = gpd.read_file(cf).to_crs(crs)
    t = gpd.read_file(f).to_crs(crs)
    t = t[t.representative_point().within(city.union_all()).values].copy()
    pop = population("98100015")
    t["resident"] = t["DGUID"].map(pop).fillna(0)
    return t, city, int(population("98100002")[city["DGUID"].iloc[0]])
