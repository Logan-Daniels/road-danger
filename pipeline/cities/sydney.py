"""Sydney (the City of Sydney) from Transport for NSW's crash data, by the ABS's 2021 SA2 units inside it, with the
ABS's estimated resident population. Transport for NSW publishes five years at a time: 2018 to 2020 come from its
2018-2022 release, 2021 to 2025 from its 2021-2025 release. Each crash counts the people killed and seriously,
moderately and minor-otherwise injured, but not who they were, so the map has one road-user group. Only the City of
Sydney's rows are kept from the state-wide workbooks, which are then deleted (their URLs are below).

    .venv/bin/python -m pipeline.cities.sydney
"""
from __future__ import annotations

import pandas as pd
import requests

from ..common import abs as absau
from ..common.abs import erp_sa2, sa2_in_lga
from ..common.export import flat_counts, report, write_areas, write_json
from ..common.fetch import UA
from ..common.geo import points_in_areas
from ..common.schema import SCHEMA_VERSION, SEVERITIES, dirs
from ..common.summary import summarize

SLUG, LGA, CRS = "sydney", "Sydney", 7856
USERS = ["Other"]
HUB = "https://opendata.transport.nsw.gov.au/data/dataset/06f9cf3d-0a9d-4098-b0f0-fa9efbdd3921/resource/"
RELEASES = {  # release: (file, years taken from it)
    "2021-2025": ("5accfb16-ef51-4b07-b2de-e46761fac721/download/nsw_road_crash_data_2021-2025_crash.xlsx", range(2021, 2026)),
    "2018-2022": ("1eba48dd-fa46-4de7-93f7-c33fb18e293b/download/nsw_road_crash_data_2018-2022_crash.xlsx", range(2018, 2021)),
}
DATASET = "https://opendata.transport.nsw.gov.au/dataset/nsw-crash-data"


def crashes(raw) -> pd.DataFrame:
    out = raw / "crashes.csv"
    if not out.exists():
        frames = []
        for rel, (path, years) in RELEASES.items():
            x = raw / f"crash_{rel}.xlsx"
            if not x.exists():
                r = requests.get(HUB + path, headers=UA, timeout=600)
                r.raise_for_status()
                x.write_bytes(r.content)
            c = pd.read_excel(x)
            c = c[(c["LGA"].astype(str).str.strip() == LGA) & c["Year of crash"].isin(list(years))]
            frames.append(c[["Crash ID", "Year of crash", "Latitude", "Longitude", "Degree of crash", "No. killed", "No. seriously injured",
                             "No. moderately injured", "No. minor-other injured"]].assign(release=rel))
        pd.concat(frames).to_csv(out, index=False)
        for rel in RELEASES:
            (raw / f"crash_{rel}.xlsx").unlink(missing_ok=True)
    c = pd.read_csv(out)
    num = lambda s: pd.to_numeric(s, errors="coerce").fillna(0)
    c = pd.DataFrame({"year": c["Year of crash"].astype(int), "lat": c.Latitude, "lon": c.Longitude, "fatal": num(c["No. killed"]),
                      "serious": num(c["No. seriously injured"]),
                      "slight": num(c["No. moderately injured"]) + num(c["No. minor-other injured"]), "road_user": "Other"})
    return c[(c.fatal + c.serious + c.slight) > 0]


def build() -> None:
    raw, _, web = dirs(SLUG)
    z = sa2_in_lga(raw / "sa2.geojson", LGA, CRS)
    codes = list(z["id"])
    res, pop_year = erp_sa2(codes)
    c = crashes(raw)
    years = sorted(c.year.unique().tolist())
    p, outside = points_in_areas(c.dropna(subset=["lat", "lon"]), "lon", "lat", 4326, z, ["id"], 100)
    counts = flat_counts(p, "id", codes, years, USERS, SEVERITIES)
    wd = absau.workday_sa2_2016(res)
    print(f"{SLUG}: workday population {int(wd.sum()):,} against {int(res.sum()):,} residents")
    data = {
        "schema": SCHEMA_VERSION, "slug": SLUG, "years": years, "users": USERS, "severities": SEVERITIES, "values": None,
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": pop_year, "when": f"ABS estimated resident population, June {pop_year}"},
                       {"key": "w", "label": "Workday population", "per": 10_000, "year": 2016, "when": f"2016 Census place of work, on 2021 areas, with June {pop_year} residents"}],
        "traffic": [],
        "levels": [{"key": "sa2", "label": "Neighbourhoods", "file": "areas.geojson", "roads": {},
                    "areas": {k: {"pop": [int(res.get(k, 0)), int(wd.get(k, 0))], "c": counts[k]} for k in codes}}],
        "extras": {},
    }
    write_json(web / "map.json", data)
    write_areas(z, web / "areas.geojson", "id", "name", tolerance=10)
    people = int(res.sum())
    write_json(web / "summary.json", summarize(SLUG, c, years, USERS, people, pop_year, ksi=True), pretty=True)
    write_json(web / "meta.json", meta(years, len(codes), people, pop_year), pretty=True)
    print(f"Sydney: {len(c):,} casualty crashes {years[0]} to {years[-1]}, {len(p):,} placed in {len(codes)} SA2s ({outside:,} outside); "
          f"killed {int(c['fatal'].sum())}, seriously injured {int(c['serious'].sum())}, other injuries {int(c['slight'].sum())}; residents {people:,} ({pop_year})")
    report(web)


def meta(years: list[int], n: int, pop: int, pop_year: int) -> dict:
    return {
        "schema": SCHEMA_VERSION, "slug": SLUG, "name": "Sydney", "country": "Australia", "country_code": "AU", "nation": "New South Wales",
        "centre": [-33.8688, 151.2093],
        "boundary": {"description": "The City of Sydney, the area governed by the City of Sydney council (the ABS's local government area 'Sydney')",
                     "source": "Australian Bureau of Statistics, ASGS Edition 3 (2021): local government areas and statistical area 2 units",
                     "url": "https://www.abs.gov.au/statistics/standards/australian-statistical-geography-standard-asgs-edition-3"},
        "population": {"value": pop, "year": pop_year,
                       "source": f"Australian Bureau of Statistics, estimated resident population at 30 June {pop_year}, summed over the {n} SA2s in the City of Sydney",
                       "url": "https://www.abs.gov.au/statistics/people/population/regional-population", "when": f"June {pop_year} estimate"},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Died within 30 days of the crash", "fatal_days": 30,
            "serious": "Seriously injured, as Transport for NSW records it (people admitted to hospital)",
            "slight": "Moderately injured or minor and other injuries",
            "reported": "Crashes on roads open to the public, reported to the NSW Police Force",
        },
        "severity_map": {"fatal": "No. killed", "serious": "No. seriously injured", "slight": "No. moderately injured + No. minor-other injured"},
        "user_map": {"Other": "everyone: the crash table counts the people hurt in each crash, but not who they were"},
        "comparable": {"ksi": None},
        "levels": [{"key": "sa2", "label": "Neighbourhoods", "count": n, "boundary": "the ABS's 2021 statistical area 2 (SA2) units inside the City of Sydney"}],
        "match": "Crashes in the City of Sydney placed in the SA2 their coordinates fall in (within 100 m of an edge)",
        "sources": [
            {"name": "Transport for NSW, NSW Crash Data (2018-2022 and 2021-2025 releases)", "url": DATASET,
             "licence": "Creative Commons Attribution"},
            {"name": "Australian Bureau of Statistics, ASGS Edition 3 boundaries and estimated resident population by SA2", "url": "https://www.abs.gov.au/",
             "licence": "Creative Commons Attribution 4.0 International"},
            *absau.WORKDAY_SOURCES_2016,
        ],
        "attribution": "Transport for NSW and the Australian Bureau of Statistics, licensed under Creative Commons Attribution.",
        "caveats": [
            "The City of Sydney is the central council area: far more people work and visit there than live there, so rates per resident are high.",
            "The crash table counts the people killed and injured in each crash but not who they were, so the map can't be split by road user.",
            absau.WORKDAY_CAVEAT_2016,
            "There are no citywide traffic counts on the same basis, so the map has residents and workday population only.",
        ],
    }


if __name__ == "__main__":
    build()
