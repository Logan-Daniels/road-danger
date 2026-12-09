# Where are the roads most dangerous?

[![tests](https://github.com/Logan-Daniels/road-danger/actions/workflows/tests.yml/badge.svg)](https://github.com/Logan-Daniels/road-danger/actions/workflows/tests.yml)

The data pipeline behind **[Where are the roads most dangerous?](https://logan-daniels.com/projects/road-danger/)**, a study of the people killed and injured on the roads of 177 cities in 23 countries (as of December 2026). Every city is measured the same way: against the people who are there on a working day (its workday population), against its residents, and, where traffic is counted, road by road against the traffic itself.

It grew out of my [London road safety](https://logan-daniels.com/projects/road-safety/) project from 2024, whose pipeline was ported here as the first city and still reproduces its figures exactly.

## What it does

1. **Gathers** each city's own records of people killed and injured on its roads, from its police, its government or its national statistics office: crash records with coordinates, yearly tables, census and register populations, commuting data and traffic counts. No two publish the same way.
2. **Places** each casualty in the smallest areas that the city's population figures cover, by its coordinates; in British cities, crashes on main roads are also matched to the stretch of road they happened on.
3. **Measures** casualties a year per resident and per workday population (residents, minus employed residents, plus the people who work in the area: one definition everywhere), and per vehicle-km on counted main roads, with rates on quiet stretches pulled toward the average (empirical Bayes) so one bad crash doesn't top the map.
4. **Checks** every output: a schema check, a data audit (workday ratios, each city against its country's median, gaps and short years, the deaths placed on the map against the headline, each road user's series), sensitivity tests for every finding on the page, and a browser smoke test of every city.

Every number on the page comes from the files this pipeline writes; nothing is typed by hand.

## How it fits together

```mermaid
flowchart LR
    S["Each city's sources<br/>police and city records, censuses,<br/>commuting registers, traffic counts"] --> B["Builders<br/>pipeline/cities/"]
    C["Shared loaders and maths<br/>pipeline/common/"] --> B
    B --> W["One data contract per city<br/>data/web/{slug}/<br/>(SCHEMA.md)"]
    W --> V["Schema check<br/>pipeline.common.validate"]
    W --> I["City index, workday rates<br/>pipeline.index"]
    I --> A["Data audit<br/>pipeline.audit"]
    I --> R["Sensitivity tests and build facts<br/>pipeline.robustness, site_facts"]
    A --> P["The page on logan-daniels.com"]
    R --> P
    P --> Q["Checks on the live page<br/>tools/: smoke test, phone check, links"]
```

## Layout

- `pipeline/common/`: the shared schema and exporters, the validator, exposure maths (`exposure.py`, including empirical Bayes), and loaders for sources that cover many cities: Great Britain (`stats19.py`, `dft.py`, `nomis.py`, `gb_links.py`), the US (`us.py`, `lodes.py`, `hpms.py`), Canada (`canada.py`), Australia (`abs.py`), city-wide workday population (`workday_city.py`), and downloads with retries and portal paging (`fetch.py`).
- `pipeline/cities/`: one builder per city, or one per country where a national source covers several (`gb.py`, `usa.py`, `japan.py`, `nrw.py`, `netherlands.py`, `finland.py` and others).
- `pipeline/index.py` writes `data/web/cities.json` (each city's rates on both denominators, its trend and who was killed); `pipeline/tidy.py`, `pipeline/audit.py`, `pipeline/robustness.py` and `pipeline/site_facts.py` tidy, audit, test and describe the outputs; `pipeline/sync_site.py` copies them to the site.
- `pipeline/infra/`: the street-changes study (20 mph limits and cycle tracks from OpenStreetMap's edit history, through the ohsome API or the Overpass API's history, against casualties).
- `tools/`: checks of the live site: `smoke_site.py` (every city in headless Chrome), `phone_check.py` (the biggest cities on a slowed phone) and `link_check.py` (every source link).
- `data/web/`: the files the site serves, described in [SCHEMA.md](SCHEMA.md). Raw downloads (`data/raw/`, `data/interim/`) aren't in the repo; each builder fetches what's missing.
- [SOURCES.md](SOURCES.md) lists every dataset with its licence and attribution; the page's method, caveats and sensitivity sections explain the judgement calls.

## Run it

    python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
    .venv/bin/python -m pipeline.cities.gb leeds        # build one city (it downloads what's missing)
    .venv/bin/python -m pipeline.common.validate        # every city against the schema
    .venv/bin/python -m pipeline.index                  # cities.json, with workday rates
    .venv/bin/python -m pipeline.audit                  # the data audit: expect 0 flagged
    .venv/bin/python -m pipeline.sync_site              # robustness tests, build facts and the site's copies
    .venv/bin/python -m pytest                          # unit tests of the method (run on every push)
    .venv/bin/ruff check --select F pipeline tools tests   # lint: unused imports, undefined names, repeated keys

API keys, where a portal offers them, go in `~/.config/road-danger/keys.env` (`SOCRATA_APP_TOKEN=`, `CENSUS_API_KEY=`), never in the repo.

## Stack

Python 3.12 with pandas, GeoPandas, Shapely and PyArrow (Parquet for the large national files); the site is Astro with Leaflet, hosted on Cloudflare.

## Licences

The code is mine. The data in `data/web/` are derived from open government and city data under their own licences, listed source by source in [SOURCES.md](SOURCES.md) and on each city's page; the base map is © OpenStreetMap contributors.
