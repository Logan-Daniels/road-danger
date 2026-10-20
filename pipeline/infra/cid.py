"""Check OpenStreetMap's London cycle tracks and lanes against TfL's Cycling Infrastructure Database (CID), a survey
of every street in London from 2017 to 2019, ward by ward.

The CID draws a line for each side of the road that has a lane or one-way track; OSM often tags both sides on the
road itself, which ohsome measures once. So totals aren't like for like, and the useful test is whether the two rank
wards the same way. OSM is taken at 1 January 2019, in the middle of the survey.

    .venv/bin/python -m pipeline.infra.cid
"""
from __future__ import annotations

import json

import geopandas as gpd
import pandas as pd
import requests

from ..common.fetch import UA
from ..common.schema import ROOT

URL = "https://cycling.data.tfl.gov.uk/CyclingInfrastructure/data/lines/cycle_lane_track.json"
RAW = ROOT / "data" / "raw" / "london" / "cid" / "cycle_lane_track.json"
OUT = ROOT / "data" / "web" / "london" / "cid_check.json"
YEAR = 2019


def categorise(f: pd.DataFrame) -> pd.Series:
    t = lambda k: f[k].astype(str).str.upper().eq("TRUE")
    on = t("CLT_CARR")
    sep = t("CLT_SEGREG") | t("CLT_STEPP")
    light = t("CLT_PARSEG") & ~sep
    off = ~on & ~sep & ~light
    lane = on & (t("CLT_MANDAT") | t("CLT_ADVIS")) & ~sep & ~light
    return pd.Series(pd.NA, index=f.index, dtype="object").mask(sep, "separated").mask(light, "light").mask(off, "off_road").mask(lane, "lane").fillna("other")


def main() -> None:
    if not RAW.exists():
        RAW.parent.mkdir(parents=True, exist_ok=True)
        r = requests.get(URL, headers=UA, timeout=600)
        r.raise_for_status()
        RAW.write_bytes(r.content)
    cid = gpd.read_file(RAW).to_crs(27700)
    cid["kind"] = categorise(cid)
    dates = pd.to_datetime(cid.SVDATE, errors="coerce")
    dates = dates[dates.dt.year.between(2015, 2021)]  # a few survey dates are typos (one reads 6482)
    survey = [dates.min().strftime("%Y-%m"), dates.max().strftime("%Y-%m"), round(float(dates.dt.year.between(2017, 2019).mean() * 100), 1)]
    wards = gpd.read_file(ROOT / "data" / "web" / "london" / "areas.geojson").to_crs(27700)[["id", "geometry"]]
    pieces = gpd.overlay(cid[["kind", "geometry"]], wards, how="intersection", keep_geom_type=True)
    pieces["km"] = pieces.length / 1000
    km = pieces.pivot_table(index="id", columns="kind", values="km", aggfunc="sum").reindex(wards["id"]).fillna(0)
    osm = pd.read_parquet(ROOT / "data" / "interim" / "london" / "infra_wards.parquet")
    osm = osm[osm.year == YEAR].set_index("ward")[["track_km", "lane_km", "road_km"]].reindex(km.index).fillna(0)
    d = km.join(osm)
    d["cid_track"] = d.get("separated", 0) + d.get("light", 0) + d.get("off_road", 0)
    d["cid_onroad_track"] = d.get("separated", 0) + d.get("light", 0)
    rank = lambda a, b: round(float(d[a].corr(d[b], method="spearman")), 2)
    per = lambda a, b: round(float((d[a] / d.road_km).corr(d[b] / d.road_km, method="spearman")), 2)
    out = {
        "osm_year": YEAR, "survey": survey, "wards": int(len(d)),
        "cid_km": {k: round(float(km[k].sum()), 1) for k in km.columns},
        "osm_km": {"track": round(float(d.track_km.sum()), 1), "lane": round(float(d.lane_km.sum()), 1)},
        "rank_correlation": {
            "track_vs_all_separated_and_off_road": rank("track_km", "cid_track"),
            "track_vs_on_road_separated": rank("track_km", "cid_onroad_track"),
            "lane_vs_painted_lanes": rank("lane_km", "lane"),
            "track_per_road_km_vs_all_separated_and_off_road": per("track_km", "cid_track"),
            "lane_per_road_km_vs_painted_lanes": per("lane_km", "lane"),
        },
        "definitions": {"separated": "CLT_SEGREG or CLT_STEPP", "light": "CLT_PARSEG, not fully segregated or stepped",
                        "off_road": "off carriageway (CLT_CARR false), not segregated", "lane": "on carriageway, mandatory or advisory, not segregated",
                        "other": "on carriageway, shared (such as bus lanes) or otherwise unmarked"},
        "source": {"name": "Transport for London, Cycling Infrastructure Database", "url": "https://cycling.data.tfl.gov.uk/"},
    }
    OUT.write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1)[:1800])


if __name__ == "__main__":
    main()
