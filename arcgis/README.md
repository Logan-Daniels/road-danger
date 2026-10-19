# ArcGIS layers

Layers ready to add to ArcGIS Online or ArcGIS Pro. Each is GeoJSON in WGS84; in ArcGIS Online, choose Content, New item, then drag the file in and let it create a hosted feature layer.

## `london_links.geojson`: danger for each road's traffic

One line per counted stretch of London's motorways and A roads (1,950 stretches around DfT count points), built by `pipeline/cities/london/links.py`. Fields, for 2022 to 2025 (`_2022_25`) and 2015 to 2019 (`_2015_19`):

| Field | Meaning |
|---|---|
| `count_point`, `road`, `borough`, `length_km` | The DfT count point, road number, borough and the road length the traffic applies to |
| `years_…` | Years in the period with a traffic count or estimate |
| `mvkm_…` | Million vehicle-km a year |
| `ksi_…`, `collisions_…` | People killed or seriously injured, and collisions, a year (counted years only) |
| `ksi_rate_…`, `collision_rate_…` | The same per 100 million vehicle-km |
| `ksi_rate_eb_…`, `collision_rate_eb_…` | Those rates shrunk toward London's pooled rate by empirical Bayes, so short or quiet stretches don't top the map by chance. Style the map on these. |

Suggested styling: graduated colours on `ksi_rate_eb_2022_25` (quantiles, 6 classes), line width 2 to 3 pt, over a light grey basemap.

Credit: Contains OS data © Crown copyright and database right 2026. Contains public sector information licensed under the Open Government Licence v3.0 (DfT road casualty and road traffic statistics).
