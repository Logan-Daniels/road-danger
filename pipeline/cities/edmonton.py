"""Edmonton from the City of Edmonton's Annual Collision Report (open data): people killed and seriously and slightly
injured in the city each year, with the deaths and injuries of pedestrians, cyclists and motorcyclists, and the
City's population. The City publishes no locations or areas with it, so Edmonton has headline figures only, no map.

    .venv/bin/python -m pipeline.cities.edmonton
"""
from __future__ import annotations

import pandas as pd

from ..common.export import report, write_json
from ..common.fetch import get_json
from ..common.schema import SCHEMA_VERSION, USERS, dirs
from ..common.summary import summarize

SLUG = "edmonton"
API = "https://data.edmonton.ca/resource/77sf-j5rj.json"
PAGE = "https://data.edmonton.ca/Transportation/Annual-Collision-Report-Collision-Severity/77sf-j5rj"
START = 2015


def num(v) -> float:
    try:
        return float(str(v).replace(",", ""))
    except ValueError:
        return 0.0


def main() -> None:
    raw, _, web = dirs(SLUG)
    raw.mkdir(parents=True, exist_ok=True)
    d = pd.DataFrame(get_json(API, {"$limit": 100, "$order": "year"}))
    d.to_csv(raw / "collision_severity.csv", index=False)
    d["year"] = d["year"].astype(int)
    d = d[d["year"] >= START]
    rows = []
    for _, r in d.iterrows():
        f = {"Pedestrian": num(r.get("fatality_pedestrian")), "Cyclist": num(r.get("fatality_bicyclist")),
             "Motorcyclist": num(r.get("fatality_motorcyclist")),
             "Car occupant": num(r.get("fatality_vehicle_driver")) + num(r.get("fatality_vehicle_passenger"))}
        s = {"Pedestrian": num(r.get("serious_injuries_pedestrian")), "Cyclist": num(r.get("serious_injuries_bicyclist")),
             "Motorcyclist": num(r.get("serious_injury_motorcyclist"))}
        m = {"Pedestrian": num(r.get("minor_injuries_pedestrian")), "Cyclist": num(r.get("minor_injuries_bicyclist")),
             "Motorcyclist": num(r.get("minor_injuries_motorcyclist"))}
        s["Car occupant"] = max(num(r.get("total_serious_injuries")) - sum(s.values()), 0)  # the rest are in vehicles
        m["Car occupant"] = max(num(r.get("total_minor_injuries")) - sum(m.values()), 0)
        f["Other"] = max(num(r.get("total_fatalities")) - sum(f.values()), 0)
        for u in USERS:
            rows.append({"year": int(r["year"]), "road_user": u, "fatal": f.get(u, 0), "serious": s.get(u, 0), "slight": m.get(u, 0)})
    tot = pd.DataFrame(rows)
    years = sorted(tot.year.unique().tolist())
    last = d[d["year"] == years[-1]].iloc[0]
    pop = int(num(last["population"]))
    write_json(web / "summary.json", summarize(SLUG, tot, years, USERS, pop, years[-1], ksi=True), pretty=True)
    write_json(web / "meta.json", meta(years, pop), pretty=True)
    print(f"Edmonton: {years[0]} to {years[-1]}; killed by year {tot.groupby('year').fatal.sum().astype(int).to_dict()}; "
          f"seriously injured {tot.groupby('year').serious.sum().astype(int).to_dict()}; population {pop:,} ({years[-1]})")
    report(web)


def meta(years, pop) -> dict:
    return {
        "schema": SCHEMA_VERSION, "slug": SLUG, "name": "Edmonton", "country": "Canada", "country_code": "CA", "nation": "Alberta",
        "centre": [53.5461, -113.4938], "counts": "people",
        "boundary": {"description": "The City of Edmonton", "source": "City of Edmonton", "url": PAGE},
        "population": {"value": pop, "year": years[-1], "source": f"City of Edmonton, population used in its Annual Collision Report, {years[-1]}", "url": PAGE, "when": str(years[-1])},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Killed in a traffic collision reported to the Edmonton Police Service", "fatal_days": None,
            "serious": "Seriously injured, as the City's Annual Collision Report counts them", "slight": "Minor injuries",
            "reported": "Traffic collisions on City of Edmonton roads reported to the Edmonton Police Service",
        },
        "severity_map": {"fatal": "total_fatalities", "serious": "total_serious_injuries", "slight": "total_minor_injuries"},
        "user_map": {"Pedestrian": "fatality_pedestrian and the pedestrian injuries", "Cyclist": "bicyclist", "Motorcyclist": "motorcyclist",
                     "Car occupant": "vehicle drivers and passengers, and the injuries not listed by mode", "Other": "any deaths not listed by mode",
                     "Bus passenger": "not separated"},
        "comparable": {"ksi": None},
        "levels": [],
        "match": "No map: the City publishes citywide figures only",
        "sources": [{"name": "City of Edmonton, Annual Collision Report: Collision Severity (open data)", "url": PAGE, "licence": "Open Government Licence – City of Edmonton"}],
        "attribution": "City of Edmonton (Open Government Licence – City of Edmonton).",
        "caveats": [
            "The City of Edmonton publishes its collision figures for the whole city only, with no locations or neighbourhoods, so there's no map, only the headline figures.",
            "Injuries to vehicle drivers and passengers aren't listed separately; they're what's left of the totals after pedestrians, cyclists and motorcyclists.",
            "The population is the City's own figure for the latest year, used for every year.",
        ],
    }


if __name__ == "__main__":
    main()
