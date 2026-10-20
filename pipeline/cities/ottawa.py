"""Ottawa from the City of Ottawa's yearly collision data (2013 onwards), by census tract, with 2021 Census residents.
Each collision has counts of people killed and of major, minor and minimal injuries, but not who they were, so the
map can't be split by road user.

    .venv/bin/python -m pipeline.cities.ottawa
"""
from __future__ import annotations

import re

import pandas as pd

from ..common import canada
from ..common.export import flat_counts, report, write_areas, write_json
from ..common.fetch import arcgis, get_json
from ..common.geo import points_in_areas
from ..common.schema import SCHEMA_VERSION, SEVERITIES, dirs
from ..common.summary import summarize

SLUG, CSDUID, CMAUID, CRS = "ottawa", "3506008", "505", 32189
HUB = "https://open.ottawa.ca/api/search/v1/collections/dataset/items"
NEWER = ("https://services.arcgis.com/G6F8XLCl5KtAlZ2G/arcgis/rest/services/"
         "Traffic_Collisions_by_Location_2017-2024_(excluding_2023)/FeatureServer/0")
USERS = ["Other"]


def yearly_layers() -> dict[int, str]:
    out = {}
    for q in ("Tabular Transportation Collision Data", "Traffic Collision Data"):
        for f in get_json(HUB, {"q": q, "limit": 50}).get("features", []):
            p = f["properties"]
            m = re.search(r"(20\d\d)", p.get("title", ""))
            url = p.get("url") or ""
            if m and "FeatureServer" in url and "by Location" not in p["title"]:
                out.setdefault(int(m.group(1)), url.rstrip("/") + "/0")
    return dict(sorted(out.items()))


def main() -> None:
    raw, _, web = dirs(SLUG)
    f = raw / "collisions.csv"
    if not f.exists():
        frames = []
        for y, layer in yearly_layers().items():
            df = pd.DataFrame(arcgis(layer))
            df.columns = [re.sub(r"_+", "_", c.lower()) for c in df.columns]
            frames.append(df.assign(year=y))
            print(f"  {y}: {len(df):,} collisions")
        pd.concat(frames, ignore_index=True).to_csv(f, index=False)
    c = pd.read_csv(f, low_memory=False)
    newer = raw / "collisions_newer.csv"  # the City's 2017-2024 layer (without 2023), for the years after the yearly layers
    if not newer.exists():
        pd.DataFrame(arcgis(NEWER, "Accident_Year >= 2020")).to_csv(newer, index=False)
    n = pd.read_csv(newer, low_memory=False)
    n.columns = [re.sub(r"^num_of_", "no_of_", c2.lower()) for c2 in n.columns]
    n = n.rename(columns={"accident_year": "year", "lat": "latitude", "long": "longitude"})
    check = n[n.year == 2020]
    print(f"  2020 in both layers: fatal {pd.to_numeric(check.no_of_fatal, errors='coerce').sum():.0f} against "
          f"{pd.to_numeric(c.loc[c.year == 2020, [x for x in c.columns if x.startswith('no_of_fatal')][0]], errors='coerce').sum():.0f}")
    last = int(c["year"].max())
    run = [y for y in range(last + 1, int(n.year.max()) + 1)]
    run = run[:next((i for i, y in enumerate(run) if y not in set(n.year)), len(run))]  # only years before the first gap (2023)
    c = pd.concat([c, n.loc[n.year.isin(run), [x for x in n.columns if x in c.columns]]], ignore_index=True)
    pick = lambda *pats: next(col for p in pats for col in c.columns if re.fullmatch(p, col))
    cols = {"fatal": pick(r"no_of_fatal"), "major": pick(r"no_of_major"), "minor": pick(r"no_of_minor"), "minimal": pick(r"no_of_minimal"),
            "lat": pick(r"latitude", r"lat"), "lon": pick(r"longitude", r"long", r"lon")}
    for k in ("fatal", "major", "minor", "minimal"):
        c[k] = pd.to_numeric(c[cols[k]], errors="coerce").fillna(0)
    c["lat"], c["lon"] = pd.to_numeric(c[cols["lat"]], errors="coerce"), pd.to_numeric(c[cols["lon"]], errors="coerce")
    c["serious"], c["slight"], c["road_user"] = c["major"], c["minor"] + c["minimal"], "Other"
    hurt = c[c[["fatal", "serious", "slight"]].sum(axis=1) > 0]
    tracts, city, people = canada.city_tracts(CSDUID, CMAUID, CRS)
    tracts["id"], tracts["name"] = tracts["CTUID"], "Tract " + tracts["CTNAME"].astype(str)
    p, outside = points_in_areas(hurt.dropna(subset=["lat", "lon"]), "lon", "lat", 4326, tracts, ["id"], 100)
    years = sorted(int(y) for y in c["year"].unique())
    years = list(range(years[0], years[-1] + 1))
    codes = list(tracts["id"])
    counts = flat_counts(p, "id", codes, years, USERS, SEVERITIES)
    res = tracts.set_index("id")["resident"]
    wd = (res + canada.workday_delta().reindex(res.index).fillna(0)).clip(lower=0)
    print(f"Ottawa: workday population {int(wd.sum()):,} against {int(res.sum()):,} residents")
    data = {
        "schema": SCHEMA_VERSION, "slug": SLUG, "years": years, "users": USERS, "severities": SEVERITIES, "values": None,
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": 2021},
                       {"key": "wd", "label": "Workday population", "per": 10_000, "year": 2021, "when": "2021 Census residents and places of work"}],
        "traffic": [],
        "levels": [{"key": "tracts", "label": "Census tracts", "file": "areas.geojson", "roads": {},
                    "areas": {k: {"pop": [int(res.get(k, 0)), int(wd.get(k, 0))], "c": counts[k]} for k in codes}}],
        "extras": {},
    }
    write_json(web / "map.json", data)
    write_areas(tracts, web / "areas.geojson", "id", "name", tolerance=10)
    write_json(web / "summary.json", summarize(SLUG, hurt, years, USERS, people, 2021, ksi=True), pretty=True)
    write_json(web / "meta.json", meta(years, len(codes), people), pretty=True)
    print(f"Ottawa: {len(c):,} collisions {years[0]} to {years[-1]}; {len(p):,} with injuries placed in {len(codes)} tracts "
          f"({outside:,} outside); killed {int(hurt['fatal'].sum())}, major {int(hurt['serious'].sum())}, minor or minimal "
          f"{int(hurt['slight'].sum())}; residents {people:,}")
    report(web)


def meta(years: list[int], n: int, pop: int) -> dict:
    return {
        "schema": SCHEMA_VERSION, "slug": SLUG, "name": "Ottawa", "country": "Canada", "country_code": "CA", "nation": "Ontario",
        "centre": [45.4215, -75.6972],
        "boundary": {"description": "The City of Ottawa, including its rural wards", "source": "Statistics Canada, 2021 census subdivision",
                     "url": "https://geo.statcan.gc.ca/"},
        "population": {"value": pop, "year": 2021, "source": "Statistics Canada, 2021 Census, City of Ottawa census subdivision",
                       "url": "https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=9810000201"},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Killed, as the police collision report records it; the data don't say how long after a collision a death counts",
            "fatal_days": None, "serious": "Major injury, as the officer recorded it", "slight": "Minor or minimal injury",
            "reported": "Collisions reported to the police in Ottawa, published by the City of Ottawa",
        },
        "severity_map": {"fatal": "No. of Fatal", "serious": "No. of Major", "slight": "No. of Minor plus No. of Minimal"},
        "user_map": {"Other": "everyone: the data count people hurt in each collision, but not who they were"},
        "comparable": {"ksi": None},
        "levels": [{"key": "tracts", "label": "Census tracts", "count": n, "boundary": "2021 census tracts inside the city"}],
        "match": "Collisions placed in the census tract their coordinates fall in (within 100 m of an edge)",
        "sources": [
            *canada.WORKDAY_SOURCES,
            {"name": "City of Ottawa, Tabular Transportation Collision Data (yearly, 2013 to 2020)", "url": "https://open.ottawa.ca/",
             "licence": "Open Government Licence – City of Ottawa"},
            {"name": "City of Ottawa, Traffic Collisions by Location 2017-2024 (excluding 2023), for 2021 and 2022", "url": "https://open.ottawa.ca/",
             "licence": "Open Government Licence – City of Ottawa"},
            {"name": "Statistics Canada, 2021 Census population (tables 98-10-0002 and 98-10-0015) and cartographic boundary files",
             "url": "https://www150.statcan.gc.ca/", "licence": "Statistics Canada Open Licence"},
        ],
        "attribution": "City of Ottawa (Open Government Licence – City of Ottawa); Statistics Canada (Statistics Canada Open Licence).",
        "caveats": [
            "Ottawa's data count the people killed and injured in each collision but not who they were, so the map can't be split by road user.",
            "The City's yearly collision layers stop at 2020; 2021 and 2022 come from its later layer for 2017 to 2024, which matches the yearly layers for 2020 but leaves out 2023, so the map stops at 2022 rather than skip a year.",
            canada.WORKDAY_CAVEAT,
            "There are no citywide traffic counts on the same basis, so the map has residents and workday population only.",
        ],
    }


if __name__ == "__main__":
    main()
