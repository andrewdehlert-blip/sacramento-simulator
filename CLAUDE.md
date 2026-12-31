# Claude Code Instructions — Sacramento Simulator

## Repo Rules (Strict)
- **Public & free only:** This is a public GitHub repository hosted on GitHub Pages. Never commit personal info, budgets, passwords, tokens, API keys, or private notes. Keep private configuration in `.env` or `private/` (both gitignored).
- **No paid APIs or trials:** Use free, public data sources only. Do not sign up for services, spend money, or make paid API calls without explicit approval.
- **No bulk scraping of private listings:** Follow every site's terms of service; never copy listing photos or descriptions, and never store Mapbox standard search results (use Mapbox only for live checks/walk-times unless terms explicitly allow caching).
- **Ethics & fairness:** Never use race or ethnicity in any score or model feature.
- **Honesty & verification:**
  - Label every figure as **measured**, **estimated**, or **assumed**, with source and date.
  - Never invent missing numbers; mark unknown rent/size/condition explicitly as `unknown`.
  - Include a clear disclaimer on the site that results are estimates, not financial advice.
  - Never claim a script, build, or page works until it has been tested and verified.

## Deployment & Data Pipeline
- **Hosting:** Static web app served from GitHub Pages (`main` branch, `/` root, `index.html`). Must work cleanly on desktop and mobile.
- **Map:** Use OpenStreetMap data/shapes (with proper OpenStreetMap attribution) and free map rendering (e.g., MapLibre GL JS / Leaflet / static vector or GeoJSON layers) so the published GitHub Pages site works for anyone with the link.
- **Data refresh:** Keep data-fetching scripts reproducible in Python under `scripts/`, with GitHub Actions workflows under `.github/workflows/` for automated/manual refreshes.
  - Which sources really work is in `results.md`. It is rewritten by `scripts/test_sources.py`, which fetches one real file or query from each source and records row counts, dates and errors. The December 27 test only opened home pages, so it proved nothing about the data.
  - `www.bls.gov` refuses GitHub Actions (HTTP 403). Use the free BLS Public Data API (`api.bls.gov`, 25 requests a day, 25 series each) and save its answers.
  - Every request says who it is, for example `sacramento-simulator (GitHub Actions)`. Never pose as a web browser to get past a refusal.
- **Refresh:** the data refreshes early every Monday, by a scheduled GitHub Actions run that can also be started by hand.
- **Owners' details:** remove business owners' names, phone numbers and mailing addresses before anything is saved, logs included.

## Development Workflow
0. Read `PROGRESS.md` first and update it after every step.
1. Start with a fast working MVP for **Downtown and Midtown Sacramento** first, then expand citywide.
2. Test the model by hiding whole neighborhoods, and publish the result on the site even if it is bad.
3. Keep raw large downloads in `data/raw/` (gitignored) and commit only clean, compact, public-safe data files needed by the static site.
