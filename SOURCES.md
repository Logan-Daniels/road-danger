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

## Added on 20 October 2026 (runs 24 to 47), from each city's `meta.json`

Sources not listed above, for the cities and measures added from run 24 onwards (Brisbane to Buenos Aires, plus workday population and traffic). All accessed on 20 October 2026. Each builder keeps its download URLs.

### Argentina: Buenos Aires

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Observatorio de Movilidad y Seguridad Vial (GCBA), Siniestros viales 2019 to 2025: victims and crashes (Buenos Aires) | https://data.buenosaires.gob.ar/dataset/victimas-siniestros-viales | Creative Commons Attribution | 20 October 2026 |
| INDEC, Censo Nacional de Población, Hogares y Viviendas 2022, by comuna (Buenos Aires) | https://censo.gob.ar/ | Open, with attribution | 20 October 2026 |
| Buenos Aires Data, Comunas (boundaries) (Buenos Aires) | https://data.buenosaires.gob.ar/dataset/comunas | Creative Commons Attribution | 20 October 2026 |

### Australia: Brisbane, Melbourne, Sydney

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Department of Transport and Main Roads, Crash data from Queensland roads (road crash locations) (Brisbane) | https://www.data.qld.gov.au/dataset/crash-data-from-queensland-roads | Creative Commons Attribution 4.0 International | 20 October 2026 |
| Australian Bureau of Statistics, ASGS Edition 3 boundaries and estimated resident population by SA2 (Brisbane) | https://www.abs.gov.au/ | Creative Commons Attribution 4.0 International | 20 October 2026 |
| Australian Bureau of Statistics, 2021 Census Working Population Profile DataPack (employed people by place of work, SA2) (Brisbane) | https://www.abs.gov.au/census/find-census-data/datapacks | Creative Commons Attribution 4.0 International | 20 October 2026 |
| Australian Bureau of Statistics, 2021 Census G46 labour force status by SA2 (employed people by place of usual residence) (Brisbane) | https://data.api.abs.gov.au/ | Creative Commons Attribution 4.0 International | 20 October 2026 |
| City of Melbourne Open Data: Census of Land Use and Employment (CLUE), jobs by block (Melbourne) | https://data.melbourne.vic.gov.au/explore/dataset/employment-by-block-by-clue-industry/ | Creative Commons Attribution 4.0 International | 20 October 2026 |
| Transport for NSW, NSW Crash Data (2018-2022 and 2020-2024 releases) (Sydney) | https://opendata.transport.nsw.gov.au/dataset/nsw-crash-data | Creative Commons Attribution | 20 October 2026 |

### Brazil: São Paulo

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| IBGE, 2022 Census population, through the IBGE aggregates API (São Paulo) | https://servicodados.ibge.gov.br/api/docs/agregados | IBGE open data terms | 20 October 2026 |

### Canada: Montréal, Ottawa, Toronto

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Statistics Canada, 2021 Census, Table 98-10-0496-01 (employed labour force by census tract of work) (Montréal) | https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=9810049601 | Statistics Canada Open Licence | 20 October 2026 |
| Statistics Canada, 2021 Census, Table 98-10-0478-01 (place of work status by census tract of residence) (Montréal) | https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=9810047801 | Statistics Canada Open Licence | 20 October 2026 |

### France: Lyon, Marseille, Paris

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| INSEE, Mobilités professionnelles en 2022 : déplacements domicile - lieu de travail (base flux de mobilité) (Lyon) | https://www.insee.fr/fr/statistiques/8582949 | Licence Ouverte / Open Licence (Etalab) | 20 October 2026 |
| Ville de Paris, Comptage routier : données trafic issues des capteurs permanents, and its référentiel géographique (Paris) | https://opendata.paris.fr/explore/dataset/comptages-routiers-permanents/ | Open Database License (ODbL) | 20 October 2026 |

### Germany: Berlin, Hamburg, Munich

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Statistische Ämter des Bundes und der Länder, Unfallatlas (accident locations) (Berlin) | https://unfallatlas.statistikportal.de/ | Datenlizenz Deutschland – Namensnennung – Version 2.0 | 20 October 2026 |
| Amt für Statistik Berlin-Brandenburg, Statistischer Bericht H I 1 - m 11/25 (people killed and injured each year) (Berlin) | https://download.statistik-berlin-brandenburg.de/88c3fec9a5a34524/b8da07cf61ba/SB_H01-01-00_2025m11_BE.pdf | Creative Commons Attribution 3.0 Germany | 20 October 2026 |
| Amt für Statistik Berlin-Brandenburg, Einwohnerbestand Berlin – LOR-Planungsräume, 31 December 2025 (Berlin) | https://download.statistik-berlin-brandenburg.de/1df9da7ea6dbfa3a/f6ac408f14cd/SB_A01-16-00_2025h02_BE.xlsx | Creative Commons Attribution 3.0 Germany | 20 October 2026 |
| Geoportal Berlin, Lebensweltlich orientierte Räume (LOR) 2021 (Berlin) | https://gdi.berlin.de/services/wfs/lor_2021 | Datenlizenz Deutschland – Zero – Version 2.0 | 20 October 2026 |
| Geoportal Berlin, Verkehrsmengen DTV 2019 (Umweltatlas): average daily traffic on main roads (Berlin) | https://gdi.berlin.de/services/wfs/ua_verkehrsmengen_2019 | Datenlizenz Deutschland – Zero – Version 2.0 | 20 October 2026 |
| Statistikamt Nord, Statistischer Bericht H I 1 - j 23 HH: Straßenverkehrsunfälle in Hamburg 2023 (Hamburg) | https://www.statistischebibliothek.de/mir/servlets/MCRFileNodeServlet/HHHeft_derivate_00007959/H_I_1_j_2023_HH.pdf | Datenlizenz Deutschland – Namensnennung – Version 2.0 | 20 October 2026 |
| Statistikamt Nord, regionalstatistische Daten der Stadtteile (residents and boundaries), via api.hamburg.de (Hamburg) | https://api.hamburg.de/datasets/v1/regionalstatistische_daten_stadtteile | Datenlizenz Deutschland – Namensnennung – Version 2.0 | 20 October 2026 |
| Statistikamt Nord, Statistischer Bericht A I 1 - j 24 HH: Bevölkerungsentwicklung in Hamburg 2024 (Hamburg) | https://www.statistischebibliothek.de/mir/servlets/MCRFileNodeServlet/HHHeft_derivate_00008400/A_I_1_j_2024_Zensus2022_HH.pdf | Datenlizenz Deutschland – Namensnennung – Version 2.0 | 20 October 2026 |
| Bayerisches Landesamt für Statistik, Straßenverkehrsunfälle in Bayern (H1100D annual reports 2018 to 2024; H1101C monthly reports 2024) (Munich) | https://www.statistik.bayern.de/statistik/wirtschaft_handel/verkehr/index.html | Creative Commons Attribution 4.0 | 20 October 2026 |
| Landeshauptstadt München, Bevölkerung in den Stadtbezirken am 31.12.2024 (Munich) | https://opendata.muenchen.de/dataset/bevoelkerung-stadtbezirken | Datenlizenz Deutschland – Namensnennung – Version 2.0 | 20 October 2026 |
| Landeshauptstadt München, GeoPortal: Stadtbezirke (WFS) (Munich) | https://geoportal.muenchen.de/ | Datenlizenz Deutschland – Namensnennung – Version 2.0 | 20 October 2026 |

### Japan: Fukuoka, Hiroshima, Kawasaki, Kobe, Kyoto, Nagoya, Osaka, Sapporo, Sendai, Tokyo, Yokohama

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| National Police Agency, 交通事故統計情報のオープンデータ (main table, honhyo), 2019 to 2025 (Fukuoka) | https://www.npa.go.jp/publications/statistics/koutsuu/opendata/index_opendata.html | Public Data License (Japan), compatible with CC BY 4.0 | 20 October 2026 |
| The City of Fukuoka, population estimate by ward (Fukuoka) | https://www.stat.go.jp/data/kokusei/2025/kekka.html | Creative Commons Attribution 4.0 | 20 October 2026 |
| MLIT, National Land Numerical Information: administrative areas (N03) (Fukuoka) | https://nlftp.mlit.go.jp/ksj/ | Creative Commons Attribution 4.0 | 20 October 2026 |
| The City of Hiroshima, population estimate by ward (Hiroshima) | https://www.stat.go.jp/data/kokusei/2025/kekka.html | Creative Commons Attribution 4.0 | 20 October 2026 |
| The City of Kawasaki, population estimate by ward (Kawasaki) | https://www.stat.go.jp/data/kokusei/2025/kekka.html | Creative Commons Attribution 4.0 | 20 October 2026 |
| The City of Kobe, population estimate by ward (Kobe) | https://www.stat.go.jp/data/kokusei/2025/kekka.html | Creative Commons Attribution 4.0 | 20 October 2026 |
| The City of Kyoto, population estimate by ward (Kyoto) | https://www.stat.go.jp/data/kokusei/2025/kekka.html | Creative Commons Attribution 4.0 | 20 October 2026 |
| The City of Nagoya, population estimate by ward (Nagoya) | https://www.city.nagoya.jp/shisei/toukei/1003703/1003706/1003707.html | Creative Commons Attribution 4.0 | 20 October 2026 |
| The City of Osaka, population estimate by ward (Osaka) | https://www.city.osaka.lg.jp/hodoshiryo/toshikeikaku/0000686882.html | Creative Commons Attribution 4.0 | 20 October 2026 |
| The City of Sapporo, population estimate by ward (Sapporo) | https://www.stat.go.jp/data/kokusei/2025/kekka.html | Creative Commons Attribution 4.0 | 20 October 2026 |
| The City of Sendai, population estimate by ward (Sendai) | https://www.stat.go.jp/data/kokusei/2025/kekka.html | Creative Commons Attribution 4.0 | 20 October 2026 |
| Tokyo Metropolitan Government, 東京都の人口（推計） and 東京都昼間人口の予測 (Tokyo) | https://www.toukei.metro.tokyo.lg.jp/ | Creative Commons Attribution 4.0 | 20 October 2026 |
| dataofjapan/land, Tokyo municipal boundaries (Tokyo) | https://github.com/dataofjapan/land | CC BY 4.0 (GSI data) | 20 October 2026 |
| The City of Yokohama, population estimate by ward (Yokohama) | https://www.city.yokohama.lg.jp/city-info/yokohamashi/tokei-chosa/portal/jinko/maitsuki/suii.html | Creative Commons Attribution 4.0 | 20 October 2026 |

### New Zealand: Auckland, Christchurch, Wellington

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Stats NZ, 2023 Census main means of travel to work by SA2 (Auckland) | https://www.arcgis.com/home/item.html?id=fedc12523d4f4da08f094cf13bb21807 | Creative Commons Attribution 4.0 International | 20 October 2026 |

### Spain: Madrid

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Ayuntamiento de Madrid, Accidentes de tráfico de la ciudad de Madrid (Madrid) | https://datos.madrid.es/dataset/300228-0-accidentes-trafico-detalle | Creative Commons Attribution 4.0 | 20 October 2026 |
| Ayuntamiento de Madrid, Población por distrito y barrio a 1 de enero (Madrid) | https://datos.madrid.es/dataset/300557-0-poblacion-distrito-barrio | Creative Commons Attribution 4.0 | 20 October 2026 |
| Ayuntamiento de Madrid, Geoportal: Barrios municipales (Madrid) | https://datos.madrid.es/dataset/300496-0-barrios-madrid | Creative Commons Attribution 4.0 | 20 October 2026 |

### United Kingdom: Birmingham, Bristol, Cardiff, Edinburgh, Glasgow, Leeds, Liverpool, London, Manchester, Newcastle upon Tyne, Sheffield

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| DfT road traffic statistics (count points) (Birmingham) | https://roadtraffic.dft.gov.uk/downloads | Open Government Licence v3.0 | 20 October 2026 |
| OS Open Roads (road geometry for the road-by-road map) (Birmingham) | https://www.ordnancesurvey.co.uk/products/os-open-roads | Open Government Licence v3.0 | 20 October 2026 |
| ONS Open Geography Portal boundaries (Birmingham) | https://geoportal.statistics.gov.uk/ | Open Government Licence v3.0 | 20 October 2026 |
| National Records of Scotland, small area population estimates (everyone, and children under 16), via statistics.gov.scot (Edinburgh) | https://statistics.gov.scot/data/population-estimates-young-and-old | Open Government Licence v3.0 | 20 October 2026 |
| National Records of Scotland, Scotland's Census 2022: workplace and daytime population tables (data zone) (Edinburgh) | https://www.scotlandscensus.gov.uk/documents/scotlands-census-2022-workplace-and-daytime-population-tables-datazone | Open Government Licence v3.0 | 20 October 2026 |
| Scottish Government, Data Zone Boundaries 2011 (Edinburgh) | https://maps.gov.scot/ATOM/shapefiles/SG_DataZoneBdry_2011.zip | Open Government Licence v3.0 | 20 October 2026 |
| DfT road traffic statistics (count points and local authority estimates) (London) | https://roadtraffic.dft.gov.uk/downloads | Open Government Licence v3.0 | 20 October 2026 |
| London Datastore statistical GIS boundary files (London) | https://data.london.gov.uk/download/statistical-gis-boundary-files-london/9ba8c833-6370-4b11-abdc-314aa020d5e0/statistical-gis-boundaries-london.zip | Open Government Licence v3.0 | 20 October 2026 |

### United States: Austin, Chicago, New York City, San Francisco, Washington, DC

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| U.S. Census Bureau: 2020 Census, ACS 2019 to 2023 American Community Survey 5-year estimates (B01003, B08301) and 2023 cartographic boundary files (Austin) | https://www.census.gov/data/developers.html | Public domain (U.S. government work) | 20 October 2026 |
| U.S. Census Bureau, LEHD Origin-Destination Employment Statistics (LODES 8), primary jobs by workplace and residence (Austin) | https://lehd.ces.census.gov/data/ | Public domain (U.S. government work) | 20 October 2026 |
| Federal Highway Administration, Highway Performance Monitoring System (HPMS) road sections with AADT, via geo.dot.gov (Austin) | https://geo.dot.gov/server/rest/services/Hosted | Public domain (U.S. government work) | 20 October 2026 |
| U.S. Census Bureau: 2020 Census, ACS 2019 to 2023 5-year estimates (B01003, B08301) and cartographic boundary files (Chicago) | https://www.census.gov/data/developers.html | Public domain (U.S. government work) | 20 October 2026 |
| District of Columbia, Crashes in DC (DDOT and MPD, Open Data DC) (Washington, DC) | https://opendata.dc.gov/datasets/crashes-in-dc | Creative Commons Attribution 4.0 (Open Data DC) | 20 October 2026 |

### Colombia: Bogotá

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Secretaría Distrital de Movilidad, Siniestralidad_BD (SIGAT): people killed, people injured and vehicles, via ArcGIS Hub's download API | https://www.arcgis.com/home/item.html?id=ea243e7de8e846c8bd27e47c08771d66 | Creative Commons Attribution (the SDM's open data licence) | 20 October 2026 |
| DANE and SDP, Proyecciones de población desagregadas por localidades 2018-2035 y UPZ 2018-2024 | https://www.dane.gov.co/index.php/estadisticas-por-tema/demografia-y-poblacion/proyecciones-de-poblacion/proyecciones-de-poblacion-bogota | Open, with attribution | 20 October 2026 |
| IDECA, UPZ and localidad boundaries (Secretaría de Cultura, Recreación y Deporte's ArcGIS layers) | https://www.arcgis.com/home/item.html?id=0578d646f3fa4b01ba184caab47a3c06 | Open, with attribution | 20 October 2026 |

### Germany: Cologne

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Statistische Ämter des Bundes und der Länder, Unfallatlas (accident locations, 2019 to 2025) | https://unfallatlas.statistikportal.de/ | Datenlizenz Deutschland – Namensnennung – Version 2.0 | 20 October 2026 |
| IT.NRW, Landesdatenbank NRW: tables 46241-05i (accidents and casualties by Kreis and month) and 12411-01i (population) | https://www.landesdatenbank.nrw.de/ldbnrw/online | Datenlizenz Deutschland – Namensnennung – Version 2.0 | 20 October 2026 |
| Stadt Köln, geoportal: Bevölkerungszahl Stadtteil and Stadtbezirk | https://geoportal.stadt-koeln.de/arcgis/rest/services/statistische_daten/bevoelkerungszahl_stt_stb/MapServer | Datenlizenz Deutschland – Zero – Version 2.0 (Offene Daten Köln) | 20 October 2026 |

### Germany: Leipzig

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Statistische Ämter des Bundes und der Länder, Unfallatlas (accident locations, 2016 to 2025) | https://unfallatlas.statistikportal.de/ | Datenlizenz Deutschland – Namensnennung – Version 2.0 | 20 October 2026 |
| Stadt Leipzig, Amt für Statistik und Wahlen: Verkehrsunfälle (yearly) | https://statistik.leipzig.de/opendata/api/values?kategorie_nr=10&rubrik_nr=3&periode=y&format=csv | Datenlizenz Deutschland – Namensnennung – Version 2.0 | 20 October 2026 |
| Stadt Leipzig, Amt für Statistik und Wahlen: Einwohner by Ortsteil (yearly) | https://statistik.leipzig.de/opendata/api/kdvalues?kategorie_nr=2&rubrik_nr=1&periode=y&format=csv | Datenlizenz Deutschland – Namensnennung – Version 2.0 | 20 October 2026 |
| Stadt Leipzig, Geodaten der Ortsteile and der Stadtbezirke (GeoJSON) | https://opendata.leipzig.de/ | Datenlizenz Deutschland – Namensnennung – Version 2.0 | 20 October 2026 |
| Statistisches Landesamt des Freistaates Sachsen, table 46241-003Z (latest year, cross-check) | https://www.statistik.sachsen.de/genonline/online | Datenlizenz Deutschland – Namensnennung – Version 2.0 | 20 October 2026 |

### Germany: Dresden

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Statistische Ämter des Bundes und der Länder, Unfallatlas (accident locations, 2016 to 2025) | https://unfallatlas.statistikportal.de/ | Datenlizenz Deutschland – Namensnennung – Version 2.0 | 20 October 2026 |
| Polizeidirektion Dresden, Polizeiliche Verkehrsunfallstatistik Landeshauptstadt Dresden (press releases 270/21, 244/22, 243/25, 247/26) | https://www.polizei.sachsen.de/de/dokumente/PDD/20220503X244XAnlageXDD.pdf | Published statistics (press releases) | 20 October 2026 |
| Landeshauptstadt Dresden, Kommunale Statistikstelle: residents by Stadtteil, 31 December 2025, and the official population | https://opendata.dresden.de/dcat-ap/ | Datenlizenz Deutschland – Namensnennung – Version 2.0 | 20 October 2026 |
| OpenStreetMap contributors, administrative boundaries (admin_level 9), via the Overpass API | https://www.openstreetmap.org/copyright | Open Database Licence (ODbL) | 20 October 2026 |
| Statistisches Landesamt des Freistaates Sachsen, table 46241-003Z (latest year, cross-check) | https://www.statistik.sachsen.de/genonline/online | Datenlizenz Deutschland – Namensnennung – Version 2.0 | 20 October 2026 |

### Germany: 2025 updates for Berlin, Hamburg and Munich

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Amt für Statistik Berlin-Brandenburg, Statistischer Bericht SB H I 2 - j/25: Straßenverkehrsunfälle in Berlin 2025 | https://download.statistik-berlin-brandenburg.de/eaa91d722426712b/529975472ed3/SB_H01-02-00_2025j01_BE.pdf | Creative Commons Attribution 3.0 Germany (Amt für Statistik Berlin-Brandenburg) | 20 October 2026 |
| Statistikamt Nord, Statistischer Bericht H I 1 - m 12/25 HH: Straßenverkehrsunfälle in Hamburg, Dezember 2025 | https://www.statistik-nord.de/fileadmin/Dokumente/H_I_1-m2512_HH.pdf | Datenlizenz Deutschland – Namensnennung – Version 2.0 | 20 October 2026 |
| Bayerisches Landesamt für Statistik, Straßenverkehrsunfälle in Bayern 2025 (H1100D) | https://www.statistik.bayern.de/mam/produkte/veroffentlichungen/statistische_berichte/h1100d_202500.xlsx | Creative Commons Attribution 4.0 | 20 October 2026 |

### Germany: Düsseldorf, Dortmund, Essen, Duisburg, Bochum, Wuppertal, Bielefeld, Bonn and Münster

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Statistische Ämter des Bundes und der Länder, Unfallatlas (accident locations, 2019 to 2025) | https://unfallatlas.statistikportal.de/ | Datenlizenz Deutschland – Namensnennung – Version 2.0 | 20 October 2026 |
| IT.NRW, Landesdatenbank NRW: tables 46241-05i (accidents and casualties by Kreis and month) and 12411-01i (population) | https://www.landesdatenbank.nrw.de/ldbnrw/online | Datenlizenz Deutschland – Namensnennung – Version 2.0 | 20 October 2026 |
| OpenStreetMap contributors, administrative boundaries (admin levels 9 and 10), via the Overpass API | https://www.openstreetmap.org/copyright | Open Database Licence (ODbL) 1.0 | 20 October 2026 |
| Statistische Ämter des Bundes und der Länder, Zensus 2022: population in 100 m grid cells | https://www.zensus2022.de/DE/Ergebnisse-des-Zensus/_inhalt.html | Datenlizenz Deutschland – Namensnennung – Version 2.0 | 20 October 2026 |

### Germany: Mönchengladbach, Gelsenkirchen, Oberhausen, Hamm, Mülheim an der Ruhr, Leverkusen and Herne

The same four sources as the nine NRW cities above (Unfallatlas; IT.NRW tables 46241-05i and 12411-01i; OpenStreetMap administrative boundaries; Zensus 2022 100 m grid), accessed 20 October 2026.

### Germany: Frankfurt

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Statistische Ämter des Bundes und der Länder, Unfallatlas (accident locations, 2021 to 2025) | https://unfallatlas.statistikportal.de/ | Datenlizenz Deutschland – Namensnennung – Version 2.0 | 20 October 2026 |
| Polizeipräsidium Frankfurt am Main, Verkehrsunfallstatistik 2025 (Stadtgebiet, table 2.1) | https://formulare.polizei.hessen.de/sites/polizei.hessen.de/files/2026-06/verkehrsunfallstaatistik_2025_pp_frankfurt_am_main.pdf | Published statistics (police annual report) | 20 October 2026 |
| Destatis, Gemeindeverzeichnis (GV-ISys), municipalities by area and population, 31 December 2025 | https://www.destatis.de/DE/Themen/Laender-Regionen/Regionales/Gemeindeverzeichnis/_inhalt.html | Datenlizenz Deutschland – Namensnennung – Version 2.0 | 20 October 2026 |
| OpenStreetMap contributors, administrative boundaries, via the Overpass API | https://www.openstreetmap.org/copyright | Open Database Licence (ODbL) 1.0 | 20 October 2026 |
| Statistische Ämter des Bundes und der Länder, Zensus 2022: population in 100 m grid cells | https://www.zensus2022.de/DE/Ergebnisse-des-Zensus/_inhalt.html | Datenlizenz Deutschland – Namensnennung – Version 2.0 | 20 October 2026 |

### Germany: Nuremberg

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Statistische Ämter des Bundes und der Länder, Unfallatlas (accident locations, 2018 to 2025) | https://unfallatlas.statistikportal.de/ | Datenlizenz Deutschland – Namensnennung – Version 2.0 | 20 October 2026 |
| Bayerisches Landesamt für Statistik, Straßenverkehrsunfälle in Bayern (H1100D annual reports 2018 to 2025; H1101C monthly reports 2024) | https://www.statistik.bayern.de/statistik/wirtschaft_handel/verkehr/index.html | Creative Commons Attribution 4.0 | 20 October 2026 |
| Destatis, Gemeindeverzeichnis (GV-ISys), 31 December 2025 | https://www.destatis.de/DE/Themen/Laender-Regionen/Regionales/Gemeindeverzeichnis/_inhalt.html | Datenlizenz Deutschland – Namensnennung – Version 2.0 | 20 October 2026 |
| OpenStreetMap contributors, administrative boundaries, via the Overpass API | https://www.openstreetmap.org/copyright | Open Database Licence (ODbL) 1.0 | 20 October 2026 |
| Statistische Ämter des Bundes und der Länder, Zensus 2022: population in 100 m grid cells | https://www.zensus2022.de/DE/Ergebnisse-des-Zensus/_inhalt.html | Datenlizenz Deutschland – Namensnennung – Version 2.0 | 20 October 2026 |

### Germany: Augsburg, Würzburg and Ingolstadt

The same sources as Nuremberg (Unfallatlas; LfStat's H1100D and H1101C reports; Destatis's Gemeindeverzeichnis; Zensus 2022 100 m grid), with districts from OpenStreetMap through Geofabrik's regional extracts (https://download.geofabrik.de/europe/germany/bayern.html, Open Database Licence 1.0), accessed 20 October 2026.

### Germany: Krefeld and Solingen

The same sources as the other NRW cities (Unfallatlas; IT.NRW tables 46241-05i and 12411-01i; Zensus 2022 100 m grid), with districts from OpenStreetMap through Geofabrik's extract for the Regierungsbezirk Düsseldorf (https://download.geofabrik.de/europe/germany/nordrhein-westfalen.html, Open Database Licence 1.0), accessed 20 October 2026.

### Japan: Saitama, Chiba, Sagamihara, Niigata, Shizuoka, Okayama, Kitakyushu, Kumamoto and Sakai

The same sources as the other Japanese designated cities (National Police Agency open accident data, honhyo, 2019 to 2025; the 2025 Census basic tabulation, table 1-1, on e-Stat; MLIT's National Land Numerical Information N03 administrative areas, 2024), accessed 20 October 2026.

### Hong Kong

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Transport Department, Road Traffic Accident Statistics 2018 to 2025 (Figures 1.6 and 2.6, Excel; `https://www.td.gov.hk/filemanager/en/content_<id>/f2_6.xls`, ids in `CONTENT`) | https://www.td.gov.hk/en/road_safety/road_traffic_accident_statistics/2025/index.html | DATA.GOV.HK terms of use | 20 October 2026 |
| Census and Statistics Department, table 110-02001: land area, mid-year population and population density by District Council district (API: `https://www.censtatd.gov.hk/api/get.php?id=110-02001&lang=en&full_series=1`) | https://www.censtatd.gov.hk/en/web_table.html?id=110-02001 | DATA.GOV.HK terms of use | 20 October 2026 |
| Home Affairs Department, District boundary (JSON) | https://data.gov.hk/en-data/dataset/hk-had-json1-hong-kong-administrative-boundaries | DATA.GOV.HK terms of use | 20 October 2026 |

### United States: Seattle

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Seattle Department of Transportation, SDOT Collisions All Years (`https://services.arcgis.com/ZOyb2t4B0UYuYNYH/arcgis/rest/services/SDOT_Collisions_All_Years_1/FeatureServer/0`) | https://data-seattlecitygis.opendata.arcgis.com/datasets/SeattleCityGIS::sdot-collisions-all-years | City of Seattle open data terms of use | 20 October 2026 |
| Seattle Department of Transportation, SDOT Collisions Vehicles (`SDOT_Collisions_Vehicles/FeatureServer/0`) | https://data-seattlecitygis.opendata.arcgis.com/ | City of Seattle open data terms of use | 20 October 2026 |
| U.S. Census Bureau (2020 Census, ACS 5-year, cartographic boundaries), LEHD LODES 8 and FHWA HPMS, as for the other US cities | https://www.census.gov/data/developers.html | Public domain | 20 October 2026 |

### United States: Philadelphia

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| City of Philadelphia (OTIS), Crashes: crash data 2018 to 2022 and 2020 to 2024, from PennDOT (`https://services.arcgis.com/fLeGjb7u4uXqeF9q/arcgis/rest/services/collision_crash_2020_2024/FeatureServer/0`) | https://opendataphilly.org/datasets/crashes/ | City of Philadelphia open data license | 20 October 2026 |
| U.S. Census Bureau (2020 Census, ACS 5-year, cartographic boundaries), LEHD LODES 8 and FHWA HPMS, as for the other US cities | https://www.census.gov/data/developers.html | Public domain | 20 October 2026 |

### United States: Pittsburgh

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Western Pennsylvania Regional Data Center, Allegheny County Crash Data (from PennDOT), 2016 to 2025 | https://data.wprdc.org/dataset/allegheny-county-crash-data | Open Data Commons Public Domain Dedication and License | 20 October 2026 |
| U.S. Census Bureau (2020 Census, ACS 5-year, cartographic boundaries), LEHD LODES 8 and FHWA HPMS, as for the other US cities | https://www.census.gov/data/developers.html | Public domain | 20 October 2026 |

### United States: Virginia Beach, Richmond and Norfolk

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Virginia Department of Transportation, Virginia Roads crash data (`https://services.arcgis.com/p5v98VHDX9Atv3l7/ArcGIS/rest/services/Full_Crash/FeatureServer/0`), from the DMV's Traffic Records Electronic Data System | https://www.virginiaroads.org/ | VDOT open data terms of use | 20 October 2026 |
| U.S. Census Bureau (2020 Census, ACS 5-year, cartographic boundaries), LEHD LODES 8 and FHWA HPMS, as for the other US cities | https://www.census.gov/data/developers.html | Public domain | 20 October 2026 |

### Switzerland: Zurich

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Federal Roads Office (ASTRA), road traffic accident locations with personal injury since 2011 (`unfaelle-personenschaeden_alle_2056.csv.zip` on data.geo.admin.ch) | https://opendata.swiss/de/dataset/strassenverkehrsunfallorte | Open use with attribution (opendata.swiss) | 20 October 2026 |
| Kantonspolizei Zürich, Verkehrsunfallstatistik (VUSTA) 2021 to 2025 (`vusta<year>.pdf`) | https://www.zh.ch/de/sicherheit-justiz/sicher-unterwegs/verkehrsunfallstatistiken.html | Free use with attribution | 20 October 2026 |
| Statistik Stadt Zürich, population by Stadtquartier (BEV324OD3240) | https://data.stadt-zuerich.ch/dataset/bev_bestand_jahr_quartier_od3240 | CC0 | 20 October 2026 |
| City of Zurich, statistical Quartiere (WFS `adm_statistische_quartiere_map`) | https://data.stadt-zuerich.ch/dataset/geo_statistische_quartiere | CC0 | 20 October 2026 |

### Switzerland: Winterthur

The same accident and casualty sources as Zurich (ASTRA's accident locations; the Kantonspolizei Zürich's VUSTA tables by Gemeinde), plus:

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Federal Statistical Office (BFS), STATPOP 2022 geodata: residents by hectare and by municipality (`https://dam-api.bfs.admin.ch/hub/api/dam/assets/27965868/master`) | https://www.bfs.admin.ch/bfs/de/home/dienstleistungen/geostat/geodaten-bundesstatistik/gebaeude-wohnungen-haushalte-personen/bevoelkerung-haushalte-ab-2010.html | Open use with attribution | 20 October 2026 |
| OpenStreetMap contributors, administrative boundaries, via the Overpass API | https://www.openstreetmap.org/copyright | Open Database Licence (ODbL) 1.0 | 20 October 2026 |

### Switzerland: Basel

ASTRA's accident locations, STATPOP 2022 and OpenStreetMap as for Winterthur, plus:

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Kantonspolizei Basel-Stadt, Jahresstatistik Strassenverkehrsunfälle 2021 to 2025 (report 110, accidents and casualties by Gemeinde) | 2021: https://media.bs.ch/dynamic/noop/53e4ecc7500e66f5879f1cc2c744785dcb3c447a/jahresunfallstatistik-2021-28-03-2022.pdf; 2022: https://media.bs.ch/dynamic/noop/94ba91802838c15a719c4ea7aff58e2838f6ebc5/230316-mm-jahresunfallstatistik-2022.pdf; 2023: https://media.bs.ch/original_file/26ce537f931c192bc0e45a319650a537b418d283/76836029-3317-416e-87d5-81002bbbca04.pdf; 2024: https://media.bs.ch/original_file/1263035b6ea3feaf2de43f98e2a99dbe71aeb680/jahresunfallstatistik-2024-kanton-basel-stadt.pdf; 2025: https://media.bs.ch/original_file/0a2f9968f7253cd8c47b07967f16572660edc2b5/jahresunfallstatistik-2025-kanton-basel-stadt.pdf | Free use with attribution | 20 October 2026 |

### Switzerland: Bern

ASTRA's accident locations, STATPOP 2022 and OpenStreetMap as for Winterthur, plus:

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| City of Bern, Direktion für Tiefbau, Verkehr und Stadtgrün: casualties in the city from ASTRA's register, 2019 to 2024 and 2025 (media-release tables) | https://bern.ch/mediencenter/medienmitteilungen/aktuell_ptk/weniger-verletzte-bei-verkehrsunfaellen/dokumente/verkehrsunfallstatistik-stadt-bern-zahlen-2019.pdf/download; https://www.bern.ch/mediencenter/medienmitteilungen/aktuell_ptk/veloverkehr-in-der-stadt-bern-nimmt-weiter-zu/dokumente/grafiken-verkehrszahlen-2025.pdf | Free use with attribution | 20 October 2026 |

### Switzerland: Geneva

ASTRA's accident locations, STATPOP 2022 and OpenStreetMap as for Winterthur, plus:

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Canton of Geneva (Office cantonal du génie civil), Accidents de la circulation depuis 2010 (SITG `OTC_ACCIDENTS`, from ASTRA's register; FeatureServer `https://vector.sitg.ge.ch/arcgis/rest/services/OTC_ACCIDENTS/FeatureServer/0`) | https://ckan.opendata.swiss/perma/OTC_ACCIDENTS@canton-geneve | Open use with attribution (SITG) | 20 October 2026 |

### Belgium: Brussels

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Statbel, geolocation of road traffic accidents 2017 to 2024 (`OPENDATA_MAP_2017-2024.zip`) | https://statbel.fgov.be/en/open-data/geolocation-road-traffic-accidents-2017-2024 | Statbel open data (Licence Ouverte) | 20 October 2026 |
| Statbel (BeStat), people killed within 30 days, seriously and slightly injured, by region, 2017 to 2024 | https://bestat.statbel.fgov.be/bestat/crosstable.xhtml?view=5f1235c3-fa23-4878-a26c-c1a753bdd2cd | Statbel open data | 20 October 2026 |
| Statbel, population by place of residence, 1 January 2025 (`TF_SOC_POP_STRUCT_2025.zip`) | https://statbel.fgov.be/en/open-data | Statbel open data | 20 October 2026 |
| OpenStreetMap contributors, the region's communes (`ref:INS`), via the Overpass API | https://www.openstreetmap.org/copyright | ODbL 1.0 | 20 October 2026 |

### Austria: Vienna

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Stadt Wien (MA 23), Straßenverkehrsunfälle: Verunglückte Personen nach Geschlecht und Gemeindebezirken, 2011 to 2024 (`https://www.wien.gv.at/downloads/ma23/ogd/tab-3-3-2-verke.xlsx`), from Statistik Austria | https://www.wien.gv.at/statistik/verkehr-wohnen/strassen/ | CC BY 4.0 | 20 October 2026 |
| Stadt Wien (MA 23), Bevölkerung nach Bezirken, 2002 to 2025 (`tab-5-1-2-bevoe.xlsx`) | https://www.wien.gv.at/statistik/bevoelkerung/bevoelkerungsstand/ | CC BY 4.0 | 20 October 2026 |
| Stadt Wien, Bezirksgrenzen (WFS `ogdwien:BEZIRKSGRENZEOGD`) | https://www.data.gv.at/katalog/dataset/stadt-wien_bezirksgrenzenwien | CC BY 4.0 | 20 October 2026 |

### Canada: Ottawa, 2021 and 2022 (added in run 80)

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| City of Ottawa, Traffic Collisions by Location 2017-2024 (excluding 2023) (`https://services.arcgis.com/G6F8XLCl5KtAlZ2G/arcgis/rest/services/Traffic_Collisions_by_Location_2017-2024_(excluding_2023)/FeatureServer/0`) | https://open.ottawa.ca/ | Open Government Licence – City of Ottawa | 20 October 2026 |

### Mexico: Mexico City

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| INEGI, Accidentes de tránsito terrestre en zonas urbanas y suburbanas (ATUS), open data (`atus_anual_csv.zip`) | https://www.inegi.org.mx/programas/accidentes/ | INEGI terms of free use | 20 October 2026 |
| INEGI, Censo de Población y Vivienda 2020, ITER for Ciudad de México (`iter_09_cpv2020_csv.zip`) | https://www.inegi.org.mx/programas/ccpv/2020/ | INEGI terms of free use | 20 October 2026 |
| OpenStreetMap contributors, the 16 alcaldías (admin level 6, `INEGI:MUNID`), via the Overpass API | https://www.openstreetmap.org/copyright | ODbL 1.0 | 20 October 2026 |

### Mexico: Guadalajara

INEGI's ATUS and OpenStreetMap as for Mexico City, plus:

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| INEGI, Censo de Población y Vivienda 2020, ITER for Jalisco (`iter_14_cpv2020_csv.zip`) | https://www.inegi.org.mx/programas/ccpv/2020/ | INEGI terms of free use | 20 October 2026 |

### Mexico: Monterrey

INEGI's ATUS and OpenStreetMap as for Mexico City, plus:

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| SEDATU, CONAPO and INEGI, Metrópolis de México 2020, part 17 (the Zona Metropolitana de Monterrey's 16 municipalities) | https://www.gob.mx/cms/uploads/attachment/file/864734/METRO_POLIS_DE_ME_XICO_2020_18102023_Parte17.pdf | Free use citing the source | 20 October 2026 |
| INEGI, Censo de Población y Vivienda 2020, ITER for Nuevo León (`iter_19_cpv2020_csv.zip`) | https://www.inegi.org.mx/programas/ccpv/2020/ | INEGI terms of free use | 20 October 2026 |

### Netherlands: Amsterdam, Rotterdam, The Hague, Utrecht, Eindhoven, Groningen, Tilburg, Almere, Breda, Nijmegen, Apeldoorn, Haarlem, Arnhem, Enschede, Amersfoort

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Rijkswaterstaat, Verkeersongevallen: Bestand geRegistreerde Ongevallen in Nederland (BRON), 2016 to 2025 (`https://downloads.rijkswaterstaatdata.nl/bron/01-01-2016_31-12-2025.zip`) | https://data.overheid.nl/dataset/9841-verkeersongevallen---bestand-geregistreerde-ongevallen-nederland | CC0 1.0 | 20 October 2026 |
| CBS, Wijk- en buurtkaart 2024 with Kerncijfers wijken en buurten, via PDOK's WFS (`https://service.pdok.nl/cbs/wijkenbuurten/2024/wfs/v1_0`, layer `wijkenbuurten:wijken`) | https://www.cbs.nl/nl-nl/dossier/nederland-regionaal/geografische-data/wijk-en-buurtkaart-2024 | CC BY 4.0 | 20 October 2026 |

### Brazil: São Paulo's districts (added in run 87)

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| IBGE, 2022 Census, table 9923 (residents by district, level N10), through the aggregates API | https://sidra.ibge.gov.br/tabela/9923 | IBGE open data terms | 20 October 2026 |
| OpenStreetMap contributors, São Paulo's 96 districts (admin level 9, `IBGE:GEOCODIGO`), via the Overpass API | https://www.openstreetmap.org/copyright | ODbL 1.0 | 20 October 2026 |

### Finland: Helsinki, Espoo, Vantaa, Tampere, Turku, Oulu

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Statistics Finland, road traffic accidents with personal injuries, located (WFS `https://geo.stat.fi/geoserver/tieliikenne/wfs`, layers `tieliikenne_2015` to `tieliikenne_2024`) | https://www.stat.fi/en/statistics/ton | CC BY 4.0 | 20 October 2026 |
| Statistics Finland, StatFin table 12z7: personal injuries in road traffic accidents by area, road class, place of accident and road user (PxWeb API) | https://pxdata.stat.fi/PxWeb/pxweb/en/StatFin/StatFin__ton/statfin_ton_pxt_12z7.px/ | CC BY 4.0 | 20 October 2026 |
| Statistics Finland, Paavo: open data by postal code area, 2024 (WFS `postialue:pno_tilasto_2024`) | https://www.stat.fi/en/services/statistical-data-services/paavo | CC BY 4.0 | 20 October 2026 |

### Estonia: Tallinn

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Transpordiamet, Inimkannatanutega liiklusõnnetuste andmed, 2011 to 2026 (`https://pilv.transpordiamet.ee/s/Iiee4OAYFq4lT1v/download?path=%2F&files=lo_2011_2026.csv`) | https://andmed.eesti.ee/datasets/inimkannatanutega-liiklusonnetuste-andmed | CC BY 3.0 | 20 October 2026 |
| Statistics Estonia, RV0240: population by sex, age and place of residence, 1 January 2025 (PxWeb API) | https://andmed.stat.ee/en/stat/rahvastik__rahvastikunaitajad-ja-koosseis__rahvaarv-ja-rahvastiku-koosseis/RV0240 | CC BY 4.0 | 20 October 2026 |
| OpenStreetMap contributors, Tallinn's linnaosad (admin level 9), via the Overpass API | https://www.openstreetmap.org/copyright | ODbL 1.0 | 20 October 2026 |

### Australia: Adelaide

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Department for Infrastructure and Transport (South Australia), Road Crash Data, 2016 to 2025 (crash, units and casualty tables) | https://data.sa.gov.au/data/dataset/road-crash-data | CC BY 4.0 | 20 October 2026 |
| Australian Bureau of Statistics, ASGS 2021 SA2 boundaries (Greater Adelaide) and estimated resident population by SA2 | https://www.abs.gov.au/ | CC BY 4.0 | 20 October 2026 |

### Australia: Gold Coast and Perth

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Department of Transport and Main Roads (Queensland), Crash data from Queensland roads (as for Brisbane), City of Gold Coast | https://www.data.qld.gov.au/dataset/crash-data-from-queensland-roads | CC BY 4.0 | 20 October 2026 |
| Main Roads Western Australia, Crash Information (last 5 years) (`https://gisservices.mainroads.wa.gov.au/arcgis/rest/services/OpenData/RoadSafety_DataPortal/MapServer/2`) | https://portal-mainroads.opendata.arcgis.com/ | CC BY 4.0 | 20 October 2026 |

### Belgium: Antwerp, Ghent, Charleroi, Liège

Statbel's geolocated accidents as for Brussels, plus:

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Statbel, statistical sectors on 1 January 2024 (`sh_statbel_statistical_sectors_31370_20240101.geojson.zip`) | https://statbel.fgov.be/en/open-data/statistical-sectors-2024 | Statbel open data | 20 October 2026 |
| Statbel, population by statistical sector, 1 January 2024 (`OPENDATA_SECTOREN_2024.zip`) | https://statbel.fgov.be/en/open-data/population-statistical-sector-10 | Statbel open data | 20 October 2026 |

### United States: Nashville

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Metro Nashville Police Department, Traffic Accidents (`https://services2.arcgis.com/HdTo6HJqh92wn4D8/arcgis/rest/services/Traffic_Accidents_2/FeatureServer/0`) | https://datanashvillegov-nashville.hub.arcgis.com/ | Metro Nashville open data terms | 20 October 2026 |

### Slovenia: Ljubljana

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Policija (Slovenian police), road accident data, one file a year, 2015 to 2025 (`https://www.policija.si/baza/pn<year>.zip`) | https://www.policija.si/o-slovenski-policiji/statistika/prometna-varnost | Public information, free reuse with attribution | 20 October 2026 |
| Eurostat, Census 2021 population grid (1 km), version 3 | https://ec.europa.eu/eurostat/web/gisco/geodata/population-distribution/population-grids | Free reuse with attribution | 20 October 2026 |
| OpenStreetMap contributors, the City Municipality of Ljubljana and 14 četrtne skupnosti, via the Overpass API | https://www.openstreetmap.org/copyright | ODbL 1.0 | 20 October 2026 |

### Italy: Milan

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Comune di Milano, incidenti stradali e persone infortunate per mese e zona di decentramento (ds177), 2020 to 2025 | https://dati.comune.milano.it/dataset/ds177-trafficotrasporti-incidenti-stradali-persone-infortunate-mese-zo | CC BY 4.0 | 20 October 2026 |
| Comune di Milano, incidenti stradali e persone infortunate per mese (ds175), 2001 to 2025 | https://dati.comune.milano.it/dataset/ds175-trafficotrasporti-incidenti-stradali-persone-infortunate-mese | CC BY 4.0 | 20 October 2026 |
| Comune di Milano, popolazione residente per cittadinanza e municipio (ds29) | https://dati.comune.milano.it/dataset/ds29-popolazione-residenti-cittadinanza-municipio | CC BY 4.0 | 20 October 2026 |
| OpenStreetMap contributors, Milan's nine Municipi (admin level 10), via the Overpass API | https://www.openstreetmap.org/copyright | ODbL 1.0 | 20 October 2026 |

### Italy: Bologna

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Comune di Bologna, Incidenti stradali (`incidenti_new`), 2018 to 2024, by zone with boundaries | https://opendata.comune.bologna.it/explore/dataset/incidenti_new/ | CC BY 4.0 | 20 October 2026 |
| Comune di Bologna, popolazione per quartiere zona sesso età cittadinanza luogo di nascita, serie storica | https://opendata.comune.bologna.it/explore/dataset/popolazione-per-quartiere-zona-sesso-eta-cittadinanza-provincia-di-nascita-serie/ | CC BY 4.0 | 20 October 2026 |
| Eurostat, Census 2021 population grid (1 km), version 3 | https://ec.europa.eu/eurostat/web/gisco/geodata/population-distribution/population-grids | Free reuse with attribution | 20 October 2026 |

### Germany: the atlas-only cities (Stuttgart, Hanover, Bremen, Mannheim, Karlsruhe, Wiesbaden, Kassel, Mainz, Kiel, Chemnitz, Magdeburg, Halle, Erfurt, Rostock, Braunschweig, Freiburg, Lübeck)

The accident atlas (`https://www.opengeodata.nrw.de/produkte/transport_verkehr/unfallatlas/Unfallorte<year>_EPSG25832_CSV.zip`), the 2022 Census 100 m grid, Destatis's Gemeindeverzeichnis and OpenStreetMap, as for the other German cities (accessed 21 October 2026).

### Canada: Edmonton

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| City of Edmonton, Annual Collision Report: Collision Severity (`77sf-j5rj`), 2010 to 2023 | https://data.edmonton.ca/Transportation/Annual-Collision-Report-Collision-Severity/77sf-j5rj | Open Government Licence – City of Edmonton | 21 October 2026 |

### Australia: Sydney, 2021 to 2025 (updated in run 104)

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| Transport for NSW, NSW Road Crash Data 2021-2025 (crash file) | https://opendata.transport.nsw.gov.au/dataset/nsw-crash-data | CC BY 4.0 | 21 October 2026 |

### United States: Boston

| Dataset | URL | Licence | Accessed |
|---|---|---|---|
| City of Boston, Vision Zero Crash Records (CKAN resource `e4bfe397-6bfc-49c5-9367-c879fac7401d`) and Vision Zero Fatality Records (`92f18923-d4ec-4c17-9405-4e0da63e1d6c`) | https://data.boston.gov/dataset/vision-zero-crash-records | ODC Public Domain Dedication and License | 21 October 2026 |
