# Data source test

Run on GitHub Actions: 2026-12-30 03:19 UTC

**13 of 15 tests returned real rows.** Each test downloads a real file or runs a real query, not a home page.

| Source | Tested | Worked | Rows | Sacramento | Data date | Errors and notes |
| --- | --- | --- | ---: | --- | --- | --- |
| Census ACS | 5-year population table B01003, block groups | Yes | 616,690 | 1024 Sacramento County block groups | 5 years ending 2024; file modified 29 Jan 2026 | Newer years tried: acsdt5y2025-b01003.dat: HTTP 401 |
| Census ACS | 5-year departure time to work, table B08302 | Yes | 616,690 | 1024 Sacramento County block groups | file modified 29 Jan 2026 | - |
| Census TIGER | California block group shapes | Yes | 25,607 | 1024 in Sacramento County | file modified 06 Oct 2026 | - |
| Census LODES | Jobs by workplace block | Yes | 264,817 | 11596 rows, 735,652 jobs in Sacramento County | 2024 data; file modified 14 Oct 2026 | - |
| Census LODES | Home-to-work block pairs | Yes | 16,385,254 | 689665 rows, 730,013 jobs in Sacramento County | 2024 data; file modified 14 Oct 2026 | - |
| City of Sacramento open data | Catalogue of published datasets | Yes | 144 | all City | newest entry 2026-12-29 | - |
| City ArcGIS server | Service list, then rows in every relevant layer | Yes | 1,130,365 | 45 relevant layers with rows, of 361 services | newest edit 2026-12-30 | 0 layers failed |
| OpenStreetMap: Overpass, main server | Shops, food and services in the city's area | **No** | 0 | - | - | ConnectionError: HTTPSConnectionPool(host='overpass-api.de', port=443): Max retries exceeded with url: /api/interpreter (Caused by NewConnectionError("HTTPSConnection(host='overpass-api.de', port=443): Failed to establish a new connection: [Errno 111] Connection refused")) |
| OpenStreetMap: Overpass, Kumi copy | Shops, food and services in the city's area | Yes | 3,314 | 328 marked vacant or disused | map as of 2026-12-23 | - |
| OpenStreetMap: Overpass, Private.coffee copy | Shops, food and services in the city's area | Yes | 3,324 | 328 marked vacant or disused | map as of 2026-12-30 | - |
| OpenStreetMap: Geofabrik | Map extract download | **No** | 0 | - | - | ConnectionError: HTTPSConnectionPool(host='download.geofabrik.de', port=443): Max retries exceeded with url: /north-america/us/california/norcal-latest.osm.pbf (Caused by NewConnectionError("HTTPSConnection(host='download.geofabrik.de', port=443): Failed to establish a new connection: [Errno 111] Co |
| OpenStreetMap: BBBike | Map extract download | Yes | 9,475 | 6288 shop/amenity points in the city's area | file modified 26 Dec 2026 | 30 MB; row count is shop and amenity points only. Covers the whole city: yes (file covers [38.374, -121.625, 38.738, -121.154], city needs [38.437, -121.561, 38.686, -121.362]) |
| City business register | Business Operation Tax Information | Yes | 64,918 | all City | last edit 2026-12-29 | 28 fields; only field names are kept here because the register names people |
| SacRT | Bus and light rail schedule (GTFS) | Yes | 194,439 | 2822 stops, 64 routes | service 20260809 to 20270102 | Timetable is current.  |
| BLS API | Household spending by income fifth | Yes | 100 | 25 of 25 series have data (national) | latest year 2025 | - |

## Addresses used

- Census ACS, 5-year population table b01003, block groups: https://www2.census.gov/programs-surveys/acs/summary_file/2024/table-based-SF/data/5YRData/acsdt5y2024-b01003.dat
- Census ACS, 5-year departure time to work, table b08302: https://www2.census.gov/programs-surveys/acs/summary_file/2024/table-based-SF/data/5YRData/acsdt5y2024-b08302.dat
- Census TIGER, california block group shapes: https://www2.census.gov/geo/tiger/TIGER2026/BG/tl_2026_06_bg.zip
- Census LODES, jobs by workplace block: https://lehd.ces.census.gov/data/lodes/LODES8/ca/wac/ca_wac_S000_JT00_2024.csv.gz
- Census LODES, home-to-work block pairs: https://lehd.ces.census.gov/data/lodes/LODES8/ca/od/ca_od_main_JT00_2024.csv.gz
- City of Sacramento open data, catalogue of published datasets: https://data.cityofsacramento.org/api/feed/dcat-us/1.1.json
- City ArcGIS server, service list, then rows in every relevant layer: https://services5.arcgis.com/54falWtcpty3V47Z/arcgis/rest/services
- OpenStreetMap: Overpass, main server, shops, food and services in the city's area: none worked
- OpenStreetMap: Overpass, Kumi copy, shops, food and services in the city's area: https://overpass.kumi.systems/api/interpreter
- OpenStreetMap: Overpass, Private.coffee copy, shops, food and services in the city's area: https://overpass.private.coffee/api/interpreter
- OpenStreetMap: Geofabrik, map extract download: none worked
- OpenStreetMap: BBBike, map extract download: https://download.bbbike.org/osm/bbbike/Sacramento/Sacramento.osm.pbf
- City business register, business operation tax information: https://services5.arcgis.com/54falWtcpty3V47Z/arcgis/rest/services/account_data_with_header_NEW/FeatureServer/0
- SacRT, bus and light rail schedule (gtfs): https://apps.sacrt.com/gtfs/srtd/google_transit.zip
- BLS API, household spending by income fifth: https://api.bls.gov/publicAPI/v1/timeseries/data/

The first run (30 Dec 2026, 03:08 UTC) could not reach `overpass-api.de` or `download.geofabrik.de` (network unreachable), and used a SacRT timetable that ended 5 April 2025.

OpenStreetMap is one map with several download servers, so one working server is enough.

`www.bls.gov` refused the December 27 test (HTTP 403), so the official BLS API is used instead.
