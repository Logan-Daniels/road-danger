"""The population-weighted centre of every country, for opening the map on a city near the visitor.

Natural Earth's populated places (public domain) give each city or town a location and population; each country's
centre is their population-weighted mean, averaged on the sphere so countries that cross 180 degrees work.
Writes data/web/country_centroids.json, keyed by ISO 3166-1 alpha-2 code (the code Cloudflare reports).

    .venv/bin/python -m pipeline.centroids
"""
from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd

from .common.export import write_json
from .common.fetch import fetch
from .common.schema import RAW, WEB

URL = "https://naciscdn.org/naturalearth/10m/cultural/ne_10m_populated_places_simple.zip"
FIX = {"FRA": "FR", "NOR": "NO", "KOS": "XK", "SOL": "SO", "CYN": "CY", "SAH": "EH"}  # Natural Earth leaves these at -99


def main() -> None:
    z = fetch(URL, RAW / "world" / "ne_10m_populated_places_simple.zip")
    g = pd.DataFrame(gpd.read_file(f"zip://{z}").drop(columns="geometry"))
    code = g["iso_a2"].astype(str).str.upper()
    code = code.where(code.str.fullmatch(r"[A-Z]{2}"), g["adm0_a3"].map(FIX))
    g = g.assign(code=code)[code.notna() & (g["pop_max"] > 0)]
    lat, lon, w = np.radians(g["latitude"]), np.radians(g["longitude"]), g["pop_max"].astype(float)
    v = pd.DataFrame({"code": g["code"], "x": w * np.cos(lat) * np.cos(lon), "y": w * np.cos(lat) * np.sin(lon),
                      "z": w * np.sin(lat)}).groupby("code")[["x", "y", "z"]].sum()
    clat = np.degrees(np.arctan2(v["z"], np.hypot(v["x"], v["y"])))
    clon = np.degrees(np.arctan2(v["y"], v["x"]))
    out = {c: [round(float(a), 2), round(float(b), 2)] for c, a, b in zip(v.index, clat, clon)}
    write_json(WEB / "country_centroids.json", {
        "source": "Natural Earth 1:10m populated places (public domain), weighted by pop_max", "url": URL,
        "centroids": dict(sorted(out.items()))})
    print(f"country_centroids.json: {len(out)} countries; GB {out.get('GB')}, CA {out.get('CA')}, US {out.get('US')}, "
          f"FR {out.get('FR')}, RU {out.get('RU')}, NZ {out.get('NZ')}")


if __name__ == "__main__":
    main()
