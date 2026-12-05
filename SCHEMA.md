# Output schema, version 1

Every city writes the same files to `data/web/<slug>/`, and the site reads them as they are, so adding a city needs no new site code. `pipeline/common/validate.py` checks every rule below that a script can check.

## Conventions

- **Road users**, in this order: Pedestrian, Cyclist, Motorcyclist, Car occupant, Bus passenger, Other. A city lists only the groups its source separates, keeping this order; anyone else goes into Other.
- **Severities**, in this order: `fatal`, `serious`, `slight`, using whichever the source has. A source that only separates killed from injured exports `fatal` only, and its `meta.json` says so.
- **Counts are people** (casualties), not collisions. Where a source publishes adjusted severities (STATS19), one person can count as a fraction of serious and a fraction of slight, so counts are rounded to 2 decimal places rather than whole numbers.
- **Years** are calendar years, and only complete years are exported.
- **Traffic** is in millions of kilometres a year (vehicle-km, km cycled, bus-km). In a yearly series, 0 means the area had no counted traffic that year, not that it had no traffic.
- **Numbers** in web JSON are rounded, and whole numbers are written without a decimal point. NaN and infinity are never written.
- **Geometry** is WGS84 (EPSG:4326) with 5 decimal places (about 1 m), simplified in a metric projection first.

## `meta.json`

Read by people and by the page's notes and credits.

| Field | Meaning |
|---|---|
| `schema`, `slug`, `name` | Schema version (1), URL slug, display name |
| `country`, `country_code`, `nation` | Country name, ISO 3166-1 alpha-2 code, and optionally a nation or state |
| `centre` | `[lat, lon]` of the city centre, for the map and for choosing the nearest city |
| `boundary` | `description` of the area as the city or its government publishes it, `source`, `url` |
| `population` | `value`, `year`, `source`, `url`: the published resident population used for every per-100,000 rate |
| `years` | `[first, last]` |
| `definitions` | Plain-English definitions: `fatal` and `fatal_days` (30 is the international standard), `serious`, `slight`, `reported` |
| `severity_map`, `user_map` | How the source's own categories map to ours |
| `comparable` | `{"ksi": "<group>"}`: KSI is compared only between cities in the same group (all STATS19 cities are `stats19`). `null` where it can't be compared |
| `levels` | The area levels on the map, finest first: `key`, `label`, `count`, `boundary` |
| `match` | How collisions were placed in areas |
| `sources` | `name`, `url`, `licence` for each dataset |
| `attribution` | The credit line the licences require |
| `caveats` | Short plain-English warnings shown with the city |

## `map.json`

The data behind the area map. Present only where located records allow a map.

```json
{
  "schema": 1, "slug": "london",
  "years": [2010, 2011],
  "users": ["Pedestrian", "Cyclist", "Motorcyclist", "Car occupant", "Bus passenger", "Other"],
  "severities": ["fatal", "serious", "slight"],
  "values": {"currency": "GBP", "price_year": 2025, "fatal": 2613524, "serious": 293687, "slight": 22640, "source": "DfT RAS4001"},
  "population": [{"key": "w", "label": "Workday population", "per": 10000, "year": 2011}],
  "traffic": [{"key": "t", "label": "Motor traffic", "unit": "vehicle-km", "per": 100}],
  "counted_roads": "major roads (motorways and A roads)",
  "levels": [
    {"key": "wards", "label": "Wards", "file": "areas.geojson", "roads": {"t": "counted"},
     "areas": {"E05000026": {"pop": [12345], "c": [0, 1.2], "m": [0, 0.8], "t": [3.1, 0]}}}
  ],
  "extras": {"logos": {}, "outline": "boroughs.geojson", "water": "river.geojson"}
}
```

- `values` (optional): the cost to society of each casualty, for the cost view. `null` where there's no official figure.
- `population`: the population exposures, in the order of each area's `pop` array. A rate is casualties a year ÷ population × `per`. `user` (optional) is the road-user group the measure suits, which the page selects with it (walking to work suits pedestrians). `when` (optional) names the source period where it isn't a census year, such as "2019 to 2023 American Community Survey".
- Population keys: `r` residents; `w` workday population, one definition everywhere: residents, minus employed residents, plus the people who work in the area (so people working from home count where they live); `walk` people walking to work (`user: Pedestrian`); `d` daytime population, which also moves students (Tokyo only, not used as workday population). `pipeline.index` prefers `w` for a city's rates and the page opens its map on `w` where it exists.
- `traffic`: the traffic exposures. Each area has one yearly series per key. A rate is casualties ÷ traffic (millions of km) × `per`, so `per: 100` means per 100 million km. Rates use only the years in which the area had counted traffic, for both casualties and traffic (`exposure.matched_years`).
- `levels[].roads`: for each traffic key, `counted` compares the traffic with casualties on counted roads (array `m`), and `all` compares it with casualties on all roads (array `c`), for traffic estimates that cover every road.
- `areas[id].c`: casualties on all roads, a flat array laid out year × road user × severity: the value for year `y`, user `u` and severity `s` is at `(y * U + u) * S + s`.
- `areas[id].m` (optional): the same, on counted roads only.
- `extras` (optional): city-specific layers. `outline` is drawn over the finest level; `water` is drawn for orientation; `logos` maps an area or parent name to a logo URL for popups.

## Area GeoJSON (`areas.geojson`, and one file per coarser level)

Polygons with three properties: `id` (matching `map.json`), `n` (name) and, optionally, `p` (the parent area's name, such as the borough).

## `links.geojson`

Where traffic counts come with road geometry: one feature per counted stretch of road (the links around one count point), so danger can be rated for each road's own traffic rather than for an area. Properties:

- `id` (count point), `n` (road number), `p` (local authority) and `km` (road length used for traffic, in km);
- yearly series, one value per year in `map.json`'s `years`: `t` (million vehicle-km; 0 means not counted that year), `x` (collisions), and `f`, `s` and `l` (people killed, seriously injured and slightly injured, adjusted where the source adjusts).

The page sums only the years in which a stretch was counted, then shrinks each stretch's rate toward the city's pooled rate by empirical Bayes (`exposure.eb_rates`, ported to the browser), so short or quiet stretches don't top the map by chance. `links_summary.json` holds the matching checks, the pooled rate and the highest stretches for the latest period, for any number quoted in text. The British method is in `pipeline/common/gb_links.py`.

## `summary.json`

City totals for the comparison view, one value per year in `years`: `deaths`, `deaths_per_100k`, `deaths_by_user`, and where definitions allow it `ksi` and `ksi_per_100k`. `recent` averages the latest five years, and `death_shares` gives each road-user group's share of deaths over the same years.

## `data/web/cities.json`

The list the city switcher reads, built by `pipeline/index.py` from every city's `meta.json` and `summary.json`: slug, name, country and code, centre, population, years, whether there's a map or links, the KSI group, and the recent averages.

## `cities.json`

Written by `pipeline/index.py` from every city's files: `slug`, `name`, `country`, `country_code`, `centre`, `population` (headline residents), `years`, `map`, `links`, `ksi_group`, `recent` (latest five years: `deaths`, `deaths_per_100k` per resident, and where the city has workday population `deaths_per_100k_w`, plus `ksi` and `ksi_per_100k`, `ksi_per_100k_w` for STATS19 cities), `fatal_days`, `serious`, `unit`, `totals_unit`, `fatal_rule`, `denom` (`w` where the city has workday population, else `r`) and `workday` (null, or `ratio` of workday population to residents over the map's areas, `value` = headline residents times `ratio`, `year` and `when` of its source).

## `audit.json`

Written by `pipeline/audit.py`: the thresholds, and for each city its workday ratio, the share of the headline's deaths placed on its map (`placed`), whether its source splits road users (`users_split`) and its findings, each with a `check`, a message and, where it is explained, the reason.
