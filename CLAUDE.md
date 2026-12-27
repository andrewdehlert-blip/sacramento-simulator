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
  - Verified reachable from GitHub Actions (`results.md`): `www2.census.gov`, `lehd.ces.census.gov`, `data.cityofsacramento.org`, `services5.arcgis.com`, `download.geofabrik.de`, `overpass-api.de`, `apps.sacrt.com`.
  - Note: `www.bls.gov` returned HTTP 403 from GitHub Actions datacenter IPs; fetch BLS Consumer Expenditure Survey data via the free BLS Public Data API (`api.bls.gov`) or a local download script run on the developer's machine.

## Development Workflow
1. Start with a fast working MVP for **Downtown and Midtown Sacramento** first, then expand citywide.
2. Validate the model with a holdout test (hide real businesses and check whether the model scores their locations higher than random commercial spots) and publish the test results on the site.
3. Keep raw large downloads in `data/raw/` (gitignored) and commit only clean, compact, public-safe data files needed by the static site.
