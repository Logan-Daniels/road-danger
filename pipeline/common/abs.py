"""Australian Bureau of Statistics helpers: 2021 SA2 units inside a local government area, from the ABS's ArcGIS
services, and the latest estimated resident population by SA2, from the ABS Data API (no key needed). The ERP file
covers every SA2 in Australia and is shared by all Australian cities in data/raw/au/."""
from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import pandas as pd
import requests

from .fetch import UA
from .schema import ROOT

ASGS = "https://geo.abs.gov.au/arcgis/rest/services/ASGS2021"
ERP = "https://data.api.abs.gov.au/rest/data/ABS,ABS_ANNUAL_ERP_ASGS2021,1.2.0/all"
ERP_FILE = ROOT / "data" / "raw" / "au" / "erp_sa2.csv"


def layer(name: str, params: dict) -> gpd.GeoDataFrame:
    r = requests.get(f"{ASGS}/{name}/MapServer/0/query", headers=UA, timeout=300,
                     params={"outFields": "*", "f": "geojson", "outSR": 4326, "maxAllowableOffset": 0.00005, **params})
    r.raise_for_status()
    return gpd.GeoDataFrame.from_features(r.json()["features"], crs=4326)


def sa2_in_lga(path: Path, lga_name: str, crs: int) -> gpd.GeoDataFrame:
    """The SA2s whose interior point lies inside the named 2021 LGA, with columns id and name, in the given CRS."""
    if not path.exists():
        lga = layer("LGA", {"where": f"LGA_NAME_2021 = '{lga_name}'"}).to_crs(crs)
        x0, y0, x1, y1 = lga.to_crs(4326).total_bounds
        sa = layer("SA2", {"where": "1=1", "geometry": f"{x0},{y0},{x1},{y1}", "geometryType": "esriGeometryEnvelope", "inSR": 4326,
                           "spatialRel": "esriSpatialRelIntersects"}).to_crs(crs)
        sa[sa.representative_point().within(lga.union_all()).values].to_crs(4326).to_file(path, driver="GeoJSON")
    z = gpd.read_file(path).to_crs(crs)
    code = next(c for c in z.columns if c.lower() == "sa2_code_2021")
    name = next(c for c in z.columns if c.lower() == "sa2_name_2021")
    z["id"], z["name"] = z[code].astype(str), z[name]
    return z


def erp_sa2(codes: list[str]) -> tuple[pd.Series, int]:
    """Each SA2's estimated resident population in the latest year published, and that year."""
    if not ERP_FILE.exists():
        ERP_FILE.parent.mkdir(parents=True, exist_ok=True)
        r = requests.get(ERP, params={"startPeriod": 2023}, headers={**UA, "Accept": "application/vnd.sdmx.data+csv;labels=both"}, timeout=600)
        r.raise_for_status()
        ERP_FILE.write_bytes(r.content)
    e = pd.read_csv(ERP_FILE, dtype=str)
    col = lambda prefix: next(c for c in e.columns if c.startswith(prefix))
    region, kind, period, value = col("ASGS_2021"), col("REGION_TYPE"), col("TIME_PERIOD"), col("OBS_VALUE")
    keep = e[kind].str.startswith("SA2") & e[col("MEASURE")].str.startswith("ERP")
    e = e[keep].assign(code=lambda d: d[region].str.split(":").str[0].str.strip(), year=lambda d: d[period].str[:4].astype(int),
                       value=lambda d: pd.to_numeric(d[value], errors="coerce"))
    latest = int(e.year.max())
    return e[e.year == latest].set_index("code").value.reindex(codes).fillna(0), latest
