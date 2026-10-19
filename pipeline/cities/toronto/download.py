"""Toronto's inputs.

- Toronto Police Service (TPS) KSI open data: one row per person involved in a collision in which someone was
  killed or seriously injured, located, since 2006. TPS counts a death if it happens within 365 days.
- TPS Traffic Collisions open data, fatal occurrences only: deaths within 30 days, since 2014, for the headline.
- City of Toronto: the 158 neighbourhoods and their 2021 Census profiles (population).
"""
from __future__ import annotations

import pandas as pd

from ...common.fetch import arcgis, fetch, get_json
from ...common.schema import dirs

SLUG = "toronto"
KSI = "https://services.arcgis.com/S9th0jAJ7bqgIRjw/ArcGIS/rest/services/TOTAL_KSI/FeatureServer/0"
COLLISIONS = "https://services.arcgis.com/S9th0jAJ7bqgIRjw/ArcGIS/rest/services/Traffic_Collisions_Open_Data/FeatureServer/0"
CKAN = "https://ckan0.cf.opendata.inter.prod-toronto.ca/api/3/action/package_show"


def ckan(package: str, contains: str) -> str:
    """The download URL of the first resource in a City of Toronto open data package whose name contains `contains`."""
    res = get_json(CKAN, {"id": package})["result"]["resources"]
    return next(r["url"] for r in res if contains.lower() in r["name"].lower())


def main() -> None:
    raw, _, _ = dirs(SLUG)
    if not (raw / "ksi.csv").exists():
        pd.DataFrame(arcgis(KSI)).to_csv(raw / "ksi.csv", index=False)
    if not (raw / "fatal_collisions.csv").exists():
        try:
            rows = arcgis(COLLISIONS, where="FATALITIES > 0")
        except RuntimeError:  # if FATALITIES is stored as text
            rows = [r for r in arcgis(COLLISIONS, fields="OCC_DATE,OCC_YEAR,FATALITIES,HOOD_158,LAT_WGS84,LONG_WGS84")
                    if str(r.get("FATALITIES") or "0").strip() not in ("0", "", "None")]
        pd.DataFrame(rows).to_csv(raw / "fatal_collisions.csv", index=False)
    fetch(ckan("neighbourhoods", "Neighbourhoods - 4326.geojson"), raw / "neighbourhoods.geojson")
    fetch(ckan("neighbourhood-profiles", "2021-158"), raw / "neighbourhood_profiles_2021.xlsx")
    for f in sorted(raw.iterdir()):
        print(f"  {f.name}: {f.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
