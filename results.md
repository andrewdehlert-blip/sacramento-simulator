# Data source test

Run on GitHub Actions: 2026-12-30 03:08 UTC

**9 of 11 tests returned real rows.** Each test downloads a real file or runs a real query, not a home page.

| Source | Tested | Worked | Rows | Sacramento | Data date | Errors and notes |
| --- | --- | --- | ---: | --- | --- | --- |
| Census ACS | 5-year population table B01003, block groups | Yes | 616,690 | 1024 Sacramento County block groups | 5 years ending 2024; file modified 29 Jan 2026 | Newer years tried: acsdt5y2025-b01003.dat: HTTP 401 |
| Census ACS | 5-year departure time to work, table B08302 | Yes | 616,690 | 1024 Sacramento County block groups | file modified 29 Jan 2026 | - |
| Census TIGER | California block group shapes | Yes | 25,607 | 1024 in Sacramento County | file modified 06 Oct 2026 | - |
| Census LODES | Jobs by workplace block | Yes | 264,817 | 11596 rows, 735,652 jobs in Sacramento County | 2024 data; file modified 14 Oct 2026 | - |
| Census LODES | Home-to-work block pairs | Yes | 16,385,254 | 689665 rows, 730,013 jobs in Sacramento County | 2024 data; file modified 14 Oct 2026 | - |
| City of Sacramento open data | Catalogue of published datasets | Yes | 144 | all City | newest entry 2026-12-29 | - |
| City ArcGIS server | Service list, then rows in every relevant layer | Yes | 1,130,365 | 45 relevant layers with rows, of 361 services | newest edit 2026-12-30 | 0 layers failed |
| Overpass (OpenStreetMap) | Shops, food and services in the city's area | **No** | 0 | - | - | ConnectionError: HTTPSConnectionPool(host='overpass-api.de', port=443): Max retries exceeded with url: /api/interpreter (Caused by NewConnectionError("HTTPSConnection(host='overpass-api.de', port=443): Failed to establish a new connection: [Errno 101] Network is unreachable")) |
| Geofabrik (OpenStreetMap) | Northern California extract | **No** | 0 | - | - | ConnectionError: HTTPSConnectionPool(host='download.geofabrik.de', port=443): Max retries exceeded with url: /north-america/us/california/norcal-latest.osm.pbf (Caused by NewConnectionError("HTTPSConnection(host='download.geofabrik.de', port=443): Failed to establish a new connection: [Errno 101] Ne |
| SacRT | Bus and light rail schedule (GTFS) | Yes | 194,417 | 2821 stops, 65 routes | service 20250105 to 20250405 | https://iportal.sacrt.com/gtfs/Roseville/google_transit.zip: ConnectionError: HTTPSConnectionPool(host='iportal.sacrt.com', port=443): Max retries exceeded with url: /gtfs/Roseville/google_transit.zip (Caused by NewConnectionError("HTTPSConnection(host='iportal.sacrt.com', port=443): Failed to establish a new connection: [Errno 111] Connection refused")); http://iportal.sacrt.com/GTFS/SRTD/google_transit.zip: ConnectionError: HTTPConnectionPool(host='iportal.sacrt.com', port=80): Max retries exceeded with url: /GTFS/SRTD/google_transit.zip (Caused by NewConnectionError("HTTPConnection(host='iportal.sacrt.com', port=80): Failed to establish a new connection: [Errno 111] Connection refused")); https://elkgrovetransit.com/gtfs: BadZipFile: File is not a zip file |
| BLS API | Household spending by income fifth | Yes | 100 | 25 of 25 series have data (national) | latest year 2025 | - |

## Addresses used

- Census ACS, 5-year population table b01003, block groups: https://www2.census.gov/programs-surveys/acs/summary_file/2024/table-based-SF/data/5YRData/acsdt5y2024-b01003.dat
- Census ACS, 5-year departure time to work, table b08302: https://www2.census.gov/programs-surveys/acs/summary_file/2024/table-based-SF/data/5YRData/acsdt5y2024-b08302.dat
- Census TIGER, california block group shapes: https://www2.census.gov/geo/tiger/TIGER2026/BG/tl_2026_06_bg.zip
- Census LODES, jobs by workplace block: https://lehd.ces.census.gov/data/lodes/LODES8/ca/wac/ca_wac_S000_JT00_2024.csv.gz
- Census LODES, home-to-work block pairs: https://lehd.ces.census.gov/data/lodes/LODES8/ca/od/ca_od_main_JT00_2024.csv.gz
- City of Sacramento open data, catalogue of published datasets: https://data.cityofsacramento.org/api/feed/dcat-us/1.1.json
- City ArcGIS server, service list, then rows in every relevant layer: https://services5.arcgis.com/54falWtcpty3V47Z/arcgis/rest/services
- Overpass (OpenStreetMap), shops, food and services in the city's area: none worked
- Geofabrik (OpenStreetMap), northern california extract: none worked
- SacRT, bus and light rail schedule (gtfs): https://www.sacrt.com/wp-content/uploads/google_transit.zip
- BLS API, household spending by income fifth: https://api.bls.gov/publicAPI/v1/timeseries/data/

`www.bls.gov` refused the December 27 test (HTTP 403), so the official BLS API is used instead.
