"""United States: census tracts and city limits (Census Bureau cartographic boundary files), ACS 5-year residents
and people who walk to work by tract, and 2020 Census city populations (Census API, with a key if keys.env has one)."""
from __future__ import annotations

import geopandas as gpd
import pandas as pd

from .fetch import fetch, get_json, keys
from .schema import dirs

GENZ = "https://www2.census.gov/geo/tiger/GENZ2023/shp"
API = "https://api.census.gov/data"
ACS_YEAR = 2023  # the 2019 to 2023 ACS 5-year estimates


def _key() -> dict:
    k = keys().get("CENSUS_API_KEY")
    return {"key": k} if k else {}


def boundary_file(kind: str, state: str) -> gpd.GeoDataFrame:
    """A Census cartographic boundary file (1:500,000) for one state: kind is 'tract' or 'place'."""
    raw, _, _ = dirs("us", web=False)
    z = fetch(f"{GENZ}/cb_2023_{state}_{kind}_500k.zip", raw / f"cb_2023_{state}_{kind}_500k.zip")
    return gpd.read_file(f"zip://{z}")


def city_tracts(state: str, place: str, crs: int) -> tuple[gpd.GeoDataFrame, gpd.GeoDataFrame]:
    """Census tracts whose interior point lies inside a city's limits, and the city limits, in a metric CRS."""
    city = boundary_file("place", state)
    city = city[city["PLACEFP"] == place].to_crs(crs)
    t = boundary_file("tract", state).to_crs(crs)
    t = t[t.representative_point().within(city.union_all()).values].copy()
    return t.rename(columns={"GEOID": "id"}), city


def acs_tracts(state: str, counties: list[str]) -> pd.DataFrame:
    """ACS 5-year residents (B01003) and people who walk to work (B08301_019) for every tract in the given counties."""
    rows = []
    for county in counties:
        d = get_json(f"{API}/{ACS_YEAR}/acs/acs5", {"get": "B01003_001E,B08301_019E", "for": "tract:*",
                                                   "in": [f"state:{state}", f"county:{county}"], **_key()})
        rows += [dict(zip(d[0], r)) for r in d[1:]]
    df = pd.DataFrame(rows)
    df["id"] = df["state"] + df["county"] + df["tract"]
    return df.set_index("id")[["B01003_001E", "B08301_019E"]].astype(int).rename(
        columns={"B01003_001E": "resident", "B08301_019E": "walk"})


def census_2020(state: str, place: str) -> int:
    """A city's population in the 2020 Census (P.L. 94-171 redistricting data, P1_001N)."""
    d = get_json(f"{API}/2020/dec/pl", {"get": "P1_001N,NAME", "for": f"place:{place}", "in": f"state:{state}", **_key()})
    return int(d[1][0])
