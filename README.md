# Sacramento Simulator

An interactive, open-data simulator of the City of Sacramento that models hourly foot traffic, unmet demand by business type, and available commercial retail/service spaces.

- **Live site (GitHub Pages):** https://andrewdehlert-blip.github.io/sacramento-simulator/
- **Data source connectivity check:** [results.md](./results.md)

## Running the Data Source Check

1. Open the **Actions** tab in this repository.
2. Select **Test Data Source Downloads**.
3. Click **Run workflow** on `main`.
4. The workflow tests downloads from the configured public data hosts and commits an updated table to `results.md`.

## Data & Licensing

This project uses free, public data sources (U.S. Census ACS & LEHD LODES, City of Sacramento Open Data, OpenStreetMap, SacRT, and BLS Consumer Expenditure data). All results shown by the simulator are estimates, not financial advice.

## Status

Under construction. See [PROGRESS.md](./PROGRESS.md) for what is done, what is next and what failed.
