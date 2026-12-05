"""More US cities, each mapped to our groups and built by us_build. 

    .venv/bin/python -m pipeline.cities.usa austin nyc
"""
from __future__ import annotations

import json
import sys
import zipfile

import geopandas as gpd
import pandas as pd
import requests

from ..common.export import write_json
from ..common.fetch import UA, arcgis, fetch, get_json, keys, socrata
from ..common.schema import WEB, dirs
from . import us_build


def austin() -> None:
    raw, _, _ = dirs("austin")
    modes = {"motor_vehicle": "Car occupant", "motorcycle": "Motorcyclist", "bicycle": "Cyclist", "pedestrian": "Pedestrian",
             "micromobility": "Other", "other": "Other"}
    cols = [f"{m}_{k}" for m in modes for k in ("death_count", "serious_injury_count")]
    socrata("data.austintexas.gov", "y2wy-tgr5", raw / "crashes.csv", where="death_cnt > 0 OR sus_serious_injry_cnt > 0",
            select=",".join(["crash_timestamp", "latitude", "longitude", "is_deleted", "is_temp_record", "death_cnt", "sus_serious_injry_cnt"] + cols))
    c = pd.read_csv(raw / "crashes.csv", low_memory=False)
    c = c[~c["is_deleted"].astype(str).str.lower().eq("true") & ~c["is_temp_record"].astype(str).str.lower().eq("true")].copy()
    c["year"] = pd.to_datetime(c["crash_timestamp"], errors="coerce", utc=True).dt.tz_convert("America/Chicago").dt.year
    c = c.rename(columns={"latitude": "lat", "longitude": "lon"}).dropna(subset=["year", "lat", "lon"])
    for k in ("death_count", "serious_injury_count"):
        c[f"others_{k}"] = c[f"micromobility_{k}"].fillna(0) + c[f"other_{k}"].fillna(0)
    by_year = c.groupby("year")[["death_cnt", "sus_serious_injry_cnt"]].sum()
    print("Austin deaths and serious injuries by year:", by_year.astype(int).to_dict("index"))
    print("Mode deaths add up to death_cnt:", float(c[[f"{m}_death_count" for m in modes]].fillna(0).sum().sum()), float(c["death_cnt"].sum()))
    last = int(c["year"].max()) - 1  # the latest year is still in progress
    c = c[c["year"] <= last]
    users = {"Car occupant": "motor_vehicle", "Motorcyclist": "motorcycle", "Cyclist": "bicycle", "Pedestrian": "pedestrian", "Other": "others"}
    people = us_build.melt(c, {u: {"fatal": f"{m}_death_count", "serious": f"{m}_serious_injury_count"} for u, m in users.items()})
    us_build.build({
        "slug": "austin", "name": "Austin", "nation": "Texas", "state": "48", "place": "05000", "counties": ["453", "491", "209"],
        "crs": 32614, "centre": [30.2672, -97.7431], "start": int(c["year"].min()), "census_name": "Austin city, Texas",
        "boundary": "The City of Austin, within its city limits",
        "definitions": {"fatal": "Died within 30 days of the crash: Texas counts a traffic death only within 30 days", "fatal_days": 30,
                        "serious": "Suspected serious injury (KABCO A), as the officer recorded it on the Texas crash report",
                        "reported": "Crashes on Texas Peace Officer's Crash Reports, from TxDOT's Crash Records Information System, in Austin"},
        "severity_map": {"fatal": "*_death_count", "serious": "*_serious_injury_count"},
        "user_map": {"Pedestrian": "pedestrian", "Cyclist": "bicycle", "Motorcyclist": "motorcycle",
                     "Car occupant": "motor_vehicle (occupants of every motor vehicle except motorcycles)", "Other": "micromobility and other"},
        "sources": [{"name": "City of Austin, Austin Crash Report Data: Crash Level Records (from TxDOT CRIS)",
                     "url": "https://data.austintexas.gov/d/y2wy-tgr5", "licence": "City of Austin open data terms of use"}],
        "attribution": "City of Austin Transportation and Public Works (TxDOT crash records); U.S. Census Bureau.",
        "caveats": ["Austin publishes deaths and serious injuries by road user but not minor injuries, so the map shows deaths and serious injuries only."],
    }, people, ["fatal", "serious"])


def nyc_vehicle_group(v: pd.Series) -> pd.Series:
    s = v.fillna("").str.lower()
    out = pd.Series("Car occupant", index=v.index)
    out[s.str.contains("truck|tractor|tow|garbage|dump|fire|ambul|cement|flat bed|box")] = "Other"
    out[s.str.contains("bus")] = "Bus passenger"
    out[s.str.contains("scooter|e-sco")] = "Other"
    out[s.str.contains("bike|bicycle|e-bik|ebike") & ~s.str.contains("motor|minibike|dirt")] = "Cyclist"
    out[s.str.contains("motorcycle|motorbike|moped|minibike|dirt bike|motor scooter")] = "Motorcyclist"
    return out


def nyc() -> None:
    raw, _, _ = dirs("nyc")
    portal = "data.cityofnewyork.us"
    socrata(portal, "f55k-p6yu", raw / "persons_killed.csv", where="person_injury = 'Killed'",
            select="collision_id,crash_date,person_type,person_injury,vehicle_id")
    socrata(portal, "h9gi-nx95", raw / "crashes_fatal.csv", where="number_of_persons_killed > 0",
            select="collision_id,crash_date,latitude,longitude,number_of_persons_killed")
    p = pd.read_csv(raw / "persons_killed.csv")
    vf = raw / "vehicles_killed.csv"
    if not vf.exists():
        ids = sorted(set(p.loc[p["person_type"] == "Occupant", "vehicle_id"].dropna().astype(int)))
        tok = keys().get("SOCRATA_APP_TOKEN")
        rows = []
        for i in range(0, len(ids), 200):
            q = ",".join(str(x) for x in ids[i:i + 200])
            r = requests.get(f"https://{portal}/resource/bm4k-52h4.json", timeout=120, headers={**UA, **({"X-App-Token": tok} if tok else {})},
                             params={"$select": "unique_id,vehicle_type", "$where": f"unique_id in ({q})", "$limit": 5000})  # persons.vehicle_id is vehicles.unique_id
            r.raise_for_status()
            rows += r.json()
        pd.DataFrame(rows).to_csv(vf, index=False)
    veh = pd.read_csv(vf).drop_duplicates("unique_id").set_index("unique_id")["vehicle_type"]
    p["year"] = pd.to_datetime(p["crash_date"]).dt.year
    print("NYC people killed by year:", p.groupby("year").size().to_dict())
    pt = p["person_type"].fillna("")
    group = nyc_vehicle_group(p["vehicle_id"].map(veh))
    p["road_user"] = pt.map({"Pedestrian": "Pedestrian", "Bicyclist": "Cyclist"}).fillna(group.where(pt == "Occupant", "Other"))
    p["fatal"] = 1.0
    everyone = p.copy()  # the headline counts every death, located or not
    c = pd.read_csv(raw / "crashes_fatal.csv")
    c = c[(c["latitude"].abs() > 1) & (c["longitude"].abs() > 1)]
    p = p.merge(c[["collision_id", "latitude", "longitude"]], on="collision_id", how="inner").rename(columns={"latitude": "lat", "longitude": "lon"})
    p["fatal"] = 1.0
    last = int(p["year"].max()) - 1
    counts = p.groupby("year").size()
    start = int(counts[counts >= counts.median() * 0.6].index.min())  # skip a partial first year
    p = p[p["year"].between(start, last)]
    everyone = everyone[everyone["year"].between(start, last)]
    unlocated = (1 - len(p) / len(everyone)) * 100
    z = fetch("https://data.cityofnewyork.us/api/geospatial/9nt8-h7nd?method=export&format=GeoJSON", raw / "nta_2020.geojson")
    zones = gpd.read_file(z)
    zones = zones.rename(columns={"nta2020": "zid", "ntaname": "name", "boroname": "p"})[["zid", "name", "p", "geometry"]]
    us_build.build({
        "slug": "nyc", "name": "New York City", "nation": "New York", "state": "36", "place": "51000",
        "counties": ["005", "047", "061", "081", "085"], "crs": 32618, "centre": [40.7128, -74.0060], "start": start,
        "census_name": "New York city, New York", "boundary": "New York City: the five boroughs, within the city limits",
        "zone_label": "Neighbourhoods", "zone_boundary": "2020 Neighborhood Tabulation Areas (NYC Department of City Planning)",
        "definitions": {"fatal": "Killed, as the New York City Police Department recorded it; the data don't say how long after a crash a death counts",
                        "fatal_days": None, "reported": "Crashes reported to the New York City Police Department"},
        "severity_map": {"fatal": "person_injury = Killed"},
        "user_map": {"Pedestrian": "Pedestrian", "Cyclist": "Bicyclist, and occupants of bicycles and e-bikes",
                     "Motorcyclist": "occupants of motorcycles and mopeds", "Car occupant": "occupants of every other motor vehicle",
                     "Bus passenger": "occupants of buses", "Other": "occupants of goods vehicles and scooters, and everyone else"},
        "sources": [{"name": "New York City Police Department, Motor Vehicle Collisions: Person, Crashes and Vehicles (NYC Open Data)",
                     "url": "https://data.cityofnewyork.us/d/f55k-p6yu", "licence": "NYC Open Data terms of use"},
                    {"name": "NYC Department of City Planning, 2020 Neighborhood Tabulation Areas", "url": "https://data.cityofnewyork.us/d/9nt8-h7nd",
                     "licence": "NYC Open Data terms of use"}],
        "attribution": "New York City Police Department and NYC Department of City Planning, through NYC Open Data; U.S. Census Bureau.",
        "caveats": ["The police record people only as killed or injured, not how badly injured, so New York's map shows deaths only.",
                    f"{unlocated:.0f}% of deaths have no location, so the map leaves them out; the headline figures count every death."],
    }, p, ["fatal"], zones=zones, totals=everyone)


def stable_start(years: pd.Series) -> int:
    """The first year whose count is at least 60% of the median, so a partial first year is skipped."""
    counts = years.value_counts().sort_index()
    return int(counts[counts >= counts.median() * 0.6].index.min())


def dc() -> None:
    raw, _, _ = dirs("dc")
    f = raw / "crashes_injury.csv"
    roles = {"PEDESTRIAN": "_PEDESTRIAN", "BICYCLIST": "_BICYCLIST", "DRIVER": "_DRIVER"}
    cols = [f"{k}{r}" for r in roles.values() for k in ("FATAL", "MAJORINJURIES", "MINORINJURIES")]
    cols += [f"{k}{r}" for r in ("PASSENGER", "OTHER") for k in ("FATAL", "MAJORINJURIES", "MINORINJURIES")]
    if not f.exists():
        from ..common.fetch import arcgis
        layer = "https://maps2.dcgis.dc.gov/dcgis/rest/services/DCGIS_DATA/Public_Safety_WebMercator/MapServer/24"
        pd.DataFrame(arcgis(layer, where=" OR ".join(f"{c} > 0" for c in cols), fields="FROMDATE,LATITUDE,LONGITUDE," + ",".join(cols), page=1000)).to_csv(f, index=False)
    c = pd.read_csv(f)
    c["year"] = pd.to_datetime(c["FROMDATE"], unit="ms", errors="coerce").dt.year
    c = c.rename(columns={"LATITUDE": "lat", "LONGITUDE": "lon"}).dropna(subset=["year", "lat", "lon"])
    for k in ("FATAL", "MAJORINJURIES", "MINORINJURIES"):
        c[f"{k}_OCC"] = c[f"{k}_DRIVER"].fillna(0) + c[f"{k}PASSENGER"].fillna(0)
    print("DC deaths by year:", c.groupby("year")[[f"FATAL{r}" for r in roles.values()] + ["FATALPASSENGER", "FATALOTHER"]].sum().sum(axis=1).astype(int).to_dict())
    last, start = int(c["year"].max()) - 1, max(stable_start(c["year"]), 2010)
    c = c[c["year"].between(start, last)]
    tri = lambda suffix, sep="": {"fatal": f"FATAL{sep}{suffix}", "serious": f"MAJORINJURIES{sep}{suffix}", "slight": f"MINORINJURIES{sep}{suffix}"}
    people = us_build.melt(c, {"Pedestrian": tri("PEDESTRIAN", "_"), "Cyclist": tri("BICYCLIST", "_"), "Car occupant": tri("OCC", "_"), "Other": tri("OTHER")})
    us_build.build({
        "slug": "dc", "name": "Washington, DC", "nation": "District of Columbia", "state": "11", "place": "50000", "counties": ["001"],
        "crs": 32618, "centre": [38.9072, -77.0369], "start": start, "census_name": "Washington city, District of Columbia",
        "boundary": "The District of Columbia, which is the whole city of Washington",
        "definitions": {"fatal": "Killed, as the Metropolitan Police Department recorded it; the data don't say how long after a crash a death counts",
                        "fatal_days": None, "serious": "Major injury, as the officer recorded it", "slight": "Minor injury, as the officer recorded it",
                        "reported": "Crashes reported to the Metropolitan Police Department"},
        "severity_map": {"fatal": "FATAL_*", "serious": "MAJORINJURIES_*", "slight": "MINORINJURIES_* (unknown injuries left out)"},
        "user_map": {"Pedestrian": "pedestrians", "Cyclist": "bicyclists",
                     "Car occupant": "drivers and passengers of every motor vehicle, including motorcycles, which DC's data don't separate",
                     "Other": "everyone else"},
        "sources": [{"name": "District of Columbia, Crashes in DC (DDOT and MPD, Open Data DC)", "url": "https://opendata.dc.gov/datasets/crashes-in-dc",
                     "licence": "Creative Commons Attribution 4.0 (Open Data DC)"}],
        "attribution": "District Department of Transportation and Metropolitan Police Department, Open Data DC (CC BY 4.0); U.S. Census Bureau.",
        "caveats": ["DC's crash data don't separate motorcyclists from other drivers and passengers, so they count as car occupants here.",
                    "DC's records mark few cyclists before 2012 (none in 2010) and start a separate group for other road users, such as scooter riders, in 2021, so road-user counts for those years aren't comparable with later ones."],
    }, people, ["fatal", "serious", "slight"])


def sf() -> None:
    raw, _, _ = dirs("sf")
    socrata("data.sfgov.org", "nwes-mmgh", raw / "victims.csv",
            where="victim_degree_of_injury in ('Fatal Injury','Severe Injury','Other Visible Injury','Complaint of Pain')",
            select="collision_datetime,tb_latitude,tb_longitude,victim_role,victim_degree_of_injury,stwd_vehicle_type")
    v = pd.read_csv(raw / "victims.csv", low_memory=False)
    v["year"] = pd.to_datetime(v["collision_datetime"], errors="coerce").dt.year
    v = v.rename(columns={"tb_latitude": "lat", "tb_longitude": "lon"}).dropna(subset=["year", "lat", "lon"])
    d = v["victim_degree_of_injury"]
    v["fatal"], v["serious"] = (d == "Fatal Injury").astype(float), (d == "Severe Injury").astype(float)
    v["slight"] = d.isin(["Other Visible Injury", "Complaint of Pain"]).astype(float)
    veh = v["stwd_vehicle_type"].fillna("").str.lower()
    occ = pd.Series("Car occupant", index=v.index)
    occ[veh.str.contains("truck|tractor")] = "Other"
    occ[veh.str.contains("bus")] = "Bus passenger"
    occ[veh.str.contains("motorcycle|scooter|moped")] = "Motorcyclist"
    role = v["victim_role"].fillna("")
    v["road_user"] = role.map({"Pedestrian": "Pedestrian", "Bicyclist": "Cyclist"}).fillna(occ.where(role.isin(["Driver", "Passenger"]), "Other"))
    print("SF deaths by year:", v.groupby("year")["fatal"].sum().astype(int).to_dict())
    last, start = int(v["year"].max()) - 1, max(stable_start(v["year"]), 2010)
    v = v[v["year"].between(start, last)]
    us_build.build({
        "slug": "sf", "name": "San Francisco", "nation": "California", "state": "06", "place": "67000", "counties": ["075"],
        "crs": 32610, "centre": [37.7749, -122.4194], "start": start, "census_name": "San Francisco city, California",
        "boundary": "The City and County of San Francisco",
        "definitions": {"fatal": "Died within 30 days of the crash, as California's crash records (SWITRS) count deaths", "fatal_days": 30,
                        "serious": "Severe injury, as the officer recorded it on the crash report",
                        "slight": "Other visible injury, or a complaint of pain", "reported": "Crashes resulting in injury reported to the police in San Francisco"},
        "severity_map": {"fatal": "Fatal Injury", "serious": "Severe Injury", "slight": "Other Visible Injury, Complaint of Pain"},
        "user_map": {"Pedestrian": "Pedestrian", "Cyclist": "Bicyclist", "Motorcyclist": "drivers and passengers of motorcycles and scooters",
                     "Car occupant": "drivers and passengers of every other vehicle", "Bus passenger": "drivers and passengers of buses",
                     "Other": "goods vehicle occupants and everyone else"},
        "sources": [{"name": "City and County of San Francisco, Traffic Crashes Resulting in Injury: Victims Involved (DataSF)",
                     "url": "https://data.sfgov.org/d/nwes-mmgh", "licence": "Open Data Commons PDDL (DataSF)"}],
        "attribution": "City and County of San Francisco (DataSF), from California Highway Patrol crash reports; U.S. Census Bureau.",
        "caveats": ["Injuries are as the officer recorded them on the crash report."],
    }, v, ["fatal", "serious", "slight"])



SEA = "https://services.arcgis.com/ZOyb2t4B0UYuYNYH/arcgis/rest/services/{}/FeatureServer/0"
SEA_MOTO = ["Motorcycle", "Moped", "Scooter Bike"]


def seattle() -> None:
    """SDOT's collision records: each collision's deaths, serious and other injuries (the counts SDOT reports match its
    yearly Vision Zero totals), given to its most vulnerable party: pedestrian, cyclist, motorcyclist, then car occupant.
    SDOT's person-level layer has injury classes too, but its deaths disagree with SDOT's own totals (39 against 27 in
    2023, 8 against 14 in 2018), so it isn't used."""
    raw, _, _ = dirs("seattle")

    def cached(name: str, layer: str, where: str, fields: str, geometry: bool = False) -> pd.DataFrame:
        path = raw / f"{name}.csv"
        if not path.exists():
            raw.mkdir(parents=True, exist_ok=True)
            pd.DataFrame(arcgis(SEA.format(layer), where, fields, geometry)).to_csv(path, index=False)
        return pd.read_csv(path, low_memory=False)

    since = "INCDATE >= DATE '2016-01-01'"
    col = cached("collisions", "SDOT_Collisions_All_Years_1", f"{since} AND (INJURIES > 0 OR SERIOUSINJURIES > 0 OR FATALITIES > 0)",
                 "COLDETKEY,INCDATE,FATALITIES,SERIOUSINJURIES,INJURIES,PEDCOUNT,PEDCYLCOUNT", geometry=True)
    veh = cached("vehicles", "SDOT_Collisions_Vehicles", f"{since} AND ST_VEH_TYPE_DESC IN ({','.join(repr(v) for v in SEA_MOTO)})",
                 "COLDETKEY,ST_UNIT,ST_VEH_TYPE_DESC")
    c = col.drop_duplicates("COLDETKEY").copy()
    c["year"] = pd.to_datetime(c["INCDATE"], unit="ms", utc=True).dt.tz_convert("America/Los_Angeles").dt.year
    moto = c["COLDETKEY"].isin(veh["COLDETKEY"])
    c["road_user"] = "Car occupant"
    c.loc[moto, "road_user"] = "Motorcyclist"
    c.loc[c["PEDCYLCOUNT"].fillna(0) > 0, "road_user"] = "Cyclist"
    c.loc[c["PEDCOUNT"].fillna(0) > 0, "road_user"] = "Pedestrian"
    over = (c["SERIOUSINJURIES"].fillna(0) > c["INJURIES"].fillna(0)).sum()
    c["fatal"] = c["FATALITIES"].fillna(0)
    c["serious"] = c["SERIOUSINJURIES"].fillna(0)
    c["slight"] = (c["INJURIES"].fillna(0) - c["SERIOUSINJURIES"].fillna(0)).clip(lower=0)  # INJURIES includes the serious ones
    c = c.rename(columns={"_lon": "lon", "_lat": "lat"})
    last = int(c["year"].max()) - 1  # the latest year is still in progress
    c = c[c["year"].between(2016, last)]
    print("Seattle by year:", c.groupby("year")[["fatal", "serious", "slight"]].sum().astype(int).to_dict("index"))
    print("Deaths by road user:", c.groupby("road_user")["fatal"].sum().to_dict(), f"| collisions with serious > injuries: {over}",
          "| unlocated:", int(c["lat"].isna().sum()))
    us_build.build({
        "slug": "seattle", "name": "Seattle", "nation": "Washington", "state": "53", "place": "63000", "counties": ["033"],
        "crs": 32610, "centre": [47.6062, -122.3321], "start": 2016, "census_name": "Seattle city, Washington",
        "boundary": "The City of Seattle, within its city limits",
        "definitions": {"fatal": "Killed in the collision (Washington counts traffic deaths within 30 days)", "fatal_days": 30,
                        "serious": "Serious injuries, as recorded on the Washington collision report",
                        "slight": "Other injuries: SDOT's injuries minus its serious injuries",
                        "reported": "Collisions reported by the Seattle Police Department and recorded by SDOT's Traffic Records group"},
        "severity_map": {"fatal": "FATALITIES", "serious": "SERIOUSINJURIES", "slight": "INJURIES minus SERIOUSINJURIES"},
        "user_map": {"Pedestrian": "collisions involving a pedestrian (PEDCOUNT)", "Cyclist": "involving a cyclist (PEDCYLCOUNT) and no pedestrian",
                     "Motorcyclist": "involving a motorcycle, moped or scooter bike (SDOT's vehicle records)",
                     "Car occupant": "every other collision", "Bus passenger": "not separated", "Other": "not separated"},
        "sources": [{"name": "Seattle Department of Transportation, SDOT Collisions All Years and SDOT Collisions Vehicles",
                     "url": "https://data-seattlecitygis.opendata.arcgis.com/datasets/SeattleCityGIS::sdot-collisions-all-years",
                     "licence": "City of Seattle open data terms of use"}],
        "attribution": "Seattle Department of Transportation (Seattle Police Department collision reports); U.S. Census Bureau.",
        "caveats": ["SDOT's collision records count the people killed and injured in each collision but not who they were, so everyone in a collision goes to its most vulnerable party: pedestrian, then cyclist, motorcyclist, then car occupant.",
                    "Deaths match SDOT's own yearly totals (27 in 2023, 30 in 2025); its serious injuries run a little higher than the figures SDOT presents (298 against more than 250 in 2023)."],
    }, c.dropna(subset=["lat", "lon"]), ["fatal", "serious", "slight"], totals=c)

PA = "https://gis.penndot.pa.gov/gishub/crashZip/Statewide/Statewide_{}.zip"
PA_PAGE = "https://crashinfo.penndot.pa.gov/"
PA_VEH = {1: "Car occupant", 4: "Car occupant", 6: "Car occupant", 7: "Car occupant", 2: "Motorcyclist", 8: "Motorcyclist",
          3: "Bus passenger", 20: "Cyclist", 21: "Cyclist", 31: "Pedestrian", 32: "Pedestrian"}  # anything else: Other
PA_SEV = {1: "fatal", 2: "serious", 3: "slight", 4: "slight", 8: "slight"}


def pa_year(raw, year: int, county: int):
    """One year of PennDOT's statewide crash files cut to one county's injured people, kept as Parquet (the zip,
    about 24 MB, is deleted afterwards)."""
    lean = raw / f"people_{year}.parquet"
    if lean.exists():
        return pd.read_parquet(lean)
    z = fetch(PA.format(year), raw / f"Statewide_{year}.zip")
    with zipfile.ZipFile(z) as zf:
        names = {n.split("/")[-1].split("_")[0].upper(): n for n in zf.namelist()}

        def read(key: str, want: set[str]) -> pd.DataFrame:
            head = pd.read_csv(zf.open(names[key]), nrows=0, encoding="latin1").columns
            return pd.read_csv(zf.open(names[key]), usecols=[c for c in head if c in want], encoding="latin1", low_memory=False)

        crash = read("CRASH", {"CRN", "COUNTY", "DEC_LATITUDE", "DEC_LONGITUDE", "DEC_LAT", "DEC_LONG"})
        crash = crash[pd.to_numeric(crash["COUNTY"], errors="coerce") == county]
        crash = crash.rename(columns={"DEC_LATITUDE": "lat", "DEC_LONGITUDE": "lon", "DEC_LAT": "lat", "DEC_LONG": "lon"})
        crns = set(crash["CRN"])
        people = read("PERSON", {"CRN", "UNIT_NUM", "PERSON_TYPE", "INJ_SEVERITY"})
        people = people[people["CRN"].isin(crns)]
        people = people[pd.to_numeric(people["INJ_SEVERITY"], errors="coerce").isin(list(PA_SEV))]
        veh = read("VEHICLE", {"CRN", "UNIT_NUM", "VEH_TYPE"})
        veh = veh[veh["CRN"].isin(crns)].drop_duplicates(["CRN", "UNIT_NUM"])
    p = people.merge(veh, on=["CRN", "UNIT_NUM"], how="left").merge(crash[["CRN", "lat", "lon"]], on="CRN", how="left")
    p["year"] = year
    for c in ("PERSON_TYPE", "INJ_SEVERITY", "VEH_TYPE", "lat", "lon"):
        p[c] = pd.to_numeric(p[c], errors="coerce")
    p = p[["CRN", "year", "lat", "lon", "PERSON_TYPE", "INJ_SEVERITY", "VEH_TYPE"]]
    p.to_parquet(lean, index=False)
    z.unlink()
    return p


def philadelphia() -> None:
    """PennDOT's crash, person and vehicle files: every injured person in Philadelphia County (the city), with their
    own severity and road user (pedestrians from their person type, everyone else from their unit's vehicle type)."""
    raw, _, _ = dirs("philadelphia")
    p = pd.concat([pa_year(raw, y, 67) for y in range(2016, 2026)], ignore_index=True)
    p["road_user"] = p["VEH_TYPE"].map(PA_VEH).fillna("Other")
    p.loc[p["PERSON_TYPE"] == 7, "road_user"] = "Pedestrian"
    sev = p["INJ_SEVERITY"].map(PA_SEV)
    for s in ("fatal", "serious", "slight"):
        p[s] = (sev == s).astype(int)
    p.loc[(p["lat"] == 0) | (p["lon"] == 0), ["lat", "lon"]] = None
    print("Philadelphia by year:", p.groupby("year")[["fatal", "serious", "slight"]].sum().astype(int).to_dict("index"))
    print("Deaths by road user:", p.groupby("road_user")["fatal"].sum().to_dict(), "| unlocated:", int(p["lat"].isna().sum()))
    us_build.build({
        "slug": "philadelphia", "name": "Philadelphia", "nation": "Pennsylvania", "state": "42", "place": "60000", "counties": ["101"],
        "crs": 32618, "centre": [39.9526, -75.1652], "start": 2016, "census_name": "Philadelphia city, Pennsylvania",
        "boundary": "The City of Philadelphia, which is also Philadelphia County",
        "definitions": {"fatal": "Fatal injury: died within 30 days of the crash", "fatal_days": 30,
                        "serious": "Suspected serious injury (KABCO A), as the officer recorded it",
                        "slight": "Suspected minor injury, possible injury or injury of unknown severity (KABCO B and C)",
                        "reported": "Reportable crashes on police crash reports submitted to PennDOT, in Philadelphia County"},
        "severity_map": {"fatal": "INJ_SEVERITY 1", "serious": "INJ_SEVERITY 2", "slight": "INJ_SEVERITY 3, 4 and 8"},
        "user_map": {"Pedestrian": "PERSON_TYPE 7 (pedestrians), and people in wheelchairs or mobility devices",
                     "Cyclist": "people on bicycles and other pedalcycles (VEH_TYPE 20, 21)",
                     "Motorcyclist": "people on motorcycles and autocycles (VEH_TYPE 2, 8)", "Bus passenger": "people on buses (VEH_TYPE 3)",
                     "Car occupant": "people in cars, SUVs, vans and small trucks (VEH_TYPE 1, 4, 6, 7)",
                     "Other": "large trucks, trains and trolleys, scooters, skateboards and other or unknown vehicles"},
        "sources": [{"name": "Pennsylvania Department of Transportation, public crash data (statewide CRASH, PERSON and VEHICLE files)",
                     "url": PA_PAGE, "licence": "PennDOT open data (public)"}],
        "attribution": "Pennsylvania Department of Transportation (police crash reports); U.S. Census Bureau.",
        "caveats": ["Each person's road user is their own: pedestrians from their person type, everyone else from the vehicle or conveyance they were on.",
                    "PennDOT's public files leave out a few details for privacy, but every reportable crash and injured person is included."],
    }, p.dropna(subset=["lat", "lon"]), ["fatal", "serious", "slight"], totals=p)

PHL = "https://services.arcgis.com/fLeGjb7u4uXqeF9q/arcgis/rest/services/{}/FeatureServer/0"
PHL_MODES = {"Pedestrian": "ped", "Cyclist": "bicycle", "Motorcyclist": "mcycle"}


def philadelphia() -> None:
    """PennDOT's crash records for Philadelphia, as the City publishes them in five-year files: deaths and suspected
    serious injuries for each crash, with pedestrians, cyclists, motorcyclists and other non-motorists counted apart."""
    raw, _, _ = dirs("philadelphia")
    kinds = ("death_count", "susp_serious_inj_count")
    cols = ["crash_year", "dec_latitude", "dec_longitude", "fatal_count", "susp_serious_inj_count"] + \
        [f"{m}_{k}" for m in [*PHL_MODES.values(), "nonmotr"] for k in kinds]
    short = {c[:10] if c != "dec_latitude" and c != "dec_longitude" else {"dec_latitude": "dec_lat", "dec_longitude": "dec_long"}[c]: c
             for c in cols}  # the 2018-2022 file has shapefile-style names, cut to 10 characters
    parts = []
    # each year from the newest five-year file that has it, since PennDOT revises earlier years
    for table, (y0, y1), names in (("collision_crash_2018_2022", (2018, 2019), short), ("collision_crash_2020_2024", (2020, 2020), None),
                                   ("collision_crash_2021_2025", (2021, 2025), None)):
        path = raw / f"{table}.csv"
        if not path.exists():
            raw.mkdir(parents=True, exist_ok=True)
            back = {v: k for k, v in (names or {}).items()}
            fat, ser = back.get("fatal_count", "fatal_count"), back.get("susp_serious_inj_count", "susp_serious_inj_count")
            where = f"crash_year >= {y0} AND crash_year <= {y1} AND ({fat} > 0 OR {ser} > 0)"
            rows = arcgis(PHL.format(table), where, ",".join(back.get(c, c) for c in cols))
            pd.DataFrame(rows).rename(columns=names or {}).to_csv(path, index=False)
        part = pd.read_csv(path)
        parts.append(part[pd.to_numeric(part.crash_year, errors="coerce").between(y0, y1)])  # cached files can hold more years
    c = pd.concat(parts, ignore_index=True).rename(columns={"crash_year": "year", "dec_latitude": "lat", "dec_longitude": "lon"})
    c = c.dropna(subset=["year"]).astype({"year": int})
    for k in kinds:
        c[f"other_{k}"] = (c[f"nonmotr_{k}"].fillna(0) - c[f"ped_{k}"].fillna(0) - c[f"bicycle_{k}"].fillna(0)).clip(lower=0)  # other non-motorists
        total = "fatal_count" if k == "death_count" else "susp_serious_inj_count"
        c[f"car_{k}"] = (c[total].fillna(0) - sum(c[f"{m}_{k}"].fillna(0) for m in [*PHL_MODES.values(), "other"])).clip(lower=0)
    print("Philadelphia deaths and serious injuries by year:", c.groupby("year")[["fatal_count", "susp_serious_inj_count"]].sum().astype(int).to_dict("index"))
    users = {**PHL_MODES, "Other": "other", "Car occupant": "car"}
    people = us_build.melt(c, {u: {"fatal": f"{m}_death_count", "serious": f"{m}_susp_serious_inj_count"} for u, m in users.items()})
    print("Deaths by road user:", people.groupby("road_user")["fatal"].sum().to_dict(), "| deaths in total:", int(c["fatal_count"].sum()),
          "| unlocated crashes:", int(c["lat"].isna().sum()))
    us_build.build({
        "slug": "philadelphia", "name": "Philadelphia", "nation": "Pennsylvania", "state": "42", "place": "60000", "counties": ["101"],
        "crs": 32618, "centre": [39.9526, -75.1652], "start": 2018, "census_name": "Philadelphia city, Pennsylvania",
        "boundary": "The City of Philadelphia, within its city limits (the same as Philadelphia County)",
        "definitions": {"fatal": "Died within 30 days of the crash (PennDOT's definition)", "fatal_days": 30,
                        "serious": "Suspected serious injury (KABCO A), as the officer recorded it on the Pennsylvania crash report",
                        "reported": "Reportable crashes (with an injury or a vehicle towed away) on Pennsylvania police crash reports, compiled by PennDOT"},
        "severity_map": {"fatal": "*_death_count (fatal_count in all)", "serious": "*_susp_serious_inj_count (susp_serious_inj_count in all)"},
        "user_map": {"Pedestrian": "ped", "Cyclist": "bicycle", "Motorcyclist": "mcycle",
                     "Other": "other non-motorists (nonmotr minus ped and bicycle)",
                     "Car occupant": "everyone else: occupants of cars, trucks, buses and other motor vehicles"},
        "sources": [{"name": "City of Philadelphia (Office of Transportation, Infrastructure and Sustainability), Crashes: crash data 2018 to 2022 and 2020 to 2024, from PennDOT",
                     "url": "https://opendataphilly.org/datasets/crashes/", "licence": "City of Philadelphia open data license"}],
        "attribution": "City of Philadelphia (PennDOT crash records); U.S. Census Bureau.",
        "caveats": ["Philadelphia's crash files count deaths and serious injuries by road user but not other injuries, so the map shows deaths and serious injuries only.",
                    "The latest published file covers 2020 to 2024, so the map ends in 2024."],
    }, people, ["fatal", "serious"])

WPRDC = "https://data.wprdc.org/api/3/action/package_show"
PENNDOT_OLD = {"MAJ_INJ_COUNT": "SUSP_SERIOUS_INJ_COUNT", "PED_MAJ_INJ_COUNT": "PED_SUSP_SERIOUS_INJ_COUNT",  # names before about 2019
               "BICYCLE_MAJ_INJ_COUNT": "BICYCLE_SUSP_SERIOUS_INJ_COUNT", "MCYCLE_MAJ_INJ_COUNT": "MCYCLE_SUSP_SERIOUS_INJ_COUNT",
               "NONMOTR_MAJ_INJ_COUNT": "NONMOTR_SUSP_SERIOUS_INJ_COUNT", "DEC_LAT": "DEC_LATITUDE", "DEC_LONG": "DEC_LONGITUDE"}


def penndot_people(c: pd.DataFrame) -> pd.DataFrame:
    """PennDOT crash rows (lower-case columns) to one row per crash and road user, as for Philadelphia: pedestrians,
    cyclists, motorcyclists and other non-motorists counted apart, and car occupants as the remainder."""
    for k in ("death_count", "susp_serious_inj_count"):
        c[f"other_{k}"] = (c[f"nonmotr_{k}"].fillna(0) - c[f"ped_{k}"].fillna(0) - c[f"bicycle_{k}"].fillna(0)).clip(lower=0)
        total = "fatal_count" if k == "death_count" else "susp_serious_inj_count"
        c[f"car_{k}"] = (c[total].fillna(0) - sum(c[f"{m}_{k}"].fillna(0) for m in [*PHL_MODES.values(), "other"])).clip(lower=0)
    users = {**PHL_MODES, "Other": "other", "Car occupant": "car"}
    return us_build.melt(c, {u: {"fatal": f"{m}_death_count", "serious": f"{m}_susp_serious_inj_count"} for u, m in users.items()})


def pittsburgh() -> None:
    """PennDOT's crash records for Allegheny County, published yearly by the Western Pennsylvania Regional Data Center,
    cut to the City of Pittsburgh (PennDOT municipality 02301) and to crashes with a death or a serious injury."""
    raw, _, _ = dirs("pittsburgh")
    lean = raw / "pittsburgh_ksi.csv"
    cols = ["CRASH_YEAR", "DEC_LATITUDE", "DEC_LONGITUDE", "FATAL_COUNT", "SUSP_SERIOUS_INJ_COUNT"] + \
        [f"{m}_{k}" for m in ("PED", "BICYCLE", "MCYCLE", "NONMOTR") for k in ("DEATH_COUNT", "SUSP_SERIOUS_INJ_COUNT")]
    if not lean.exists():
        res = get_json(WPRDC, {"id": "allegheny-county-crash-data"})["result"]["resources"]
        parts = []
        for y in range(2016, 2026):
            r = next(x for x in res if x.get("name", "").startswith(f"{y} Crash Data"))
            full = fetch(r["url"], raw / f"crash_{y}_full.csv")
            d = pd.read_csv(full, low_memory=False)
            d = d.rename(columns={k: v for k, v in PENNDOT_OLD.items() if k in d.columns and v not in d.columns})
            d = d[(pd.to_numeric(d["MUNICIPALITY"], errors="coerce") == 2301) &
                  ((d["FATAL_COUNT"].fillna(0) > 0) | (d["SUSP_SERIOUS_INJ_COUNT"].fillna(0) > 0))]
            parts.append(d[[x for x in cols if x in d.columns]])
            full.unlink()  # keep only the city's serious crashes (storage rules)
        pd.concat(parts, ignore_index=True).to_csv(lean, index=False)
    c = pd.read_csv(lean)
    c.columns = [x.lower() for x in c.columns]
    c = c.rename(columns={"crash_year": "year", "dec_latitude": "lat", "dec_longitude": "lon"}).dropna(subset=["year"]).astype({"year": int})
    for x in [f"{m}_{k}" for m in ("ped", "bicycle", "mcycle", "nonmotr") for k in ("death_count", "susp_serious_inj_count")]:
        if x not in c.columns:
            c[x] = 0
    print("Pittsburgh deaths and serious injuries by year:", c.groupby("year")[["fatal_count", "susp_serious_inj_count"]].sum().astype(int).to_dict("index"))
    people = penndot_people(c)
    print("Deaths by road user:", people.groupby("road_user")["fatal"].sum().to_dict(), "| unlocated crashes:", int(c["lat"].isna().sum()))
    us_build.build({
        "slug": "pittsburgh", "name": "Pittsburgh", "nation": "Pennsylvania", "state": "42", "place": "61000", "counties": ["003"],
        "crs": 32617, "centre": [40.4406, -79.9959], "start": 2016, "census_name": "Pittsburgh city, Pennsylvania",
        "boundary": "The City of Pittsburgh, within its city limits",
        "definitions": {"fatal": "Died within 30 days of the crash (PennDOT's definition)", "fatal_days": 30,
                        "serious": "Suspected serious injury (KABCO A), as the officer recorded it on the Pennsylvania crash report",
                        "reported": "Reportable crashes (with an injury or a vehicle towed away) on Pennsylvania police crash reports, compiled by PennDOT"},
        "severity_map": {"fatal": "*_DEATH_COUNT (FATAL_COUNT in all)", "serious": "*_SUSP_SERIOUS_INJ_COUNT (SUSP_SERIOUS_INJ_COUNT in all)"},
        "user_map": {"Pedestrian": "PED", "Cyclist": "BICYCLE", "Motorcyclist": "MCYCLE",
                     "Other": "other non-motorists (NONMOTR minus PED and BICYCLE)",
                     "Car occupant": "everyone else: occupants of cars, trucks, buses and other motor vehicles"},
        "sources": [{"name": "Western Pennsylvania Regional Data Center, Allegheny County Crash Data (from PennDOT), 2016 to 2025",
                     "url": "https://data.wprdc.org/dataset/allegheny-county-crash-data", "licence": "Open Data Commons Public Domain Dedication and License"}],
        "attribution": "PennDOT, via the Western Pennsylvania Regional Data Center; U.S. Census Bureau.",
        "caveats": ["The crash files count deaths and serious injuries by road user but not other injuries, so the map shows deaths and serious injuries only."],
    }, people.dropna(subset=["lat", "lon"]), ["fatal", "serious"], totals=people)

VA = "https://services.arcgis.com/p5v98VHDX9Atv3l7/ArcGIS/rest/services/Full_Crash/FeatureServer/0"
VA_CITIES = {  # PHYSICAL_JURIS is VDOT's locality code; independent cities are their own counties
    "virginiabeach": {"name": "Virginia Beach", "juris": "134", "place": "82000", "county": "810", "centre": [36.8529, -75.9780]},
    "richmond": {"name": "Richmond", "juris": "127", "place": "67000", "county": "760", "centre": [37.5407, -77.4360]},
    "norfolk": {"name": "Norfolk", "juris": "122", "place": "57000", "county": "710", "centre": [36.8508, -76.2859]},
}


def virginia(slug: str) -> None:
    """VDOT's statewide crash layer (DMV's TREDS records) cut to one independent city: people killed (K), seriously
    injured (A) and with minor or possible injuries (B and C) in each crash, given to its most vulnerable party."""
    v = VA_CITIES[slug]
    raw, _, _ = dirs(slug)
    path = raw / "crashes.csv"
    if not path.exists():
        raw.mkdir(parents=True, exist_ok=True)
        where = (f"PHYSICAL_JURIS = '{v['juris']}' AND CRASH_YEAR >= '2016' AND "
                 "(K_PEOPLE > 0 OR A_PEOPLE > 0 OR B_PEOPLE > 0 OR C_PEOPLE > 0)")
        fields = "CRASH_YEAR,K_PEOPLE,A_PEOPLE,B_PEOPLE,C_PEOPLE,PED_NONPED,BIKE_NONBIKE,MOTOR_NONMOTOR"
        pd.DataFrame(arcgis(VA, where, fields, geometry=True)).to_csv(path, index=False)
    c = pd.read_csv(path, low_memory=False)
    c["year"] = pd.to_numeric(c["CRASH_YEAR"], errors="coerce")
    c = c.dropna(subset=["year"]).astype({"year": int})
    def flag(col: str, word: str) -> pd.Series:  # 1/0 in the current layer, "Pedestrian"/"Non-Pedestrian" in older extracts
        t = c[col].astype(str).str.strip().str.lower()
        return t.isin(["1", "1.0", "yes", "y", "true"]) | t.str.startswith(word)
    c["road_user"] = "Car occupant"
    c.loc[flag("MOTOR_NONMOTOR", "motor"), "road_user"] = "Motorcyclist"
    c.loc[flag("BIKE_NONBIKE", "bike") | flag("BIKE_NONBIKE", "bicy"), "road_user"] = "Cyclist"
    c.loc[flag("PED_NONPED", "ped"), "road_user"] = "Pedestrian"
    c["fatal"], c["serious"] = c["K_PEOPLE"].fillna(0), c["A_PEOPLE"].fillna(0)
    c["slight"] = c["B_PEOPLE"].fillna(0) + c["C_PEOPLE"].fillna(0)
    c = c.rename(columns={"_lon": "lon", "_lat": "lat"})
    if c["year"].max() >= pd.Timestamp.now().year:
        c = c[c["year"] < pd.Timestamp.now().year]  # the current year is still coming in
    print(f"{v['name']} flags:", {k: c[k].value_counts().head(3).to_dict() for k in ("PED_NONPED", "BIKE_NONBIKE", "MOTOR_NONMOTOR")})
    print(f"{v['name']} by year:", c.groupby("year")[["fatal", "serious", "slight"]].sum().astype(int).to_dict("index"))
    print("Deaths by road user:", c.groupby("road_user")["fatal"].sum().to_dict(), "| unlocated:", int(c["lat"].isna().sum()))
    us_build.build({
        "slug": slug, "name": v["name"], "nation": "Virginia", "state": "51", "place": v["place"], "counties": [v["county"]],
        "crs": 32618, "centre": v["centre"], "start": int(c["year"].min()), "census_name": f"{v['name']} city, Virginia",
        "boundary": f"The City of {v['name']}, an independent city, within its limits",
        "definitions": {"fatal": "Killed (K): died within 30 days of the crash", "fatal_days": 30,
                        "serious": "Suspected serious injury (A), as the officer recorded it on the Virginia crash report",
                        "slight": "Suspected minor or possible injury (B and C)",
                        "reported": "Reportable crashes on Virginia police crash reports, in the DMV's Traffic Records Electronic Data System, published by VDOT"},
        "severity_map": {"fatal": "K_PEOPLE", "serious": "A_PEOPLE", "slight": "B_PEOPLE + C_PEOPLE"},
        "user_map": {"Pedestrian": "crashes involving a pedestrian (PED_NONPED)", "Cyclist": "involving a bicycle (BIKE_NONBIKE) and no pedestrian",
                     "Motorcyclist": "involving a motorcycle (MOTOR_NONMOTOR)", "Car occupant": "every other crash",
                     "Bus passenger": "not separated", "Other": "not separated"},
        "sources": [{"name": "Virginia Department of Transportation, Virginia Roads: crash data (Full Crash layer), from the DMV's TREDS",
                     "url": "https://www.virginiaroads.org/", "licence": "VDOT open data terms of use"}],
        "attribution": "Virginia Department of Transportation and Department of Motor Vehicles (TREDS crash records); U.S. Census Bureau.",
        "caveats": ["VDOT's crash records count the people killed and injured in each crash but not who they were, so everyone in a crash goes to its most vulnerable party: pedestrian, then cyclist, motorcyclist, then car occupant.",
                    "The latest year's data are preliminary and may still change."],
    }, c.dropna(subset=["lat", "lon"]), ["fatal", "serious", "slight"], totals=c)


NASH = "https://services2.arcgis.com/HdTo6HJqh92wn4D8/arcgis/rest/services/Traffic_Accidents_2/FeatureServer/0"
NASH_PAGE = "https://datanashvillegov-nashville.hub.arcgis.com/"


def nashville() -> None:
    """Metro Nashville Police Department's traffic accident records (Metro Nashville open data, 2019 onwards): each crash's
    people killed and injured, given to its pedestrians when a pedestrian is among the harmful events recorded, and
    otherwise to car occupants. The records don't separate serious injuries, and their harmful events don't name
    cyclists or motorcycles."""
    raw, _, _ = dirs("nashville")
    path = raw / "crashes.csv"
    if not path.exists():
        raw.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(arcgis(NASH, "Number_of_Injuries > 0 OR Number_of_Fatalities > 0",
                            "Accident_Number,Date_and_Time,Number_of_Injuries,Number_of_Fatalities,HarmfulDescriptions,Lat,Long")).to_csv(path, index=False)
    c = pd.read_csv(path, low_memory=False).drop_duplicates("Accident_Number")
    c["year"] = pd.to_datetime(c["Date_and_Time"], unit="ms", utc=True).dt.tz_convert("America/Chicago").dt.year
    harm = c["HarmfulDescriptions"].fillna("").str.upper()
    c["road_user"] = "Car occupant"
    c.loc[harm.str.contains("PEDESTRIAN"), "road_user"] = "Pedestrian"
    c["fatal"], c["slight"] = c["Number_of_Fatalities"].fillna(0), c["Number_of_Injuries"].fillna(0)
    c["lat"], c["lon"] = pd.to_numeric(c["Lat"], errors="coerce"), pd.to_numeric(c["Long"], errors="coerce")
    c.loc[~c["lat"].between(35.9, 36.5) | ~c["lon"].between(-87.1, -86.5), ["lat", "lon"]] = None  # a few records sit at 0,0
    last = int(c["year"].max()) - 1  # the latest year is still in progress
    c = c[c["year"].between(2019, last)]
    print("Nashville by year:", c.groupby("year")[["fatal", "slight"]].sum().astype(int).to_dict("index"))
    print("Deaths by road user:", c.groupby("road_user")["fatal"].sum().to_dict(), "| unlocated:", int(c["lat"].isna().sum()))
    us_build.build({
        "slug": "nashville", "name": "Nashville", "nation": "Tennessee", "state": "47", "place": "52006", "counties": ["037"],
        "crs": 32616, "centre": [36.1627, -86.7816], "start": 2019, "census_name": "Nashville-Davidson metropolitan government (balance), Tennessee",
        "boundary": "Nashville-Davidson (the Metropolitan Government's area outside its satellite cities, the Census Bureau's 'balance')",
        "definitions": {"fatal": "Killed in the crash, as recorded on the police report", "fatal_days": None,
                        "slight": "Injured: everyone hurt but not killed (the records don't separate serious injuries)",
                        "reported": "Traffic crashes reported to the Metro Nashville Police Department"},
        "severity_map": {"fatal": "Number_of_Fatalities", "slight": "Number_of_Injuries"},
        "user_map": {"Pedestrian": "crashes with a pedestrian among the harmful events", "Car occupant": "every other crash, cyclists and motorcyclists included",
                     "Cyclist": "not separated", "Motorcyclist": "not separated", "Bus passenger": "not separated", "Other": "not separated"},
        "sources": [{"name": "Metro Nashville Police Department, Traffic Accidents (Metro Nashville open data)", "url": NASH_PAGE,
                     "licence": "Metro Nashville open data terms"}],
        "attribution": "Metro Nashville Police Department (Metro Nashville open data); U.S. Census Bureau.",
        "caveats": ["The police records count the people killed and injured in each crash but not who they were. Crashes with a pedestrian go to pedestrians; the records' harmful events don't name cyclists or motorcycles, so everyone else, cyclists and motorcyclists included, counts as a car occupant.",
                    "Deaths are those on the police report; Tennessee's statewide count follows people who die within 30 days, so a few later deaths may be missing."],
    }, c.dropna(subset=["lat", "lon"]), ["fatal", "slight"], totals=c)


BOS = "https://data.boston.gov/api/3/action/datastore_search"
BOS_CRASHES, BOS_DEATHS = "e4bfe397-6bfc-49c5-9367-c879fac7401d", "92f18923-d4ec-4c17-9405-4e0da63e1d6c"
BOS_PAGE = "https://data.boston.gov/dataset/vision-zero-crash-records"
BOS_MODES = {"ped": "Pedestrian", "bike": "Cyclist", "mv": "Car occupant"}


def boston() -> None:
    """Boston's Vision Zero records: every crash Boston EMS attended (2015 onwards), and everyone killed, each with the
    mode (pedestrian, bicycle or motor vehicle) and coordinates. The deaths count people; the other column counts
    crashes EMS attended, which the City treats as its injury crashes but doesn't grade by severity."""
    raw, _, _ = dirs("boston")
    raw.mkdir(parents=True, exist_ok=True)

    def table(rid: str, name: str) -> pd.DataFrame:
        path = raw / name
        if not path.exists():
            rows, off = [], 0
            while True:
                r = get_json(BOS, {"resource_id": rid, "limit": 32000, "offset": off})["result"]["records"]
                rows += r
                off += len(r)
                if len(r) < 32000:
                    break
            pd.DataFrame(rows).to_csv(path, index=False)
        return pd.read_csv(path, low_memory=False)

    crashes, deaths = table(BOS_CRASHES, "crashes.csv"), table(BOS_DEATHS, "fatalities.csv")
    crashes["year"] = pd.to_datetime(crashes["dispatch_ts"], utc=True, errors="coerce").dt.tz_convert("America/New_York").dt.year
    deaths["year"] = pd.to_datetime(deaths["date_time"], utc=True, errors="coerce").dt.tz_convert("America/New_York").dt.year
    c = pd.concat([crashes.assign(fatal=0, slight=1), deaths.assign(fatal=1, slight=0)], ignore_index=True)
    c["road_user"] = c["mode_type"].map(BOS_MODES).fillna("Other")
    c["lat"], c["lon"] = pd.to_numeric(c["lat"], errors="coerce"), pd.to_numeric(c["long"], errors="coerce")
    first = int(max(crashes["year"].min(), deaths["year"].min())) + 1  # the first year of each table is partial
    last = int(c["year"].max()) - 1  # the latest year is still in progress
    c = c[c["year"].between(first, last)]
    print("Boston by year:", c.groupby("year")[["fatal", "slight"]].sum().astype(int).to_dict("index"))
    us_build.build({
        "slug": "boston", "name": "Boston", "nation": "Massachusetts", "state": "25", "place": "07000", "counties": ["025"],
        "crs": 32619, "centre": [42.3601, -71.0589], "start": first, "census_name": "Boston city, Massachusetts",
        "boundary": "The City of Boston (the Census Bureau's place)",
        "definitions": {"fatal": "Killed in a traffic crash, from the City's Vision Zero fatality records", "fatal_days": None,
                        "slight": "Crashes Boston EMS attended (a count of crashes, not people, and not graded by severity)",
                        "reported": "Traffic crashes Boston Emergency Medical Services responded to, and the people killed"},
        "severity_map": {"fatal": "Vision Zero Fatality Records (one row per person)", "slight": "Vision Zero Crash Records (one row per crash EMS attended)"},
        "user_map": {"Pedestrian": "mode_type ped", "Cyclist": "mode_type bike", "Car occupant": "mode_type mv, motorcyclists included",
                     "Motorcyclist": "not separated", "Bus passenger": "not separated", "Other": "not separated"},
        "sources": [{"name": "City of Boston, Vision Zero Crash Records and Vision Zero Fatality Records (Analyze Boston)", "url": BOS_PAGE,
                     "licence": "Open Data Commons Public Domain Dedication and License"}],
        "attribution": "City of Boston (Analyze Boston); U.S. Census Bureau.",
        "caveats": ["Deaths are people killed, from the City's fatality records. The other figure counts crashes Boston EMS attended, not people hurt, and isn't graded by severity, so it isn't comparable with other cities' injuries.",
                    "Each record has one mode: pedestrian, bicycle or motor vehicle, so motorcyclists count with car occupants."],
    }, c.dropna(subset=["lat", "lon"]), ["fatal", "slight"], totals=c)


DEN = "https://services1.arcgis.com/zdB7qR0BtYrg0Xpl/arcgis/rest/services/ODC_CRIME_TRAFFICACCIDENTS5YR_P/FeatureServer/325"
DEN_PAGE = "https://opendata-geospatialdenver.hub.arcgis.com/datasets/geospatialdenver::traffic-accidents-offenses"


DEN_NEW_FORM = 2022  # the first year of the new crash form, which doesn't mark pedestrians or cyclists


def denver_mode(mode, ped, bike) -> str:
    m = str(mode or "").strip().upper()
    if "PEDESTRIAN" in m:
        return "Pedestrian"
    if "BICYCLE" in m:
        return "Cyclist"
    if "MOTORCYCLE" in m or "AUTOCYCLE" in m:
        return "Motorcyclist"
    if "BUS" in m:
        return "Bus passenger"
    if m in ("", "OTHER"):
        return "Pedestrian" if str(ped) == "1" else "Cyclist" if str(bike) == "1" else "Car occupant"
    return "Car occupant"


def denver() -> None:
    """The Denver Police Department's traffic accident offenses (Denver open data, 2013 onwards): each crash's people
    killed and seriously injured, with the vehicle or road user of the first one killed and the first one seriously
    hurt, and pedestrian and bicycle flags. Everyone killed in a crash counts as the first killed's mode, and likewise
    for serious injuries; a second mode, where recorded, takes one of them."""
    raw, _, _ = dirs("denver")
    path = raw / "crashes.csv"
    if not path.exists():
        raw.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(arcgis(DEN, "SERIOUSLY_INJURED > 0 OR FATALITIES > 0",
                            "incident_id,offense_id,first_occurrence_date,SERIOUSLY_INJURED,FATALITIES,FATALITY_MODE_1,FATALITY_MODE_2,"
                            "SERIOUSLY_INJURED_MODE_1,SERIOUSLY_INJURED_MODE_2,bicycle_ind,pedestrian_ind,geo_lat,geo_lon,"
                            "top_traffic_accident_offense")).to_csv(path, index=False)
    c = pd.read_csv(path, low_memory=False).drop_duplicates("incident_id")
    c["year"] = pd.to_datetime(c["first_occurrence_date"], unit="ms", utc=True).dt.tz_convert("America/Denver").dt.year
    rows = []
    for sev, n_col, m1, m2 in (("fatal", "FATALITIES", "FATALITY_MODE_1", "FATALITY_MODE_2"),
                               ("serious", "SERIOUSLY_INJURED", "SERIOUSLY_INJURED_MODE_1", "SERIOUSLY_INJURED_MODE_2")):
        n = pd.to_numeric(c[n_col], errors="coerce").fillna(0).astype(int)
        first = [denver_mode(a, p, b) for a, p, b in zip(c[m1], c["pedestrian_ind"], c["bicycle_ind"])]
        second = [denver_mode(a, p, b) if str(a or "").strip() not in ("", "OTHER") else None for a, p, b in zip(c[m2], c["pedestrian_ind"], c["bicycle_ind"])]
        for i, k in enumerate(n):
            if k <= 0:
                continue
            take2 = 1 if (k >= 2 and second[i]) else 0
            rows.append({"idx": i, "road_user": first[i], sev: k - take2})
            if take2:
                rows.append({"idx": i, "road_user": second[i], sev: take2})
    people = pd.DataFrame(rows).fillna({"fatal": 0, "serious": 0})
    people = people.join(c[["year", "geo_lat", "geo_lon"]].reset_index(drop=True), on="idx")
    people["lat"], people["lon"] = pd.to_numeric(people["geo_lat"], errors="coerce"), pd.to_numeric(people["geo_lon"], errors="coerce")
    people.loc[~people["lat"].between(39.5, 40.0) | ~people["lon"].between(-105.2, -104.5), ["lat", "lon"]] = None
    last = int(c["year"].max()) - 1  # the latest year is still in progress
    people = people[people["year"].between(2013, last)]
    # From 2022 the records follow a new crash form: no PEDESTRIAN or BICYCLE mode, and the pedestrian and bicycle flags
    # stop, so a person killed on foot was recorded under the vehicle that hit them. Road users from 2022 count as
    # Other, and the shares of deaths use the five years before (fixed below, after the build)
    people.loc[people["year"] >= DEN_NEW_FORM, "road_user"] = "Other"
    print("Denver by year:", people.groupby("year")[["fatal", "serious"]].sum().astype(int).to_dict("index"))
    print("Deaths by road user:", people.groupby("road_user")["fatal"].sum().to_dict(), "| unlocated:", int(people["lat"].isna().sum()))
    us_build.build({
        "slug": "denver", "name": "Denver", "nation": "Colorado", "state": "08", "place": "20000", "counties": ["031"],
        "crs": 32613, "centre": [39.7392, -104.9903], "start": 2013, "census_name": "Denver city, Colorado",
        "boundary": "The City and County of Denver (the Census Bureau's place)",
        "definitions": {"fatal": "Killed in the crash, as recorded on the police report", "fatal_days": None,
                        "serious": "Seriously injured, as the officer recorded it", "slight": None,
                        "reported": "Traffic crashes reported to the Denver Police Department with someone killed or seriously injured"},
        "severity_map": {"fatal": "FATALITIES", "serious": "SERIOUSLY_INJURED"},
        "user_map": {"Pedestrian": "mode PEDESTRIAN, or the pedestrian flag where the mode is blank", "Cyclist": "mode BICYCLE or MOTORIZED BICYCLE, or the bicycle flag",
                     "Motorcyclist": "mode MOTORCYCLE or AUTOCYCLE", "Car occupant": "cars, SUVs, vans, pickups and trucks", "Bus passenger": "mode SCHOOL BUS",
                     "Other": f"everyone from {DEN_NEW_FORM}: the records no longer mark pedestrians or cyclists"},
        "sources": [{"name": "Denver Police Department, Traffic Accidents (Offenses) (Denver open data)", "url": DEN_PAGE,
                     "licence": "Creative Commons Attribution 3.0"}],
        "attribution": "Denver Police Department (Denver open data); U.S. Census Bureau.",
        "caveats": ["The records give the mode of the first person killed and the first seriously injured in each crash, and a second where there was one; everyone else killed or hurt in the same crash counts with the first.",
                    "They're the Denver Police Department's crash reports; crashes on the interstates that the Colorado State Patrol handles may be missing, and minor injuries aren't in this dataset.",
                    f"From {DEN_NEW_FORM} the records follow a new crash form that no longer marks pedestrians or cyclists, so road users from {DEN_NEW_FORM} count as Other, and the shares of deaths by road user use the five years before."],
    }, people.dropna(subset=["lat", "lon"]), ["fatal", "serious"], totals=people)
    # the shares of deaths by road user: the latest five years in which the records mark road users
    sp = WEB / "denver" / "summary.json"
    s = json.loads(sp.read_text(encoding="utf-8"))
    yrs = [y for y in s["years"] if y < DEN_NEW_FORM][-5:]
    tot = {u: sum(v[s["years"].index(y)] for y in yrs) for u, v in s["deaths_by_user"].items() if u != "Other"}
    s["death_shares"] = {"years": [yrs[0], yrs[-1]], **{u: round(t / sum(tot.values()) * 100, 1) for u, t in tot.items()}}
    write_json(sp, s, pretty=True)


def virginiabeach() -> None:
    virginia("virginiabeach")


def richmond() -> None:
    virginia("richmond")


def norfolk() -> None:
    virginia("norfolk")

if __name__ == "__main__":
    for name in sys.argv[1:]:
        globals()[name]()
