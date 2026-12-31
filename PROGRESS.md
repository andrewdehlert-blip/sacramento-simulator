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

## Waiting for the owner
- FIRST STOP: the owner has seen the first draft and asked for the other streets (done). Scoring has not been approved yet.

## Next, after the OK
1. Scoring for all eleven types, the gap map, empty spaces and the shortlist, Downtown and Midtown first.
2. Second stop. Then scoring for the whole city, all the model tests, and `docs/REFRESH.md`.

## Known problems
- Downloaded inputs (`inputs-cache`) and full model results (`model-cache`) keep only the latest copy. Git history covers the page data and the spaces list. A dated weekly copy of the two caches needs the owner's OK (it changes how the refresh works).
- The register has no car wash category, and a "FITNESS/PERSONAL TRAINER" licence may be a trainer, not a gym.
- Foot traffic can't be tuned or tested: 35 of 25,164 city counts recorded anyone on foot, all 2013 to 2015. The page says "untested".
- On the same 51 Downtown and Midtown streets, the citywide run has about 24% fewer cars than the first draft (rank correlation 0.86 against 0.89). Correct car totals against counts matched by location, using part of them and testing on the rest, before scoring car-based types.
- Two Claude sessions work on this project (this one builds, another practices the Monday refresh). Pull before saving.
- Simulated cars rank streets well against the city's counts (0.74 over 257 streets citywide; 0.89 in Downtown and Midtown) but total about a third of them. Many counts are old. Needs work before drive-up coffee and car washes are scored.
- Many of the city's jobs (see `checks` in `data/site/meta.json`) belong to people recorded as living outside the five-county region. The simulation leaves them out (assumed). Revisit with the car totals.
- Visitors to the city rest on assumed outing rates.
- `www.bls.gov` refuses GitHub Actions (HTTP 403), so the hour-by-hour time-use file and the business survival file can't be downloaded. Published tables read by a helper are used instead.
- The state childcare list is dated May 2025.
- Zoning: 160 of 363 zone and type pairs are still "unknown". A Title 17 update is due for a council hearing on March 16, 2027, so drive-through rules may change.
- Laundromat and car wash sewer fees are unknown and could be large.
- Only 61 spaces found, not 75. Leads must stay off the shortlist until a listing page confirms them.
- The earlier session's work is still on the branches `claude/data`, `claude/model`, `claude/page` and `claude/source-tests`. Its gap score did no better than a coin flip (0.492), so its model is not reused.
