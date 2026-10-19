"""London in the common schema: 2011 wards and boroughs, STATS19 from 2010 (a port of London v1).

    .venv/bin/python -m pipeline.cities.london.build
"""
from __future__ import annotations

import geopandas as gpd
import pandas as pd

from ...common import dft, stats19
from ...common.export import flat_counts, report, write_areas, write_json, yearly
from ...common.exposure import aadf_to_mkm
from ...common.geo import points_in_areas
from ...common.schema import SCHEMA_VERSION, SEVERITIES, USERS, dirs
from ...common.summary import summarize
from . import download

SLUG = "london"
FORCES = [1, 48]  # Metropolitan Police and City of London Police
AREA_COLS = ["gss_code", "name", "borough", "lb_gss_cd"]
POPULATION = {"value": 8_799_800, "year": 2021, "source": "ONS, Census 2021: usual residents of Greater London",
              "url": "https://www.ons.gov.uk/peoplepopulationandcommunity/populationandmigration/populationestimates/"
                     "bulletins/populationandhouseholdestimatesenglandandwales/census2021"}


def shapes(raw):
    read = lambda f: (lambda g: g.set_crs(27700) if g.crs is None else g.to_crs(27700))(gpd.read_file(raw / "boundaries" / f))
    return read("wards_2011.shp").rename(columns=str.lower), read("boroughs.shp").rename(columns=str.lower)


def river(wards: gpd.GeoDataFrame, boroughs: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """The Thames, for orientation: inside the 2011 wards but outside the boroughs' land boundaries."""
    water = gpd.GeoSeries([wards.union_all().difference(boroughs.union_all())], crs=27700).explode(index_parts=False)
    water = water[water.area > 50_000].buffer(3).buffer(-3).simplify(15)
    return gpd.GeoDataFrame(geometry=water.to_crs(4326))


def main() -> None:
    download.main()
    raw, _, web = dirs(SLUG)
    wards, boroughs = shapes(raw)

    # Collisions recorded by London's two police forces, matched to the 2011 ward they happened in
    col = stats19.collisions(forces=FORCES, columns=["collision_index", "collision_year", "location_easting_osgr",
                                                     "location_northing_osgr", "first_road_class"])
    n_police = len(col)
    col = col[(col["location_easting_osgr"] > 0) & (col["location_northing_osgr"] > 0)]
    col, outside = points_in_areas(col, "location_easting_osgr", "location_northing_osgr", 27700, wards, AREA_COLS, 100)
    print(f"collisions: {n_police:,} recorded since 2010; {n_police - len(col) - outside:,} without coordinates; "
          f"{outside:,} outside London; {len(col):,} matched to wards")

    cas = stats19.with_severity(stats19.casualties(col["collision_index"]))
    cas = cas.merge(col[["collision_index", "first_road_class"] + AREA_COLS], on="collision_index", how="inner")
    cas["counted"] = cas["first_road_class"].isin(stats19.MAJOR_ROAD_CLASSES)  # the roads DfT counts traffic on
    years = list(range(2010, int(cas["year"].max()) + 1))
    print(f"casualties: {len(cas):,}, {years[0]} to {years[-1]}; {cas['counted'].mean() * 100:.1f}% on major roads")
    _, interim, _ = dirs(SLUG)  # London's matched records, for links.py
    col.rename(columns={"collision_year": "year"})[["collision_index", "year", "gss_code", "lb_gss_cd"]].to_parquet(
        interim / "collisions.parquet", index=False)
    cas[["collision_index", "year", "road_user", "fatal", "serious", "slight", "gss_code", "lb_gss_cd", "counted"]].to_parquet(
        interim / "casualties.parquet", index=False)

    # Exposure: 2011 Census populations, and DfT traffic (all roads for boroughs; counted major roads for both)
    wp = pd.read_csv(raw / "workday_population_2011.csv").set_index("geography_code")["population"]
    rp = pd.read_csv(raw / "resident_population_2011.csv").set_index("geography_code")["population"]
    walk = pd.read_csv(raw / "walk_to_work_2011.csv").set_index("geography_code")["walkers"]
    la = dft.la_traffic()
    la = la[la.index.astype(str).str.startswith("E09")]
    a = dft.aadf()
    a = a[(a["region_name"] == "London") & (a["road_type"] == "Major") & a["year"].between(years[0], years[-1])].copy()
    for src, name in (("all_motor_vehicles", "t"), ("pedal_cycles", "cy"), ("buses_and_coaches", "bu")):
        a[name] = aadf_to_mkm(a[src], a["link_length_km"])
    pts = gpd.GeoDataFrame(a, geometry=gpd.points_from_xy(a["easting"], a["northing"]), crs=27700)
    j = gpd.sjoin_nearest(pts, wards[["gss_code", "geometry"]], how="inner", max_distance=150)
    j = j[~j.index.duplicated()]
    ward_tr = {k: j.pivot_table(index="gss_code", columns="year", values=k, aggfunc="sum") for k in ("t", "cy", "bu")}
    borough_tr = {"t": la, **{k: a.pivot_table(index="local_authority_code", columns="year", values=k, aggfunc="sum")
                              for k in ("cy", "bu")}}

    def level(key, codes, traffic):
        c = flat_counts(cas, key, codes, years, USERS, SEVERITIES)
        m = flat_counts(cas[cas["counted"]], key, codes, years, USERS, SEVERITIES)
        return {code: {"pop": [int(wp.get(code, 0)), int(rp.get(code, 0)), int(walk.get(code, 0))], "c": c[code], "m": m[code],
                       **{k: yearly(t, code, years, 1 if k == "t" else 2) for k, t in traffic.items()}} for code in codes}

    ward_codes = list(wards["gss_code"])
    borough_codes = sorted(cas["lb_gss_cd"].dropna().unique())
    data = {
        "schema": SCHEMA_VERSION, "slug": SLUG, "years": years, "users": USERS, "severities": SEVERITIES,
        "values": dft.casualty_values(),
        "population": [
            {"key": "w", "label": "Workday population", "per": 10_000, "year": 2011},
            {"key": "r", "label": "Residents", "per": 10_000, "year": 2011},
            {"key": "walk", "label": "Walking to work", "per": 1_000, "year": 2011, "user": "Pedestrian"},
        ],
        "traffic": [
            {"key": "t", "label": "Motor traffic", "unit": "vehicle-km", "per": 100},
            {"key": "cy", "label": "Cycle traffic", "unit": "km cycled", "per": 10, "user": "Cyclist"},
            {"key": "bu", "label": "Bus traffic", "unit": "bus-km", "per": 10, "user": "Bus passenger"},
        ],
        "counted_roads": "major roads (motorways and A roads)",
        "levels": [
            {"key": "wards", "label": "Wards", "file": "areas.geojson",
             "roads": {"t": "counted", "cy": "counted", "bu": "counted"}, "areas": level("gss_code", ward_codes, ward_tr)},
            {"key": "boroughs", "label": "Boroughs", "file": "boroughs.geojson",
             "roads": {"t": "all", "cy": "counted", "bu": "counted"}, "areas": level("lb_gss_cd", borough_codes, borough_tr)},
        ],
        "extras": {"logos": download.logos(), "outline": "boroughs.geojson", "water": "river.geojson"},
    }
    write_json(web / "map.json", data)
    write_areas(wards, web / "areas.geojson", "gss_code", "name", "borough", tolerance=15)
    write_areas(boroughs, web / "boroughs.geojson", "gss_code", "name", tolerance=30)
    river(wards, boroughs).to_file(web / "river.geojson", driver="GeoJSON", layer_options={"COORDINATE_PRECISION": 5})
    write_json(web / "summary.json", summarize(SLUG, cas, years, USERS, POPULATION["value"], POPULATION["year"], ksi=True), pretty=True)
    write_json(web / "meta.json", meta(years, len(ward_codes), len(borough_codes)), pretty=True)
    report(web)


def meta(years: list[int], n_wards: int, n_boroughs: int) -> dict:
    return {
        "schema": SCHEMA_VERSION, "slug": SLUG, "name": "London", "country": "United Kingdom", "country_code": "GB",
        "nation": "England", "centre": [51.5074, -0.1278],
        "boundary": {"description": "Greater London: the 32 London boroughs and the City of London",
                     "source": "London Datastore, statistical GIS boundary files (2011 wards)",
                     "url": "https://data.london.gov.uk/dataset/statistical-gis-boundary-files-london"},
        "population": POPULATION,
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Died within 30 days of the collision", "fatal_days": 30,
            "serious": ("Serious injury as defined in STATS19 (for example, a fracture or a hospital stay), using DfT's "
                        "adjusted estimates, which correct for police forces moving to injury-based recording"),
            "slight": "Slight injury as defined in STATS19, adjusted in the same way",
            "reported": "Collisions on public roads reported to the police, involving at least one vehicle and one casualty",
        },
        "severity_map": {"fatal": "casualty_severity 1", "serious": "casualty_adjusted_severity_serious",
                         "slight": "1 minus fatal and adjusted serious"},
        "user_map": {"Pedestrian": "casualty_type 0", "Cyclist": "1", "Motorcyclist": "2, 3, 4, 5, 23, 97",
                     "Car occupant": "8 (taxi or private hire car), 9 (car)", "Bus passenger": "10 (minibus), 11 (bus or coach)",
                     "Other": "every other casualty type, including goods vehicle occupants and e-scooter riders"},
        "comparable": {"ksi": "stats19"},
        "levels": [
            {"key": "wards", "label": "Wards", "count": n_wards, "boundary": "2011 wards, with the City of London as one area"},
            {"key": "boroughs", "label": "Boroughs", "count": n_boroughs, "boundary": "The 32 boroughs and the City of London"},
        ],
        "match": "Collisions recorded by the Metropolitan Police and City of London Police, placed in the 2011 ward they "
                 "happened in (strictly inside, or within 100 m of an edge)",
        "sources": [
            {"name": "DfT road casualty statistics (STATS19)", "url": stats19.URL.format("collision"),
             "licence": "Open Government Licence v3.0"},
            {"name": "DfT road traffic statistics (count points and local authority estimates)",
             "url": "https://roadtraffic.dft.gov.uk/downloads", "licence": "Open Government Licence v3.0"},
            {"name": "DfT RAS4001, average value of preventing a reported casualty", "url": dft.TABLES,
             "licence": "Open Government Licence v3.0"},
            {"name": "2011 Census tables WD102EW, KS101EW and QS701EW, via Nomis", "url": "https://www.nomisweb.co.uk/",
             "licence": "Open Government Licence v3.0"},
            {"name": "London Datastore statistical GIS boundary files", "url": download.GIS_ZIP,
             "licence": "Open Government Licence v3.0"},
            {"name": "OS Open Roads (road geometry for the road-by-road map)",
             "url": "https://www.ordnancesurvey.co.uk/products/os-open-roads", "licence": "Open Government Licence v3.0"},
        ],
        "links": "Stretches of motorway and A road around each DfT count point, rebuilt from OS Open Roads; collisions "
                 "on a numbered major road are matched to the nearest link with that number within 50 m",
        "attribution": ("Contains public sector information licensed under the Open Government Licence v3.0: DfT, ONS "
                        "(Nomis) and the Greater London Authority. Contains National Statistics and OS data, Crown "
                        "copyright and database right."),
        "caveats": [
            "Only collisions reported to the police are included; many slight injuries are never reported.",
            "Workday population comes from the 2011 Census because the 2021 Census took place during lockdown.",
            "Traffic is counted only on major roads, so traffic rates compare casualties on major roads with the traffic on them.",
            "2020 and 2021 include lockdowns, when traffic fell sharply.",
        ],
    }


if __name__ == "__main__":
    main()
