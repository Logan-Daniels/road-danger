# Sources

Every dataset the pipeline uses: where it comes from, its licence, the attribution it requires and when it was fetched. Download scripts keep these URLs, so anything deleted to save space can be fetched again.

## Shared: Great Britain

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| DfT road casualty statistics (STATS19): collisions and casualties, 1979 to the latest published year | https://data.dft.gov.uk/road-accidents-safety-data/dft-road-casualty-statistics-collision-1979-latest-published-year.csv and the matching `casualty` file | Open Government Licence v3.0 | 19 October 2026 |
| DfT road traffic statistics: annual average daily flow at every count point | https://storage.googleapis.com/dft-statistics/road-traffic/downloads/data-gov-uk/dft_traffic_counts_aadf.zip | Open Government Licence v3.0 | 19 October 2026 |
| DfT road traffic statistics: traffic on all roads by local authority | https://storage.googleapis.com/dft-statistics/road-traffic/downloads/data-gov-uk/local_authority_traffic.csv | Open Government Licence v3.0 | 19 October 2026 |
| DfT table RAS4001: average value of preventing a reported casualty | https://www.gov.uk/government/statistical-data-sets/reported-road-accidents-vehicles-and-casualties-tables-for-great-britain (file: https://assets.publishing.service.gov.uk/media/6ab260708cb3c0580e500f9a/ras4001.ods) | Open Government Licence v3.0 | 19 October 2026 |

Attribution: "Contains public sector information licensed under the Open Government Licence v3.0."

Kept on disk: `data/interim/gb/stats19_collisions.parquet` and `stats19_casualties.parquet` (2010 onwards, the columns listed in `pipeline/common/stats19.py`) and `dft_aadf.parquet` (2010 onwards). The national CSVs are deleted after the cut.

## London

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| London Datastore statistical GIS boundary files: 2011 wards (City of London merged) and boroughs | https://data.london.gov.uk/dataset/statistical-gis-boundary-files-london | Open Government Licence v3.0 | 19 October 2026 |
| 2011 Census WD102EW (workday population), KS101EW (usual residents) and QS701EW (method of travel to work), by 2011 ward and local authority, via Nomis | https://www.nomisweb.co.uk/ | Open Government Licence v3.0 | 19 October 2026 |
| Census 2021 usual residents of Greater London (8,799,800) | https://www.ons.gov.uk/peoplepopulationandcommunity/populationandmigration/populationestimates/bulletins/populationandhouseholdestimatesenglandandwales/census2021 | Open Government Licence v3.0 | 19 October 2026 |
| Borough logos (linked, not copied) | Wikimedia, listed in `pipeline/cities/london/logos.json` | Each logo belongs to its council | 2024 |

Attribution: "Contains National Statistics data © Crown copyright and database right. Contains Ordnance Survey data © Crown copyright and database right. Source: Office for National Statistics, licensed under the Open Government Licence v3.0."

## Shared: Great Britain road geometry

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| OS Open Roads (April 2026 release), Esri Shapefile for Great Britain | https://api.os.uk/downloads/v1/products/OpenRoads/downloads?area=GB&format=ESRI%C2%AE+Shapefile&redirect | Open Government Licence v3.0 | 20 October 2026 |

Attribution: "Contains OS data © Crown copyright and database right 2026." Kept on disk as the 606 MB zip in `data/raw/gb/`; each city reads only its own 100 km tiles from it.

## Toronto

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Toronto Police Service, KSI open data (people in collisions where someone was killed or seriously injured, 2006 to 2023) | https://services.arcgis.com/S9th0jAJ7bqgIRjw/ArcGIS/rest/services/TOTAL_KSI/FeatureServer/0 | Open Government Licence – Ontario | 20 October 2026 |
| Toronto Police Service, Traffic Collisions open data (fatal collisions only; deaths within 30 days, 2014 onwards) | https://services.arcgis.com/S9th0jAJ7bqgIRjw/ArcGIS/rest/services/Traffic_Collisions_Open_Data/FeatureServer/0 | Open Government Licence – Ontario | 20 October 2026 |
| City of Toronto, Neighbourhoods (158) | https://open.toronto.ca/dataset/neighbourhoods/ | Open Government Licence – Toronto | 20 October 2026 |
| City of Toronto, Neighbourhood Profiles, 2021 Census (residents; main mode of commuting) | https://open.toronto.ca/dataset/neighbourhood-profiles/ | Open Government Licence – Toronto | 20 October 2026 |
| Statistics Canada, 2021 Census: City of Toronto population (2,794,356) | https://www12.statcan.gc.ca/census-recensement/2021/dp-pd/prof/details/page.cfm?Lang=E&DGUIDlist=2021A00053520005 | Statistics Canada Open Licence | 19 October 2026 |

Attribution: "Contains information licensed under the Open Government Licence – Ontario (Toronto Police Service) and the Open Government Licence – Toronto (City of Toronto)."

## World

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Natural Earth 1:10m populated places (simple), for each country's population-weighted centre | https://naciscdn.org/naturalearth/10m/cultural/ne_10m_populated_places_simple.zip | Public domain | 20 October 2026 |

## Other British cities

Birmingham, Bristol, Cardiff, Leeds, Liverpool, Manchester, Newcastle upon Tyne and Sheffield use the shared British sources above, plus:

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| ONS Open Geography Portal: Local Authority Districts (December 2011) Boundaries GB BGC | https://services1.arcgis.com/ESMARspQHYMw9BZ9/arcgis/rest/services/Local_Authority_Districts_December_2011_GB_BGC_2022/FeatureServer/0 | Open Government Licence v3.0 | 20 October 2026 |
| ONS Open Geography Portal: Wards (December 2011) Boundaries EW BGC | https://services1.arcgis.com/ESMARspQHYMw9BZ9/arcgis/rest/services/Wards_December_2011_GCB_EW_2022/FeatureServer/0 | Open Government Licence v3.0 | 20 October 2026 |
| 2011 Census WD102EW, KS101EW and QS701EW (the same files as London's, covering every ward in England and Wales), via Nomis | https://www.nomisweb.co.uk/ | Open Government Licence v3.0 | 19 October 2026 |
| Census 2021 table TS001, usual residents by local authority, via Nomis (dataset NM_2021_1) | https://www.nomisweb.co.uk/datasets/c2021ts001 | Open Government Licence v3.0 | 20 October 2026 |

Attribution: "Source: Office for National Statistics, licensed under the Open Government Licence v3.0. Contains OS data © Crown copyright and database right."

## Scotland: Glasgow and Edinburgh

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Scottish Government, Intermediate Zone Boundaries 2011 (with 2011 Census residents, TotPop2011) | https://maps.gov.scot/ATOM/shapefiles/SG_IntermediateZoneBdry_2011.zip | Open Government Licence v3.0 | 20 October 2026 |
| National Records of Scotland, mid-year population estimates by council area, via Nomis (dataset NM_2002_1, latest year) | https://www.nomisweb.co.uk/datasets/pestsyoala | Open Government Licence v3.0 | 20 October 2026 |

Attribution: "Contains public sector information licensed under the Open Government Licence v3.0: the Scottish Government and National Records of Scotland."

## United States: Chicago

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| City of Chicago, Traffic Crashes: People (injured people only, 2018 onwards) | https://data.cityofchicago.org/d/u6pd-qa9d | City of Chicago Data Portal terms of use | 20 October 2026 |
| City of Chicago, Traffic Crashes: Crashes (crashes with injuries, for locations) | https://data.cityofchicago.org/d/85ca-t3if | City of Chicago Data Portal terms of use | 20 October 2026 |
| City of Chicago, Traffic Crashes: Vehicles (motorcycles, mopeds, buses and goods vehicles only, for occupants' road-user group) | https://data.cityofchicago.org/d/68nd-jvt3 | City of Chicago Data Portal terms of use | 20 October 2026 |
| City of Chicago, Boundaries: Community Areas | https://data.cityofchicago.org/d/igwz-8jzy | City of Chicago Data Portal terms of use | 20 October 2026 |
| U.S. Census Bureau, 2023 cartographic boundary files (Illinois places and tracts, 1:500,000) | https://www2.census.gov/geo/tiger/GENZ2023/shp/ | Public domain | 20 October 2026 |
| U.S. Census Bureau, ACS 2019 to 2023 5-year estimates B01003 and B08301 by tract, and 2020 Census P1 for the city (Census API) | https://api.census.gov/data/ | Public domain | 20 October 2026 |

Attribution: the City of Chicago's required disclaimer is in `pipeline/cities/chicago.py` and in Chicago's `meta.json`, so the site shows it with the map.

## United States: Austin, New York City, San Francisco and Washington, DC

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| City of Austin, Austin Crash Report Data: Crash Level Records (TxDOT CRIS; crashes with a death or serious injury) | https://data.austintexas.gov/d/y2wy-tgr5 | City of Austin open data terms of use | 20 October 2026 |
| NYPD Motor Vehicle Collisions: Person (people killed), Crashes (fatal crashes, for locations) and Vehicles (for occupants' vehicles), NYC Open Data | https://data.cityofnewyork.us/d/f55k-p6yu | NYC Open Data terms of use | 20 October 2026 |
| NYC Department of City Planning, 2020 Neighborhood Tabulation Areas | https://data.cityofnewyork.us/d/9nt8-h7nd | NYC Open Data terms of use | 20 October 2026 |
| City and County of San Francisco, Traffic Crashes Resulting in Injury: Victims Involved (DataSF) | https://data.sfgov.org/d/nwes-mmgh | Open Data Commons PDDL | 20 October 2026 |
| District of Columbia, Crashes in DC (crashes with an injury or death) | https://maps2.dcgis.dc.gov/dcgis/rest/services/DCGIS_DATA/Public_Safety_WebMercator/MapServer/24 | Creative Commons Attribution 4.0 | 20 October 2026 |
| U.S. Census Bureau boundary files, ACS and 2020 Census, as for Chicago, for Texas, New York, California and DC | https://www2.census.gov/geo/tiger/GENZ2023/shp/ and https://api.census.gov/data/ | Public domain | 20 October 2026 |

## France: Paris, Lyon and Marseille

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| ONISR, Bases de données annuelles des accidents corporels de la circulation routière (BAAC), 2019 to 2024: caractéristiques, usagers, véhicules | https://www.data.gouv.fr/datasets/53698f4ca3a729239d2036df/ | Licence Ouverte / Open Licence (Etalab) | 20 October 2026 |
| geo.api.gouv.fr: arrondissement boundaries and populations, and commune populations (IGN, INSEE) | https://geo.api.gouv.fr/ | Licence Ouverte / Open Licence (Etalab) | 20 October 2026 |

Kept on disk: `data/interim/fr/baac_accidents.parquet` and `baac_people.parquet`, cut to departments 75, 69 and 13; the national CSVs are deleted after the cut.
Attribution: "Source: Observatoire national interministériel de la sécurité routière (BAAC), data.gouv.fr; IGN and INSEE via geo.api.gouv.fr. Licence Ouverte."

## Spain: Barcelona

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Ajuntament de Barcelona, People involved in accidents managed by the Guàrdia Urbana (2016 to 2025; earlier files lack each person's injury) | https://opendata-ajuntament.barcelona.cat/data/en/dataset/accidents-persones-gu-bcn | Creative Commons Attribution 4.0 | 20 October 2026 |
| Ajuntament de Barcelona, districts and neighbourhoods (barris) | https://opendata-ajuntament.barcelona.cat/data/en/dataset/20170706-districtes-barris | Creative Commons Attribution 4.0 | 20 October 2026 |
| Ajuntament de Barcelona, municipal register (Padró) by neighbourhood, latest year (1 January 2026) | https://opendata-ajuntament.barcelona.cat/data/en/dataset/pad_mdbas | Creative Commons Attribution 4.0 | 20 October 2026 |

Attribution: "Ajuntament de Barcelona, Open Data BCN (CC BY 4.0)."

## Canada: Montréal

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Ville de Montréal, Collisions routières (2012 to 2021, the latest the city has published) | https://donnees.montreal.ca/dataset/collisions-routieres | Creative Commons Attribution 4.0 | 20 October 2026 |
| Ville de Montréal, Limites administratives de l'agglomération (the 19 boroughs) | https://donnees.montreal.ca/dataset/limites-administratives-agglomeration | Creative Commons Attribution 4.0 | 20 October 2026 |
| Statistics Canada, 2021 Census population and dwelling counts, tables 98-10-0002 (municipalities) and 98-10-0015 (census tracts), through the Web Data Service | https://www150.statcan.gc.ca/t1/wds/rest/getFullTableDownloadCSV/98100015/en | Statistics Canada Open Licence | 20 October 2026 |
| Statistics Canada, 2021 cartographic boundary files (census tracts and subdivisions), ArcGIS service | https://geo.statcan.gc.ca/geo_wa/rest/services/2021/Cartographic_boundary_files/MapServer | Statistics Canada Open Licence | 20 October 2026 |

Attribution: "Ville de Montréal (CC BY 4.0); Statistics Canada (Statistics Canada Open Licence)."

## Canada: Ottawa

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| City of Ottawa, Tabular Transportation Collision Data, 2013 to 2020 (one ArcGIS layer a year, found through open.ottawa.ca) | https://open.ottawa.ca/ | Open Government Licence – City of Ottawa | 20 October 2026 |
| Statistics Canada, 2021 Census populations and boundaries, as for Montréal | https://www150.statcan.gc.ca/ | Statistics Canada Open Licence | 20 October 2026 |

## New Zealand: Auckland and Wellington

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Waka Kotahi NZ Transport Agency, Crash Analysis System (CAS) data (injury crashes from 2010) | https://services.arcgis.com/CXBb7LAjgIIdcsPt/arcgis/rest/services/CAS_Data_Public/FeatureServer | Creative Commons Attribution 4.0 International | 20 October 2026 |
| Stats NZ, 2023 Census population change by SA2 (clipped; VAR_1_3 is the 2023 usually resident population) | https://services2.arcgis.com/vKb0s8tBIA3bdocZ/arcgis/rest/services/2023_Census_population_change_by_SA2/FeatureServer | Creative Commons Attribution 4.0 International | 20 October 2026 |
| Stats NZ, Territorial Authority 2023 boundaries (found through ArcGIS Online, owner StatsNZGeospatial) | https://www.stats.govt.nz/ | Creative Commons Attribution 4.0 International | 20 October 2026 |

## Australia: Melbourne

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Victoria Department of Transport and Planning, Victoria Road Crash Data (accident, person, vehicle and node tables, 2012 onwards) | https://discover.data.vic.gov.au/dataset/victoria-road-crash-data | Creative Commons Attribution 4.0 International | 20 October 2026 |
| City of Melbourne, small areas for the Census of Land Use and Employment (CLUE) | https://data.melbourne.vic.gov.au/explore/dataset/small-areas-for-census-of-land-use-and-employment-clue/ | Creative Commons Attribution 4.0 International | 20 October 2026 |
| City of Melbourne, population forecasts by small area, 2020 to 2040 (the year nearest 2021 that it includes: 2023) | https://data.melbourne.vic.gov.au/explore/dataset/city-of-melbourne-population-forecasts-by-small-area-2020-2040/ | Creative Commons Attribution 4.0 International | 20 October 2026 |

## Brazil: São Paulo (headline figures only)

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Detran-SP, Infosiga SP: people, crashes and vehicles, 2015 onwards (dados_infosiga.zip, 141 MB) | https://dadosabertos.sp.gov.br/dataset/sinistros-infosiga | Creative Commons Attribution 4.0 | 20 October 2026 |
| IBGE, 2022 Census population of the municipality (table 4714), aggregates API | https://servicodados.ibge.gov.br/api/v3/agregados/4714/periodos/2022/variaveis/93 | IBGE open data terms | 20 October 2026 |
