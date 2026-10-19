"""London's road-by-road map: KSI and collisions per 100 million vehicle-km on every counted stretch of
motorway and A road (see pipeline/common/gb_links.py for the method). Run after build.py.

    .venv/bin/python -m pipeline.cities.london.links [--png /tmp/links.png]
"""
from __future__ import annotations

import sys

import geopandas as gpd
import pandas as pd

from ...common import dft, gb_links, stats19
from ...common.export import write_features, write_json
from ...common.schema import ROOT, SCHEMA_VERSION, dirs

SLUG = "london"
TILES = ["TQ", "TL"]
PERIODS = [(2022, 2025), (2015, 2019)]
ARCGIS = ROOT / "arcgis"


def main(png: str | None = None) -> None:
    raw, interim, web = dirs(SLUG)
    wards = gpd.read_file(raw / "boundaries" / "wards_2011.shp")
    wards = wards.set_crs(27700) if wards.crs is None else wards.to_crs(27700)
    col = pd.read_parquet(interim / "collisions.parquet").merge(stats19.collisions(forces=[1, 48], columns=[
        "collision_index", "location_easting_osgr", "location_northing_osgr", "first_road_class", "first_road_number"]),
        on="collision_index", how="left")
    cas = pd.read_parquet(interim / "casualties.parquet")
    years = list(range(2010, int(cas["year"].max()) + 1))
    a = dft.aadf()
    a = a[(a["region_name"] == "London") & (a["road_type"] == "Major") & a["year"].between(years[0], years[-1])]
    geo, checks = gb_links.build(col, cas, a, wards.union_all(), TILES, years)

    out = geo.rename(columns={"count_point_id": "id", "road": "n", "local_authority_name": "p"})
    out["id"] = out["id"].astype(str)
    out["geometry"] = out.geometry.simplify(5)
    out = out.to_crs(4326)
    size = write_features(out, web / "links.geojson", ["id", "n", "p", "km", "t", "x", "f", "s", "l"])

    # Period rates, for the ArcGIS layer and for any numbers quoted in the write-up
    rates = {p: gb_links.period_rates(geo, years, *p) for p in PERIODS}
    arc = geo[["count_point_id", "road", "local_authority_name", "km", "geometry"]].rename(
        columns={"count_point_id": "count_point", "local_authority_name": "borough", "km": "length_km"})
    for (y0, y1), p in rates.items():
        tag = f"{y0}_{str(y1)[2:]}"
        p = p.set_index("count_point_id")
        for c in ("years", "mvkm", "ksi", "collisions", "ksi_rate", "ksi_rate_eb", "collision_rate", "collision_rate_eb"):
            arc[f"{c}_{tag}"] = arc["count_point"].map(p[c]).round(3)
    ARCGIS.mkdir(exist_ok=True)
    arc.to_crs(4326).to_file(ARCGIS / "london_links.geojson", driver="GeoJSON", layer_options={"COORDINATE_PRECISION": 6})

    y0, y1 = PERIODS[0]
    p = rates[PERIODS[0]].merge(geo[["count_point_id", "road", "local_authority_name", "km"]], on="count_point_id")
    counted = p[p["years"] > 0]
    pooled = lambda num: round(float((counted[num] * counted["years"]).sum() / (counted["mvkm"] * counted["years"]).sum() * 100), 2)
    top = counted.sort_values("ksi_rate_eb", ascending=False).head(10)
    summary = {
        "schema": SCHEMA_VERSION, "slug": SLUG, "years": [y0, y1], "checks": checks,
        "pooled": {"ksi_per_100m_vkm": pooled("ksi"), "collisions_per_100m_vkm": pooled("collisions"),
                   "mvkm_a_year": round(float(counted["mvkm"].sum()), 0), "stretches": int(len(counted))},
        "top_ksi": [{"id": str(r.count_point_id), "road": r.road, "borough": r.local_authority_name, "km": round(r.km, 2),
                     "mvkm": round(r.mvkm, 1), "ksi": round(r.ksi, 2), "rate": round(r.ksi_rate, 1), "rate_eb": round(r.ksi_rate_eb, 1)}
                    for r in top.itertuples()],
    }
    write_json(web / "links_summary.json", summary, pretty=True)
    print(checks)
    print(f"links.geojson: {size / 1024:,.0f} KB; {summary['pooled']}")
    print(pd.DataFrame(summary["top_ksi"]).to_string(index=False))

    if png:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        g = geo.merge(rates[PERIODS[0]][["count_point_id", "ksi_rate_eb"]], on="count_point_id")
        fig, ax = plt.subplots(figsize=(12, 9), dpi=110)
        wards.boundary.plot(ax=ax, color="#dddddd", linewidth=0.3)
        g.plot(ax=ax, column="ksi_rate_eb", cmap="YlOrRd", scheme=None, linewidth=1.4, legend=True,
               vmin=g["ksi_rate_eb"].quantile(0.05), vmax=g["ksi_rate_eb"].quantile(0.95))
        ax.set_axis_off()
        ax.set_title(f"KSI per 100 million vehicle-km, {y0} to {y1} (empirical Bayes)")
        fig.savefig(png, bbox_inches="tight")


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--png") + 1] if "--png" in sys.argv else None)
