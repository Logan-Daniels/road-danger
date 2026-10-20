"""Toronto in the common schema: the City's 158 neighbourhoods and Toronto Police KSI data, 2006 to 2023.

    .venv/bin/python -m pipeline.cities.toronto.build
"""
from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd

from ...common import canada
from ...common.export import flat_counts, report, write_areas, write_json
from ...common.geo import points_in_areas
from ...common.schema import SCHEMA_VERSION, USERS, dirs
from ...common.summary import summarize
from . import download

SLUG = "toronto"
SEVERITIES = ["fatal", "serious"]
CRS = 2952  # NAD83(CSRS) / MTM zone 10, the City of Toronto's projection, in metres
POPULATION = {"value": 2_794_356, "year": 2021, "source": "Statistics Canada, 2021 Census, City of Toronto census subdivision",
              "url": "https://www12.statcan.gc.ca/census-recensement/2021/dp-pd/prof/details/page.cfm?Lang=E&DGUIDlist=2021A00053520005"}
PEDESTRIAN = {"Pedestrian", "Wheelchair"}
CYCLIST = {"Cyclist", "Cyclist Passenger"}
MOTORCYCLIST = {"Motorcycle Driver", "Motorcycle Passenger", "Moped Driver", "Moped Passenger"}
OCCUPANT = {"Driver", "Passenger"}


def road_user(inv: pd.Series, veh: pd.Series) -> pd.Series:
    """TPS involvement types in our groups. Drivers and passengers count as car occupants unless their vehicle was a
    bus or streetcar (bus passengers) or a goods vehicle (other); TPS often records a passenger's vehicle as Other."""
    v = veh.fillna("").str.lower()
    bus = v.str.contains("bus|street car|streetcar")
    goods = v.str.contains("truck|delivery|tractor|construction|fire|ambulance|police") & ~v.str.contains("pick up")
    occ = inv.isin(OCCUPANT)
    return pd.Series(np.select(
        [inv.isin(PEDESTRIAN), inv.isin(CYCLIST), inv.isin(MOTORCYCLIST), occ & bus, occ & goods, occ],
        ["Pedestrian", "Cyclist", "Motorcyclist", "Bus passenger", "Other", "Car occupant"], "Other"), index=inv.index)


def profiles(raw) -> pd.DataFrame:
    """Residents and people who walk to work, by neighbourhood number, from the 2021 neighbourhood profiles."""
    x = pd.read_excel(raw / "neighbourhood_profiles_2021.xlsx", header=None)
    lab = x.iloc[:, 0].astype(str)
    num = x[lab.str.strip() == "Neighbourhood Number"].iloc[0, 1:].astype(int).astype(str)
    pop = x[lab.str.startswith("Total - Age groups of the population")].iloc[0, 1:]
    commute = int(np.flatnonzero(lab.str.startswith("Total - Main mode of commuting"))[0])
    walked = x.iloc[commute + 1:][lab.iloc[commute + 1:].str.strip() == "Walked"].iloc[0, 1:]
    return pd.DataFrame({"resident": pop.astype(int).values, "walk": walked.astype(int).values}, index=num.values)


def main() -> None:
    download.main()
    raw, _, web = dirs(SLUG)
    hoods = gpd.read_file(raw / "neighbourhoods.geojson").to_crs(CRS)
    hoods["id"] = hoods["AREA_SHORT_CODE"].astype(int).astype(str)

    k = pd.read_csv(raw / "ksi.csv", low_memory=False)
    k["year"] = pd.to_datetime(k["DATE"], unit="ms").dt.year
    k = k[k["INJURY"].isin(["Fatal", "Major"])].copy()  # people killed or seriously injured
    k["fatal"], k["serious"] = (k["INJURY"] == "Fatal").astype(float), (k["INJURY"] == "Major").astype(float)
    k["road_user"] = road_user(k["INVTYPE"], k["VEHTYPE"])
    k, outside = points_in_areas(k, "LONGITUDE", "LATITUDE", 4326, hoods, ["id", "AREA_NAME"], 100)
    agree = (k["id"] == pd.to_numeric(k["HOOD_158"], errors="coerce").astype("Int64").astype(str)).mean() * 100
    years = list(range(int(k["year"].min()), int(k["year"].max()) + 1))
    print(f"KSI people: {len(k):,} matched to neighbourhoods, {outside} outside; {agree:.1f}% agree with TPS's HOOD_158; "
          f"{years[0]} to {years[-1]}; road users {k['road_user'].value_counts().to_dict()}")

    prof = profiles(raw)
    codes = list(hoods["id"])
    tracts, _, _ = canada.city_tracts("3520005", "535", CRS)  # the City of Toronto's census tracts, which build its neighbourhoods
    tracts["delta"] = canada.workday_delta().reindex(tracts["CTUID"]).fillna(0).values
    pts = gpd.GeoDataFrame(tracts[["delta"]], geometry=tracts.representative_point(), crs=CRS)
    delta = gpd.sjoin(pts, hoods[["id", "geometry"]], how="inner", predicate="within").groupby("id")["delta"].sum()
    wd = (prof["resident"].reindex(codes).fillna(0) + delta.reindex(codes).fillna(0)).clip(lower=0)
    print(f"Toronto: workday population {int(wd.sum()):,} against {int(prof['resident'].reindex(codes).sum()):,} residents")
    c = flat_counts(k, "id", codes, years, USERS, SEVERITIES)
    data = {
        "schema": SCHEMA_VERSION, "slug": SLUG, "years": years, "users": USERS, "severities": SEVERITIES, "values": None,
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": 2021},
                       {"key": "walk", "label": "Walking to work", "per": 1_000, "year": 2021, "user": "Pedestrian"},
                       {"key": "wd", "label": "Workday population", "per": 10_000, "year": 2021, "when": "2021 Census residents and places of work"}],
        "traffic": [],
        "levels": [{"key": "neighbourhoods", "label": "Neighbourhoods", "file": "areas.geojson", "roads": {},
                    "areas": {code: {"pop": [int(prof["resident"].get(code, 0)), int(prof["walk"].get(code, 0)), int(wd.get(code, 0))],
                                     "c": c[code]} for code in codes}}],
        "extras": {},
    }
    write_json(web / "map.json", data)
    write_areas(hoods, web / "areas.geojson", "id", "AREA_NAME", tolerance=10)

    # Headline deaths: TPS's 30-day count (2014 onwards), complete years only
    f30 = pd.read_csv(raw / "fatal_collisions.csv")
    last = int(f30["OCC_YEAR"].max()) - 1  # the latest year is still in progress
    y30 = list(range(2014, last + 1))
    deaths = f30.groupby("OCC_YEAR")["FATALITIES"].sum().reindex(y30, fill_value=0)
    ksi_deaths = k.groupby("year")["fatal"].sum()
    overlap = [y for y in y30 if y in ksi_deaths.index]
    same = all(int(deaths[y]) == int(ksi_deaths[y]) for y in overlap)
    print(f"30-day deaths {deaths.to_dict()}; same as the KSI data in {overlap[0]} to {overlap[-1]}: {same}")
    shares = summarize(SLUG, k, years, USERS, POPULATION["value"], POPULATION["year"], ksi=False)["death_shares"]
    window, p = y30[-5:], POPULATION["value"] / 1e5
    summary = {
        "schema": SCHEMA_VERSION, "slug": SLUG, "years": y30, "population": {"value": POPULATION["value"], "year": POPULATION["year"]},
        "deaths": deaths.tolist(), "deaths_per_100k": (deaths / p).round(3).tolist(),
        "recent": {"years": [window[0], window[-1]], "deaths": round(float(deaths[window].mean()), 1),
                   "deaths_per_100k": round(float(deaths[window].mean() / p), 2)},
        "death_shares": shares, "checks": {"ksi_deaths_match_30_day": same, "hood_agreement_pct": round(float(agree), 1)},
    }
    write_json(web / "summary.json", summary, pretty=True)
    write_json(web / "meta.json", meta(years, y30, len(codes)), pretty=True)
    report(web)


def meta(years: list[int], y30: list[int], n: int) -> dict:
    return {
        "schema": SCHEMA_VERSION, "slug": SLUG, "name": "Toronto", "country": "Canada", "country_code": "CA", "nation": "Ontario",
        "centre": [43.6532, -79.3832],
        "boundary": {"description": "The City of Toronto, the amalgamated city that includes the former East York, Etobicoke, "
                                    "North York, Scarborough and York", "source": "City of Toronto Open Data: Neighbourhoods (158)",
                     "url": "https://open.toronto.ca/dataset/neighbourhoods/"},
        "population": POPULATION,
        "years": [years[0], years[-1]],
        "headline_years": [y30[0], y30[-1]],
        "definitions": {
            "fatal": "Died within 30 days of the collision (TPS Traffic Collisions data, used for the headline). The map uses "
                     "TPS's KSI data, which counts deaths within 365 days; its yearly totals match the 30-day count in every year both cover.",
            "fatal_days": 30,
            "serious": "Major injury: a non-fatal injury severe enough to need admission to hospital, including fractures, "
                       "internal injuries, severe cuts, crushing, burns and concussion (TPS)",
            "reported": "Collisions reported to Toronto Police in which someone was killed or seriously injured",
        },
        "severity_map": {"fatal": "INJURY = Fatal", "serious": "INJURY = Major"},
        "user_map": {"Pedestrian": "INVTYPE Pedestrian or Wheelchair", "Cyclist": "Cyclist, Cyclist Passenger",
                     "Motorcyclist": "Motorcycle or Moped Driver or Passenger",
                     "Car occupant": "Driver or Passenger, unless their vehicle was a bus, streetcar or goods vehicle",
                     "Bus passenger": "Driver or Passenger of a TTC bus, other bus or streetcar",
                     "Other": "Truck drivers, goods vehicle occupants and everyone else"},
        "comparable": {"ksi": None},
        "levels": [{"key": "neighbourhoods", "label": "Neighbourhoods", "count": n,
                    "boundary": "The City of Toronto's 158 neighbourhoods (2021)"}],
        "match": "KSI records placed in the neighbourhood their coordinates fall in (within 100 m of an edge)",
        "sources": [
            *canada.WORKDAY_SOURCES,
            {"name": "Toronto Police Service, KSI open data", "url": download.KSI, "licence": "Open Government Licence – Ontario"},
            {"name": "Toronto Police Service, Traffic Collisions open data (fatal collisions)", "url": download.COLLISIONS,
             "licence": "Open Government Licence – Ontario"},
            {"name": "City of Toronto, Neighbourhoods", "url": "https://open.toronto.ca/dataset/neighbourhoods/",
             "licence": "Open Government Licence – Toronto"},
            {"name": "City of Toronto, Neighbourhood Profiles (2021 Census)", "url": "https://open.toronto.ca/dataset/neighbourhood-profiles/",
             "licence": "Open Government Licence – Toronto"},
        ],
        "attribution": "Contains information licensed under the Open Government Licence – Ontario (Toronto Police Service) and the Open Government Licence – Toronto (City of Toronto).",
        "caveats": [
            "Toronto Police publish only collisions in which someone was killed or seriously injured, so slight injuries aren't available.",
            "Toronto Police made the rules for reportable collisions stricter in 2014, so earlier years may not be fully comparable.",
            "Walking to work comes from the 2021 Census, taken during the pandemic, when many people worked from home.",
            canada.WORKDAY_CAVEAT,
            "Traffic counts aren't available on the same basis, so Toronto's map has population measures only.",
        ],
    }


if __name__ == "__main__":
    main()
