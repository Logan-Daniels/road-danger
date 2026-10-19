"""Matching collision points to small areas."""
from __future__ import annotations

import geopandas as gpd
import pandas as pd


def points_in_areas(df: pd.DataFrame, x: str, y: str, crs, areas: gpd.GeoDataFrame, keep: list[str],
                    edge_m: float = 100) -> tuple[pd.DataFrame, int]:
    """Add the columns `keep` from the area each point falls in: strictly inside, or else the nearest area
    within `edge_m` metres (points on a boundary or just off the coast). `areas` must use a projected CRS
    in metres; keep[0] should be the area id. Returns the matched rows and the number left unmatched."""
    pts = gpd.GeoDataFrame(df, geometry=gpd.points_from_xy(df[x], df[y]), crs=crs).to_crs(areas.crs)
    a = areas[keep + ["geometry"]]
    j = gpd.sjoin(pts, a, how="left", predicate="within").drop(columns="index_right")
    j = j[~j.index.duplicated()]
    miss = j[keep[0]].isna()
    if miss.any():
        near = gpd.sjoin_nearest(pts[miss.values], a, how="inner", max_distance=edge_m).drop(columns="index_right")
        near = near[~near.index.duplicated()]
        j.loc[near.index, keep] = near[keep].values
    unmatched = int(j[keep[0]].isna().sum())
    return pd.DataFrame(j.dropna(subset=[keep[0]]).drop(columns="geometry")), unmatched
