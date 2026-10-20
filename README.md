# Road danger

How dangerous are a city's roads once you account for how many people are there and how much they travel? This repo builds the same set of files for every city with open collision data, so the cities can be mapped and compared on [logan-daniels.com](https://logan-daniels.com).

It grows out of my [London road safety](https://logan-daniels.com/projects/road-safety/) project (repo `london-road-safety`, tag `london-v1`), whose pipeline is ported here as the first city.

## Layout

- `pipeline/common/`: the shared schema, exposure maths, exporters and validator, plus loaders for sources that cover many cities (`stats19.py` and `dft.py` for Great Britain, `nomis.py` for the census in England and Wales, `fetch.py` for ArcGIS and Socrata portals).
- `pipeline/cities/<slug>/`: `download.py` and `build.py` for each city.
- `pipeline/index.py`: writes `data/web/cities.json`, the list the site's city switcher reads.
- `data/raw/` and `data/interim/`: downloads and lean Parquet cuts. Git ignores both.
- `data/web/<slug>/`: the files the site serves, described in [SCHEMA.md](SCHEMA.md).
- [SOURCES.md](SOURCES.md): every dataset's URL, licence, attribution and access date.
- [PROGRESS.md](PROGRESS.md), [DECISIONS.md](DECISIONS.md) and [HANDOVER.md](HANDOVER.md): the working notes.

## Run it

    /opt/anaconda3/bin/python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
    .venv/bin/python -m pipeline.cities.london.build       # downloads what's missing, then builds data/web/london/
    .venv/bin/python -m pipeline.cities.london.check_v1    # the port must match London v1 exactly
    .venv/bin/python -m pipeline.common.validate           # checks every city against the schema
    .venv/bin/python -m pipeline.index                     # rebuilds data/web/cities.json

API keys, where a portal offers them, go in `~/.config/road-danger/keys.env` (`SOCRATA_APP_TOKEN=`, `CENSUS_API_KEY=`), never in the repo.

## Cities

| City | Areas | Years | Exposure |
|---|---|---|---|
| London | 625 wards (2011), 33 boroughs, 1,950 counted road stretches | 2010 to 2025 | Workday and resident population, walking to work (2011 Census); motor, cycle and bus traffic (DfT) |
| Birmingham, Bristol, Cardiff, Leeds, Liverpool, Manchester, Newcastle upon Tyne, Sheffield | 2011 wards (26 to 40 each), counted road stretches | 2010 to 2025 | As London, without boroughs; residents from Census 2021 |
| Toronto | 158 neighbourhoods | 2006 to 2023 (deaths to 2025) | Residents and walking to work (2021 Census) |
