# Data source test

Run on GitHub Actions: 2026-12-31 21:42 UTC

**22 of 25 tests returned real rows.** Each test downloads a real file or runs a real query, not a home page.

| Source | Tested | Worked | Rows | Sacramento | Data date | Errors and notes |
| --- | --- | --- | ---: | --- | --- | --- |
| Census ACS | 5-year population table B01003, block groups | Yes | 616,690 | 1024 Sacramento County block groups | 5 years ending 2024; file modified 29 Jan 2026 | Newer years tried: acsdt5y2025-b01003.dat: HTTP 401 |
| Census ACS | 5-year departure time to work, table B08302 | Yes | 616,690 | 1024 Sacramento County block groups | file modified 29 Jan 2026 | - |
| Census TIGER | California block group shapes | Yes | 25,607 | 1024 in Sacramento County | file modified 06 Oct 2026 | - |
| Census LODES | Jobs by workplace block | Yes | 264,817 | 11596 rows, 735,652 jobs in Sacramento County | 2024 data; file modified 14 Oct 2026 | - |
| Census LODES | Home-to-work block pairs | Yes | 16,385,254 | 689665 rows, 730,013 jobs in Sacramento County | 2024 data; file modified 14 Oct 2026 | - |
| City of Sacramento open data | Catalogue of published datasets | Yes | 144 | all City | newest entry 2026-12-31 | - |
| City ArcGIS server | Service list, then rows in every relevant layer | Yes | 1,130,365 | 45 relevant layers with rows, of 361 services | newest edit 2026-12-31 | 0 layers failed |
| OpenStreetMap: Overpass, main server | Shops, food and services in the city's area | Yes | 3,325 | 328 marked vacant or disused | map as of 2026-12-31 | - |
| OpenStreetMap: Overpass, Kumi copy | Shops, food and services in the city's area | **No** | 0 | - | - | HTTP 504 |
| OpenStreetMap: Overpass, Private.coffee copy | Shops, food and services in the city's area | Yes | 3,325 | 328 marked vacant or disused | map as of 2026-12-31 | - |
| OpenStreetMap: Geofabrik | Map extract download | Yes | 138,397 | 6296 shop/amenity points in the city's area | file modified 31 Dec 2026 | 660 MB; row count is shop and amenity points only. Covers the whole city: yes (file covers [35.785, -126.434, 42.434, -115.604], city needs [38.437, -121.561, 38.686, -121.362]) |
| OpenStreetMap: BBBike | Map extract download | Yes | 9,475 | 6288 shop/amenity points in the city's area | file modified 26 Dec 2026 | 30 MB; row count is shop and amenity points only. Covers the whole city: yes (file covers [38.374, -121.625, 38.738, -121.154], city needs [38.437, -121.561, 38.686, -121.362]) |
| City business register | Business Operation Tax Information | Yes | 64,958 | all City | last edit 2026-12-31 | 28 fields; only field names are kept here because the register names people |
| SacRT | Bus and light rail schedule (GTFS) | Yes | 193,852 | 2819 stops, 64 routes | service 20270103 to 20270403 | Timetable is current.  |
| BLS API: Consumer Expenditure Survey | Household spending, by income fifth and for everyone | Yes | 222 | 60 of 60 series have data (US figures) | latest 2025 | - |
| BLS API: wages | Hourly pay, Sacramento metro area | Yes | 30 | 30 of 32 series have data (Sacramento-Roseville-Folsom) | latest 2025 | No data for: OEUM004090000000039501103, OEUM004090000000039501108 |
| BLS: American Time Use Survey | Activity file: what people do, hour by hour | **No** | 0 | - | - | RuntimeError: atusact-2025.zip: HTTP 403; atusact-2024.zip: HTTP 403 |
| BLS: business survival | How long new California businesses last | **No** | 0 | - | - | RuntimeError: ca_age_total_table7.txt: HTTP 403; ca_age_total_table6.txt: HTTP 403 |
| Census Business Dynamics Statistics | Businesses by state and age | Yes | 28,152 | 552 California rows | latest year 2023 | bds2024_st_fa.csv: HTTP 404 |
| Economic Census | File list for the latest census | Yes | 48 | - | 2022 | Folder list only; the sales files are picked when the model is checked |
| City of Sacramento: Traffic Counts | Every count, with cars and people on foot | Yes | 25,164 | all City | last edit 2026-08-07 | 59 fields; how many are filled is in data/source_tests/traffic_counts.json |
| City of Sacramento: Zoning | Zone shapes | Yes | 10,940 | all City | last edit 2026-11-11 | - |
| City of Sacramento: crime reports | Reports from the last three years | Yes | 173,195 | all City | last edit 2026-12-31 | Only field names are kept here |
| California childcare licensing | Licensed child care centers | Yes | 19,426 | 928 in Sacramento County | 2025-05-27 | - |
| OpenFreeMap | Map background, no key | Yes | 16 | one Downtown tile, 241,648 bytes | - | Row count is map layers |

## Addresses used

- Census ACS, 5-year population table b01003, block groups: https://www2.census.gov/programs-surveys/acs/summary_file/2024/table-based-SF/data/5YRData/acsdt5y2024-b01003.dat
- Census ACS, 5-year departure time to work, table b08302: https://www2.census.gov/programs-surveys/acs/summary_file/2024/table-based-SF/data/5YRData/acsdt5y2024-b08302.dat
- Census TIGER, california block group shapes: https://www2.census.gov/geo/tiger/TIGER2026/BG/tl_2026_06_bg.zip
- Census LODES, jobs by workplace block: https://lehd.ces.census.gov/data/lodes/LODES8/ca/wac/ca_wac_S000_JT00_2024.csv.gz
- Census LODES, home-to-work block pairs: https://lehd.ces.census.gov/data/lodes/LODES8/ca/od/ca_od_main_JT00_2024.csv.gz
- City of Sacramento open data, catalogue of published datasets: https://data.cityofsacramento.org/api/feed/dcat-us/1.1.json
- City ArcGIS server, service list, then rows in every relevant layer: https://services5.arcgis.com/54falWtcpty3V47Z/arcgis/rest/services
- OpenStreetMap: Overpass, main server, shops, food and services in the city's area: https://overpass-api.de/api/interpreter
- OpenStreetMap: Overpass, Kumi copy, shops, food and services in the city's area: none worked
- OpenStreetMap: Overpass, Private.coffee copy, shops, food and services in the city's area: https://overpass.private.coffee/api/interpreter
- OpenStreetMap: Geofabrik, map extract download: https://download.geofabrik.de/north-america/us/california/norcal-latest.osm.pbf
- OpenStreetMap: BBBike, map extract download: https://download.bbbike.org/osm/bbbike/Sacramento/Sacramento.osm.pbf
- City business register, business operation tax information: https://services5.arcgis.com/54falWtcpty3V47Z/arcgis/rest/services/account_data_with_header_NEW/FeatureServer/0
- SacRT, bus and light rail schedule (gtfs): https://apps.sacrt.com/gtfs/srtd/google_transit.zip
- BLS API: Consumer Expenditure Survey, household spending, by income fifth and for everyone: https://api.bls.gov/publicAPI/v1/timeseries/data/
- BLS API: wages, hourly pay, sacramento metro area: https://api.bls.gov/publicAPI/v1/timeseries/data/
- BLS: American Time Use Survey, activity file: what people do, hour by hour: none worked
- BLS: business survival, how long new california businesses last: none worked
- Census Business Dynamics Statistics, businesses by state and age: https://www2.census.gov/programs-surveys/bds/tables/time-series/2023/bds2023_st_fa.csv
- Economic Census, file list for the latest census: https://www2.census.gov/programs-surveys/economic-census/data/2022/
- City of Sacramento: Traffic Counts, every count, with cars and people on foot: https://services5.arcgis.com/54falWtcpty3V47Z/arcgis/rest/services/TrafficCount/FeatureServer/0
- City of Sacramento: Zoning, zone shapes: https://services5.arcgis.com/54falWtcpty3V47Z/arcgis/rest/services/Zoning/FeatureServer/0
- City of Sacramento: crime reports, reports from the last three years: https://services5.arcgis.com/54falWtcpty3V47Z/arcgis/rest/services/Police_Crime_3Years/FeatureServer/0
- California childcare licensing, licensed child care centers: https://data.chhs.ca.gov/dataset/46ffcbdf-4874-4cc1-92c2-fb715e3ad014/resource/7aed8063-cea7-4367-8651-c81643164ae0/download/tmpwya01y9s.csv
- OpenFreeMap, map background, no key: https://tiles.openfreemap.org/planet

OpenStreetMap is one map with several download servers, so one working server is enough.

The test says who it is (`sacramento-simulator (GitHub Actions)`) and never poses as a web browser. A refusal is recorded as a refusal.
