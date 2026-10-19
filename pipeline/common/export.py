"""Exporters shared by every city: flat count arrays, yearly series, compact JSON and simplified GeoJSON."""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from .schema import MAX_WEB_FILE


def flat_counts(cas: pd.DataFrame, key: str, codes, years, users, severities, digits: int = 2) -> dict[str, list[float]]:
    """Casualties per area as flat arrays laid out year x road user x severity (see schema.flat_index).

    `cas` has one row per casualty with columns `key`, "year", "road_user" and one column per severity holding that
    person's share of it: 1 or 0, or a fraction where a source publishes adjusted severities."""
    yi, ui = {y: i for i, y in enumerate(years)}, {u: i for i, u in enumerate(users)}
    arr = {c: np.zeros((len(years), len(users), len(severities))) for c in codes}
    for (c, y, u), row in cas.groupby([key, "year", "road_user"])[list(severities)].sum().iterrows():
        if c in arr and y in yi and u in ui:
            arr[c][yi[y], ui[u]] = row.to_numpy()
    return {c: [round(float(v), digits) for v in a.ravel()] for c, a in arr.items()}


def yearly(table: pd.DataFrame, code, years, digits: int = 1) -> list[float]:
    """One value per year for one area, from a table indexed by area with one column per year. 0 means not counted."""
    if code not in table.index:
        return [0] * len(years)
    row = table.loc[code]
    return [0 if pd.isna(row.get(y)) else round(float(row.get(y)), digits) for y in years]


def compact(obj):
    """Whole-number floats become integers (smaller files); NaN or infinity is an error, never silently written."""
    if isinstance(obj, (float, np.floating)):
        obj = float(obj)
        if not math.isfinite(obj):
            raise ValueError("non-finite number in web output")
        return int(obj) if obj.is_integer() else obj
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, dict):
        return {str(k): compact(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, np.ndarray, pd.Series)):
        return [compact(v) for v in list(obj)]
    return obj


def write_json(path: Path, obj, pretty: bool = False) -> int:
    """Write compact JSON (or indented, for small human-read files) and return its size in bytes."""
    text = json.dumps(compact(obj), ensure_ascii=False, allow_nan=False,
                      indent=1 if pretty else None, separators=None if pretty else (",", ":"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    size = path.stat().st_size
    if size > MAX_WEB_FILE:
        raise ValueError(f"{path.name} is {size / 1e6:.1f} MB, over Cloudflare's 25 MiB limit per file")
    return size


def write_areas(gdf, path: Path, id_col: str, name_col: str, parent_col: str | None = None,
                tolerance: float = 15, precision: int = 5) -> int:
    """Simplified polygons with properties id, n (name) and, optionally, p (the parent area's name), in WGS84.

    `gdf` must use a projected CRS in metres; `tolerance` is the simplification distance in metres."""
    cols = {id_col: "id", name_col: "n", **({parent_col: "p"} if parent_col else {})}
    g = gdf[list(cols) + ["geometry"]].rename(columns=cols).copy()
    g["id"] = g["id"].astype(str)
    g["geometry"] = g.geometry.simplify(tolerance, preserve_topology=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    g.to_crs(4326).to_file(path, driver="GeoJSON", layer_options={"COORDINATE_PRECISION": precision})
    return path.stat().st_size


def report(folder: Path) -> float:
    """Print each web file's size and return the folder's total in MB."""
    total = 0
    for f in sorted(folder.iterdir()):
        if f.is_file():
            total += f.stat().st_size
            print(f"  {f.name}: {f.stat().st_size / 1024:,.0f} KB")
    print(f"  total {total / 1e6:.2f} MB")
    return total / 1e6


def _round_coords(c, p: int):
    if isinstance(c, (int, float)):
        return round(c, p)
    return [_round_coords(v, p) for v in c]


def write_features(gdf, path: Path, props: list[str], precision: int = 5) -> int:
    """GeoJSON whose properties may hold lists (yearly series), which GDAL's writer can't. `gdf` must be WGS84."""
    from shapely.geometry import mapping
    feats = []
    for _, r in gdf.iterrows():
        g = mapping(r.geometry)
        feats.append({"type": "Feature", "properties": {k: r[k] for k in props},
                      "geometry": {"type": g["type"], "coordinates": _round_coords(g["coordinates"], precision)}})
    return write_json(path, {"type": "FeatureCollection", "features": feats})
