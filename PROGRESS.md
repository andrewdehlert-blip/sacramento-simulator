# Progress

Live page: https://andrewdehlert-blip.github.io/sacramento-simulator/

A new session should read this file, `CLAUDE.md`, then the owner's prompt.

## Done (December 31, 2026)
- Saving to the project checked.
- `scripts/test_sources.py` fetches one real file or query from every source. Results are in `results.md`.
- `CLAUDE.md` corrected: sources no longer called "verified" on the strength of home pages, owners' details rule, Monday refresh.
- **Refresh data** (`.github/workflows/refresh.yml`) runs every Monday at 10:17 UTC, or by hand. It downloads the open data (`scripts/get_inputs.py`), keeps the reduced copy on the `inputs-cache` branch, then runs the simulation.
- **Run the simulation** (`.github/workflows/simulate.yml`, `scripts/simulate.py`) creates the people and moves them. It writes `data/site/` for the page. Full street-by-hour results go to the `model-cache` branch.
- First draft page: moving people, clock, weekday and Saturday, street shading, Sources page.
- Research by five helpers, in `data/research/`: costs for all eleven types, 7-Eleven franchise, wages, permits, zoning rules, 61 empty spaces (46 confirmed on a listing page, 15 leads), listing site terms, rents, survival rates, data addresses.

- Practice Monday refresh (December 31): `scripts/check_spaces.py` and `scripts/check_businesses.py`, run by **Weekly check of spaces and businesses** (`.github/workflows/weekly-check.yml`), because the Claude session's network can't reach the listing sites or the city's servers. Results in `data/checks/` (dated files, no page text, no owners' details, account numbers hashed, no street numbers). Spaces list now has `weekly_status`, `weekly_checked`, `weekly_note`. Business categories in `data/business_types.json`. First test logged in `docs/run-log.md`. `data/spaces-manual.csv` added, empty.
- Whole city simulated, at the owner's request after seeing the draft: 559,507 people against 559,507 in the Census for the same block groups, and 37,285 street pieces. `data/site/streets.json` now stores each street's daily total plus one of 96 typical day shapes (moves about 8% of foot traffic and 3% of cars into a neighboring hour).
- People only add a stop on foot within 0.6 km, and an open lot within 170 m of a place counts as its own parking. Without these two rules, suburban roads came out busier on foot than Downtown.

- How strongly a place draws people now follows Census jobs, not only the shops mapped in OpenStreetMap (`job_pull` in `scripts/simulate.py`).

- **Version 2 (Downtown and Midtown first):** map layers for 61 empty storefronts (`scripts/make_storefronts.py`) and 133 bare lots in the core (`scripts/get_land.py`), city rules per place (`scripts/site_rules.py`), eleven businesses tested at every place (`scripts/score_sites.py`, `js/risk.js`, `docs/SCORING.md`), new-building costs (`data/research/building_costs.json`), the Spaces and lots panel (`js/sites.js`, `js/site-layers.js`), middle-button turn and tilt (`js/camera.js`). `.github/workflows/sites.yml` renews it all after the Monday refresh.
- Car totals corrected and tested on neighborhoods set aside (`docs/CARS.md`).

- **Version 3, step 1, Best spaces:** a tab that ranks the ten confirmed storefronts least likely to fail for each business, with cards (`js/best.js`). Weekday and Saturday customers come from `a_day` in `scripts/score_sites.py` and the "daily" numbers in `data/score_settings.json` (assumed). Luck, break-even month and "Why this score" come from `js/risk.js`.
- The full refresh now works from downloads to scores (run 53069598746). Slow city servers have time limits and keep the last good copy.

- **Version 3, step 2, accuracy check:** 22 real shops that opened in 2022 or 2023 (`data/checks/openings.json`), rules fixed first in `docs/ACCURACY.md`, scored by `scripts/score_openings.py` and `scripts/check_openings.mjs`, shown on `accuracy.html`. Result: the level matched 7 of 22, worse than guessing that every shop lasts (17). 13 of 15 misses were too gloomy. Ranking 31 in 100 (coin flip 50). Luxury coffee, drive-up coffee, gym and salon look off. Nothing was retuned.

- **No budget limit, everything listed (owner's request):** `settings.money: null` in `js/risk.js` starts each place with its usual opening cost plus a 6 month reserve. "Best spaces" lists all 194 places for each type, with unconfirmed, unscorable and barred ones marked. This replaces the earlier rules that hid leads and full build-outs. The accuracy check uses the same setting: still 7 of 22, ranking 33 in 100.
- **Billboards:** 12 mapped in the city (`scripts/get_billboards.py`, OpenStreetMap), shown on the People tab with cars passing by hour (`js/billboards.js`). No City or Caltrans list was found on their map servers, so many are missing.

- **Better car and foot data (owner's request):** cars are blended with City counts and 2025 highway records (`scripts/fit_cars.py`, `data/counts/`): 72% of 441 unseen places within a factor of 2, was 56%. Foot traffic now has real SacRT boardings and walks for exercise and dogs, and is checked against 10 counted intersections: 61% of counted walkers at the middle place. Details in `docs/CARS.md`. The real-shop check moved from 7 to 8 of 22 as a result, without tuning. `sites.yml` now redoes that check, so the page can't drift from it.

- **Own background map (owner's request):** `tiles/sacramento.pmtiles` (26 MB, OpenStreetMap, built by `.github/workflows/basemap.yml` by hand or twice a year) and label fonts in `lib/glyphs/` replace OpenFreeMap. The page loads nothing from other servers. To test locally, use a server that can send parts of a file, or the page falls back to plain streets.

## Waiting for the owner
- **STOPPED after step 2.** The owner looks at the accuracy result before any retuning or step 3.
- Version 3 order: 1 Best spaces (done), 2 check scores against 15 to 30 real openings, then STOP and show results without retuning, 3 events and hotel guests.
- Should `data/checks/businesses-2026-12-31.json` (single business records, from the other session) stay public?

## Next, after the OK
1. Shortlist, gap map by color, the hide-neighborhoods test and the survival check, Downtown and Midtown first.
2. Second stop. Then scoring for the whole city, all the model tests, and `docs/REFRESH.md`.

## Known problems
- Downloaded inputs (`inputs-cache`) and full model results (`model-cache`) keep only the latest copy. Git history covers the page data and the spaces list. A dated weekly copy of the two caches needs the owner's OK (it changes how the refresh works).
- The register has no car wash category, and a "FITNESS/PERSONAL TRAINER" licence may be a trainer, not a gym.
- Foot traffic is barely tested: 10 intersections counted from 2013 to 2017. Simulated walkers are probably too few.
- Two Claude sessions work on this project (this one builds, another practices the Monday refresh). Pull before saving.
- Cars: a little low citywide (0.87 of counts at 441 set-aside places in the latest run), unsteady in Downtown and Midtown (1.42 in one run, 0.95 in the next with fresher inputs), and far too high on a few small streets (G Street, 23rd to 29th). Next: let small streets slow more when full.
- Scores FAILED their first check against real shops (see accuracy.html). The hide-neighborhoods test, the survival check and the full shortlist are still to do. Tutoring, laundromat, car wash and spa have fewer than 30 mapped shops, so they can't be tested.
- Tutoring is the only affordable type at medium risk, and has the weakest evidence (2 mapped shops, budget cut to 0.14).
- No type fits $150,000 on bare land. Nobody's asking price for a lot is known.
- `data/caltrans_counts.json` is renewed by hand (`scripts/caltrans_counts.py`).
- Many of the city's jobs (see `checks` in `data/site/meta.json`) belong to people recorded as living outside the five-county region. The simulation leaves them out (assumed). Revisit with the car totals.
- Visitors to the city rest on assumed outing rates.
- `www.bls.gov` refuses GitHub Actions (HTTP 403), so the hour-by-hour time-use file and the business survival file can't be downloaded. Published tables read by a helper are used instead.
- The state childcare list is dated May 2025.
- Zoning: 160 of 363 zone and type pairs are still "unknown". A Title 17 update is due for a council hearing on March 16, 2027, so drive-through rules may change.
- Laundromat and car wash sewer fees are unknown and could be large.
- Only 61 spaces found, not 75. Leads must stay off the shortlist until a listing page confirms them.
- The earlier session's work is still on the branches `claude/data`, `claude/model`, `claude/page` and `claude/source-tests`. Its gap score did no better than a coin flip (0.492), so its model is not reused.
