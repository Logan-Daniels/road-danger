"""Road-by-road danger for British cities: each DfT count point's stretch of road, rebuilt from OS Open Roads,
with the STATS19 collisions on that stretch, so every counted road gets a rate for its own traffic.

1. Motorway and A-road links from OS Open Roads, clipped to the city, without slip roads.
2. Each link goes to the nearest DfT count point on the same road number (within 3 km of the link's midpoint).
   The links assigned to one count point make up its stretch.
3. Collisions whose first road is a numbered motorway or A road go to the nearest link with that number
   (within 50 m), and so to a stretch.
4. Traffic on a stretch is the count point's annual average daily flow x the stretch's length x 365. Length counts
   single and collapsed dual carriageways in full and each half of a separately mapped dual carriageway at half its
   length, and leaves out roundabouts, so that it measures road length rather than carriageway length.
"""
from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd

from .exposure import aadf_to_mkm, eb_rates
from .fetch import fetch
from .schema import RAW

OPROAD = RAW / "gb" / "oproad_gb_shp.zip"
OPROAD_URL = "https://api.os.uk/downloads/v1/products/OpenRoads/downloads?area=GB&format=ESRI%C2%AE+Shapefile&redirect"
LINK_COLS = ["identifier", "class", "roadNumber", "formOfWay", "length"]
STRETCH_M, COLLISION_M = 3000, 50
LENGTH_WEIGHT = {"Single Carriageway": 1.0, "Collapsed Dual Carriageway": 1.0, "Dual Carriageway": 0.5,
                 "Roundabout": 0.0, "Shared Use Carriageway": 1.0, "Traffic Island Link": 0.0,
                 "Traffic Island Link At Junction": 0.0, "Guided Busway": 0.0}


def road_links(tiles: list[str], boundary) -> gpd.GeoDataFrame:
    """Motorway and A-road links (not slip roads) from OS Open Roads, clipped to `boundary` (EPSG:27700)."""
    fetch(OPROAD_URL, OPROAD)
    parts = [gpd.read_file(f"/vsizip/{OPROAD}/data/{t}_RoadLink.shp", columns=LINK_COLS,
                           where="class IN ('Motorway', 'A Road') AND formOfWay <> 'Slip Road'") for t in tiles]
    g = pd.concat(parts, ignore_index=True).drop_duplicates("identifier")
    g = gpd.GeoDataFrame(g, geometry="geometry", crs=parts[0].crs).to_crs(27700)
    g = gpd.clip(g, boundary).explode(index_parts=False)
    g = g[(g.geom_type == "LineString") & (g.geometry.length > 0)].reset_index(drop=True)
    g["road"] = g["roadNumber"].str.replace(" ", "").str.upper()
    g["km"] = g.geometry.length / 1000 * g["formOfWay"].map(LENGTH_WEIGHT).fillna(1.0)
    return g


def count_points(aadf: pd.DataFrame) -> gpd.GeoDataFrame:
    """One point per DfT count point, at its latest position, with its road number and local authority."""
    last = aadf.sort_values("year").groupby("count_point_id").last().reset_index()
    last["road"] = last["road_name"].str.replace(" ", "").str.upper()
    return gpd.GeoDataFrame(last[["count_point_id", "road", "local_authority_name", "link_length_km"]],
                            geometry=gpd.points_from_xy(last["easting"], last["northing"]), crs=27700)


def _nearest_by_road(left: gpd.GeoDataFrame, right: gpd.GeoDataFrame, key: str, cols: list[str], max_m: float):
    out = []
    for road, part in left.groupby("road"):
        cand = right[right["road"] == road]
        if len(cand):
            j = gpd.sjoin_nearest(part[[key, "geometry"]], cand[cols + ["geometry"]], how="inner",
                                  max_distance=max_m, distance_col="d")
            out.append(j.sort_values("d").drop_duplicates(key)[[key, *cols, "d"]])
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame(columns=[key, *cols, "d"])


def stretches(links: gpd.GeoDataFrame, cps: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Assign links to the nearest count point on the same road, then dissolve them into one stretch each."""
    mids = links[["identifier", "road"]].copy()
    mids = gpd.GeoDataFrame(mids, geometry=links.geometry.interpolate(0.5, normalized=True), crs=27700)
    mids["identifier"] = mids["identifier"] + "#" + mids.index.astype(str)  # clipped links can split into parts
    links = links.assign(identifier=mids["identifier"].values)
    a = _nearest_by_road(mids, cps, "identifier", ["count_point_id"], STRETCH_M)
    links = links.merge(a[["identifier", "count_point_id"]], on="identifier", how="inner")
    return links


def match_collisions(col: pd.DataFrame, links: gpd.GeoDataFrame) -> pd.DataFrame:
    """Collisions on a numbered motorway or A road, matched to the nearest link with the same number."""
    c = col[col["first_road_class"].isin([1, 2, 3]) & (col["first_road_number"] > 0)].copy()
    num = c["first_road_number"].astype(int).astype(str)
    c["road"] = np.select([c["first_road_class"] == 1, c["first_road_class"] == 2], ["M" + num, "A" + num + "(M)"], "A" + num)
    pts = gpd.GeoDataFrame(c[["collision_index", "road"]],
                           geometry=gpd.points_from_xy(c["location_easting_osgr"], c["location_northing_osgr"]), crs=27700)
    return _nearest_by_road(pts, links, "collision_index", ["count_point_id"], COLLISION_M)


def build(col: pd.DataFrame, cas: pd.DataFrame, aadf: pd.DataFrame, boundary, tiles: list[str], years: list[int]):
    """Stretches with yearly traffic, casualties and collisions. Returns (stretches, per-link table, checks).

    `col`: collisions with collision_index, year, location_easting_osgr, location_northing_osgr, first_road_class and
    first_road_number. `cas`: casualties with collision_index, year, fatal, serious, slight. `aadf`: the city's
    major-road count point rows."""
    links = road_links(tiles, boundary)
    cps = count_points(aadf)
    links = stretches(links, cps)
    hit = match_collisions(col, links)
    yi = {y: i for i, y in enumerate(years)}
    n = len(years)

    length = links.groupby("count_point_id")["km"].sum()
    flow = aadf.groupby(["count_point_id", "year"])["all_motor_vehicles"].mean().unstack().reindex(columns=years)
    t = pd.DataFrame(aadf_to_mkm(flow.to_numpy(), length.reindex(flow.index).fillna(0).to_numpy()[:, None]),
                     index=flow.index, columns=years).fillna(0)
    col_y = col.set_index("collision_index")["year"]
    hit["year"] = hit["collision_index"].map(col_y)
    x = hit.groupby(["count_point_id", "year"]).size().unstack(fill_value=0).reindex(columns=years, fill_value=0)
    ch = cas.merge(hit[["collision_index", "count_point_id"]], on="collision_index", how="inner")
    sev = {k: ch.groupby(["count_point_id", "year"])[k].sum().unstack(fill_value=0).reindex(columns=years, fill_value=0)
           for k in ("fatal", "serious", "slight")}

    geo = links.dissolve(by="count_point_id", as_index=False)[["count_point_id", "geometry"]]
    geo = geo.merge(cps.drop(columns="geometry"), on="count_point_id", how="left")
    geo = geo[geo["count_point_id"].isin(t.index[(t > 0).any(axis=1)])].reset_index(drop=True)
    geo["km"] = geo["count_point_id"].map(length).round(3)
    arr = lambda table, cp, d: [round(float(v), d) for v in (table.loc[cp] if cp in table.index else np.zeros(n))]
    geo["t"] = [arr(t, cp, 2) for cp in geo["count_point_id"]]
    geo["x"] = [arr(x, cp, 0) for cp in geo["count_point_id"]]
    for k, short in (("fatal", "f"), ("serious", "s"), ("slight", "l")):
        geo[short] = [arr(sev[k], cp, 2) for cp in geo["count_point_id"]]

    major = col["first_road_class"].isin([1, 2, 3])
    checks = {
        "links": int(len(links)), "stretches": int(len(geo)), "count_points": int(len(cps)),
        "road_km": round(float(length.reindex(geo["count_point_id"]).sum()), 1),
        "dft_link_km": round(float(geo["link_length_km"].sum()), 1),
        "major_collisions": int(major.sum()), "matched_collisions": int(len(hit)),
        "matched_share": round(len(hit) / max(int(major.sum()), 1) * 100, 1),
        "median_match_m": round(float(hit["d"].median()), 1),
    }
    return geo, checks


def period_rates(geo: gpd.GeoDataFrame, years: list[int], y0: int, y1: int) -> pd.DataFrame:
    """Rates per 100 million vehicle-km for one period, using only the years each stretch was counted, raw and
    shrunk by empirical Bayes across all stretches."""
    idx = [years.index(y) for y in range(y0, y1 + 1)]
    rows = []
    for _, r in geo.iterrows():
        ok = [i for i in idx if r["t"][i] > 0]
        tt = sum(r["t"][i] for i in ok)
        ksi = sum(r["f"][i] + r["s"][i] for i in ok)
        rows.append({"count_point_id": r["count_point_id"], "years": len(ok), "mvkm": tt / max(len(ok), 1),
                     "ksi": ksi / max(len(ok), 1), "collisions": sum(r["x"][i] for i in ok) / max(len(ok), 1),
                     "_t": tt, "_k": ksi, "_x": sum(r["x"][i] for i in ok)})
    p = pd.DataFrame(rows, columns=["count_point_id", "years", "mvkm", "ksi", "collisions", "_t", "_k", "_x"])  # may be empty
    p["ksi_rate"] = np.where(p["_t"] > 0, p["_k"] / p["_t"] * 100, np.nan)
    p["collision_rate"] = np.where(p["_t"] > 0, p["_x"] / p["_t"] * 100, np.nan)
    p["ksi_rate_eb"] = eb_rates(p["_k"], p["_t"], 100)
    p["collision_rate_eb"] = eb_rates(p["_x"], p["_t"], 100)
    return p.drop(columns=["_t", "_k", "_x"])
