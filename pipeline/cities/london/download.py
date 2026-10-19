"""London's own inputs: 2011 ward and borough boundaries, 2011 Census populations and walking to work, and
borough logos. STATS19 and DfT traffic are shared with every British city (pipeline/common).

Files London v1 already downloaded are cloned from ~/Documents/GitHub/london-road-safety instead of fetched again."""
from __future__ import annotations

import io
import json
import pickle
import zipfile
from pathlib import Path

import requests

from ...common import dft, nomis, stats19
from ...common.fetch import UA, fetch
from ...common.schema import ROOT, dirs

SLUG = "london"
V1 = ROOT.parent / "london-road-safety" / "data" / "raw"
GIS_ZIP = ("https://data.london.gov.uk/download/statistical-gis-boundary-files-london/"
           "9ba8c833-6370-4b11-abdc-314aa020d5e0/statistical-gis-boundaries-london.zip")
SHAPES = {"London_Ward_CityMerged": "wards_2011", "London_Borough_Excluding_MHW": "boroughs"}
LOGOS = Path(__file__).with_name("logos.json")
DS105 = Path.home() / "Documents/LSE/Antiquated Courses/DS105/ds105w-project-khennys-kangaroos/data/borough_logos.pkl"
LOGO_OVERRIDES = {"Wandsworth": "https://upload.wikimedia.org/wikipedia/en/4/49/Wandsworth_Council_logo.svg"}


def boundaries(raw: Path) -> None:
    b = raw / "boundaries"
    if all((b / f"{n}.shp").exists() for n in SHAPES.values()):
        return
    b.mkdir(parents=True, exist_ok=True)
    if (V1 / "boundaries" / "wards_2011.shp").exists():
        for f in (V1 / "boundaries").iterdir():
            fetch("", b / f.name, mirror=f)
        return
    r = requests.get(GIS_ZIP, headers=UA, timeout=300)
    r.raise_for_status()
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        for member in z.namelist():
            stem = Path(member).stem
            if stem in SHAPES and "/ESRI/" in member:
                (b / f"{SHAPES[stem]}{Path(member).suffix}").write_bytes(z.read(member))


def census(raw: Path) -> None:
    for name in ("workday_population_2011.csv", "resident_population_2011.csv", "walk_to_work_2011.csv"):
        if (V1 / name).exists():
            fetch("", raw / name, mirror=V1 / name)
    nomis.table("WD102EW", "NM_151_1", "All usual residents", raw / "workday_population_2011.csv")  # present on a workday
    nomis.table("KS101EW", "NM_144_1", "All usual residents", raw / "resident_population_2011.csv")  # living there
    nomis.table("QS701EW", "NM_568_1", "On foot", raw / "walk_to_work_2011.csv", value="walkers")   # walk to work


def logos() -> dict:
    """Borough logo links (Wikimedia), first collected for my 2024 DS105 map. Kept in the repo as logos.json."""
    if not LOGOS.exists():
        found = pickle.load(open(DS105, "rb")) if DS105.exists() else {}
        LOGOS.write_text(json.dumps({**found, **LOGO_OVERRIDES}, indent=1, sort_keys=True))
    return json.loads(LOGOS.read_text())


def main() -> None:
    raw, _, _ = dirs(SLUG)
    print("London inputs")
    boundaries(raw)
    census(raw)
    logos()
    print("Shared British inputs")
    stats19.ensure()
    dft.aadf()
    dft.la_traffic()
    dft.casualty_values()


if __name__ == "__main__":
    main()
