"""Shared builder for US cities: injured people (or crash-level counts by road user) placed in census tracts inside
the city limits, or in larger zones made of whole tracts, with ACS residents and people who walk to work, and the 2020
Census population for the headline. Each city's module downloads its data, maps it to our groups and calls build()."""
from __future__ import annotations

import geopandas as gpd
import pandas as pd

from ..common import hpms, lodes, us
from ..common.export import flat_counts, report, write_areas, write_json
from ..common.geo import points_in_areas
from ..common.schema import SCHEMA_VERSION, USERS, dirs
from ..common.summary import summarize

ACS = f"{us.ACS_YEAR - 4} to {us.ACS_YEAR} American Community Survey"
CENSUS_SOURCE = {"name": f"U.S. Census Bureau: 2020 Census, ACS {ACS} 5-year estimates (B01003, B08301) and 2023 cartographic boundary files",
                 "url": "https://www.census.gov/data/developers.html", "licence": "Public domain (U.S. government work)"}


def melt(df: pd.DataFrame, counts: dict[str, dict[str, str]]) -> pd.DataFrame:
    """Crash-level counts to one row per crash and road user. `counts` maps each road user to {severity: column}."""
    parts = []
    for user, cols in counts.items():
        part = df[["year", "lat", "lon"]].copy()
        part["road_user"] = user
        for sev, col in cols.items():
            part[sev] = pd.to_numeric(df[col], errors="coerce").fillna(0)
        parts.append(part[part[list(cols)].sum(axis=1) > 0])
    return pd.concat(parts, ignore_index=True)


def build(cfg: dict, people: pd.DataFrame, severities: list[str], zones: gpd.GeoDataFrame | None = None,
          totals: pd.DataFrame | None = None) -> None:
    """`people`: one row per person (or per crash and road user) with year, lat, lon, road_user and a count column for
    each severity. `zones` (optional): polygons with zid, name and p, each made of whole tracts, mapped instead of tracts.
    `totals` (optional): every person, located or not, for the city's headline figures."""
    slug = cfg["slug"]
    _, _, web = dirs(slug)
    tracts, _ = us.city_tracts(cfg["state"], cfg["place"], cfg["crs"])
    tracts = tracts.join(us.acs_tracts(cfg["state"], cfg["counties"]), on="id")
    jobs, lyear = lodes.tract_jobs(cfg["state"])
    tracts["workday"] = lodes.workday(tracts.set_index("id")["resident"], jobs).values
    if zones is not None:
        z = zones.to_crs(cfg["crs"])
        pts = gpd.GeoDataFrame(tracts[["resident", "walk", "workday"]], geometry=tracts.representative_point(), crs=cfg["crs"])
        pop = gpd.sjoin(pts, z[["zid", "geometry"]], how="inner", predicate="within").groupby("zid")[["resident", "walk", "workday"]].sum()
        areas = z[z["zid"].isin(pop.index)].rename(columns={"zid": "id"}).join(pop, on="id")
        label = cfg["zone_label"]
    else:
        areas = tracts.assign(name=tracts["NAMELSAD"].str.replace("Census Tract", "Tract", regex=False))
        label = "Census tracts"
    p, outside = points_in_areas(people, "lon", "lat", 4326, areas, ["id"], 100)
    years = list(range(cfg["start"], int(p["year"].max()) + 1))
    p = p[p["year"].isin(years)]
    codes = list(areas["id"])
    counts = flat_counts(p, "id", codes, years, USERS, severities)
    res, walk = areas.set_index("id")["resident"].fillna(0), areas.set_index("id")["walk"].fillna(0)
    wd = areas.set_index("id")["workday"].fillna(0)
    tr, links, used = hpms.traffic(areas[["id", "geometry"]], lodes.FIPS_ABBR[cfg["state"]], years, slug, cfg["crs"])
    on = hpms.on_counted(p, "lon", "lat", links, cfg["crs"])
    counted = flat_counts(p[on.values], "id", codes, years, USERS, severities)
    print(f"{slug}: HPMS years {sorted(set(used.values()))}; {tr.sum().round(0).to_dict()} million vehicle-km; {int(on.sum()):,} of {len(p):,} on counted roads")
    data = {
        "schema": SCHEMA_VERSION, "slug": slug, "years": years, "users": USERS, "severities": severities, "values": None,
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": us.ACS_YEAR, "when": ACS},
                       {"key": "walk", "label": "Walking to work", "per": 1_000, "year": us.ACS_YEAR, "when": ACS, "user": "Pedestrian"},
                       {"key": "wd", "label": "Workday population", "per": 10_000, "year": lyear, "when": f"LODES {lyear} jobs with {ACS} residents"}],
        "traffic": [{"key": "t", "label": "Motor traffic", "unit": "vehicle-km", "per": 100}],
        "counted_roads": hpms.COUNTED,
        "levels": [{"key": "areas", "label": label, "file": "areas.geojson", "roads": {"t": "counted"},
                    "areas": {k: {"pop": [int(res.get(k, 0)), int(walk.get(k, 0)), int(wd.get(k, 0))], "c": counts[k], "m": counted[k],
                                  "t": [round(float(tr.at[k, y]), 2) for y in years]} for k in codes}}],
        "extras": {},
    }
    write_json(web / "map.json", data)
    write_areas(areas, web / "areas.geojson", "id", "name", "p" if "p" in areas.columns else None, tolerance=10)
    pop2020 = us.census_2020(cfg["state"], cfg["place"])
    write_json(web / "summary.json", summarize(slug, p if totals is None else totals[totals['year'].isin(years)], years, USERS, pop2020, 2020, ksi="serious" in severities), pretty=True)
    write_json(web / "meta.json", meta(cfg, years, len(codes), pop2020, label, lyear, hpms.caveat(used)), pretty=True)
    print(f"{cfg['name']}: {len(p):,} rows in {len(codes)} {label.lower()} ({outside:,} outside), {years[0]} to {years[-1]}; "
          f"{ {s: int(p[s].sum()) for s in severities} }; users {p.groupby('road_user')[severities[0]].sum().round().to_dict()}; 2020 population {pop2020:,}; "
          f"workday population {int(wd.sum()):,} against {int(res.sum()):,} residents (LODES {lyear})")
    report(web)


def meta(cfg: dict, years: list[int], n: int, pop: int, label: str, lyear: int, traffic_note: str) -> dict:
    return {
        "schema": SCHEMA_VERSION, "slug": cfg["slug"], "name": cfg["name"], "country": "United States", "country_code": "US",
        "nation": cfg["nation"], "centre": cfg["centre"],
        "boundary": {"description": cfg["boundary"], "source": "U.S. Census Bureau, 2023 cartographic boundary files (places)",
                     "url": f"{us.GENZ}/cb_2023_{cfg['state']}_place_500k.zip"},
        "population": {"value": pop, "year": 2020, "source": f"U.S. Census Bureau, 2020 Census (P.L. 94-171), {cfg['census_name']}",
                       "url": "https://data.census.gov/"},
        "years": [years[0], years[-1]],
        "definitions": cfg["definitions"], "severity_map": cfg["severity_map"], "user_map": cfg["user_map"],
        "comparable": {"ksi": None},
        "levels": [{"key": "areas", "label": label, "count": n, "boundary": cfg.get("zone_boundary", "2020 census tracts inside the city limits")}],
        "match": "Records placed in the area where the crash happened (within 100 m of an edge)",
        "sources": cfg["sources"] + [CENSUS_SOURCE, lodes.SOURCE, hpms.SOURCE],
        "attribution": cfg["attribution"],
        "caveats": cfg["caveats"] + [f"Residents and walking to work are {ACS} estimates, with margins of error.", lodes.caveat(lyear),
                                     traffic_note],
    }
