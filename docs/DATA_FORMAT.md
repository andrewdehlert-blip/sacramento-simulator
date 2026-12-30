# Shared data format

Three parts talk only through these files:

`scripts/fetch_data.py` -> `data/clean/` -> `scripts/build_model.py` -> `data/site/` -> `index.html`

All JSON is UTF-8, compact, coordinates WGS84 rounded to 5 decimals. Unknown is `null`, never a guess.
Never use or store race or ethnicity, or personal names, phones or emails.
Place unit: **H3 cell, resolution 9** (about 0.1 km2). Cell ids are H3 strings.
Area: `SIM_AREA=core` (Downtown + Midtown) or `city`. In `core`, businesses, jobs and people within
1.5 km outside still count, as cells with `"in_area": false`; results are shown only for `in_area` cells.

Every figure is `measured` (counted by a source), `estimated` (computed from sources) or `assumed` (our judgement).

## Business types (key: label; OSM tags)

grocery: Grocery (shop=supermarket,grocery,greengrocer) | convenience: Convenience store (shop=convenience) |
pharmacy: Pharmacy (amenity=pharmacy, shop=chemist) | restaurant: Restaurant (amenity=restaurant) |
fast_food: Quick-serve food (amenity=fast_food) | cafe: Cafe (amenity=cafe, shop=coffee) |
bar: Bar or pub (amenity=bar,pub) | bakery: Bakery (shop=bakery,pastry) |
gym: Gym (leisure=fitness_centre) | hair_beauty: Hair and beauty (shop=hairdresser,beauty) |
laundry: Laundry (shop=laundry,dry_cleaning) | clothing: Clothing and shoes (shop=clothes,shoes) |
hardware: Hardware (shop=hardware,doityourself) | childcare: Childcare (amenity=childcare,kindergarten) |
clinic: Doctor or clinic (amenity=doctors,clinic) | dentist: Dentist (amenity=dentist) |
bank: Bank (amenity=bank) | pet: Pet store or vet (shop=pet, amenity=veterinary) |
bookstore: Bookstore (shop=books) | bike: Bike shop (shop=bicycle)

## data/clean/ (written by fetch_data.py)

- `cells.json`: list of `{id, lat, lon, in_area, neighborhood, pop, households, median_income, no_car_households,
  jobs, jobs_sector:{CNS01..CNS20}, resident_workers, transit_departures:[24 weekday counts], commercial_share (0-1, by zoning)}`.
  Block and block-group figures are shared out to cells.
- `depart_time.json`: `{hours:[24 shares, sum 1], status, source, date}` when Sacramento residents leave for work.
- `commute.json`: list of `[home_cell, work_cell, jobs]`; `"OUT"` is used for anywhere beyond the cells list.
- `businesses.json`: list of `{id, name, type, lat, lon, cell, date}` (OSM; active only). `date` = last edit.
- `spaces.json`: list of `{id, kind, lat, lon, cell, address, zone, size_sqft, size_status, rent, condition, source, date, evidence, allowed_types}`.
  `kind` = `vacant_unit` (OSM vacant/disused shop) or `vacant_lot` (City Vacant Lot Program case in a zone that allows commerce).
  `rent` and `condition` are `null` unless a public source states them. `allowed_types` = list of type keys, or `null` if not determined.
- `spending.json`: `{type: {by_income:[[income_midpoint, dollars_per_household_per_year] x5], year, status, source, note}}` (BLS, national). Types with no matching series are left out.
- `area.geojson`: outline of the area, plus neighbourhoods, each with `properties.name`.
- `sources.json`: list of `{name, what, url, date, rows, status, licence}` for the page.

## data/site/ (written by build_model.py)

- `meta.json`: `{generated, area, center:[lon,lat], types:{key:{label, beta_km, status, note, demand_unit}}, sources, assumptions:[{text, value, status}], counts, fixture}`.
  `demand_unit` is `"dollars_per_year"` or `"visits_per_year"`. `fixture: true` only for made-up test data; the page must then show a large "TEST DATA" banner.
- `cells.json`: `{ids, lat, lon, in_area, neighborhood, pop, jobs, median_income, commercial_share}` as parallel arrays. All other arrays use this order.
- `presence.json`: `{weekday:[24][cell], weekend:[24][cell], parts:{weekday:{home,work,visit}: each [24][cell]}, status, weekend_status}` people present in each hour.
- `flows.json`: `{trips:[[from_index, to_index, people_per_day, purpose, profile]], profiles:{name:[24 shares]}, note}`; largest trips only, at most 2500, for animation. Purposes `commute_out`, `commute_home`, `visit`.
- `demand.json`: `{type: [demand per cell]}` yearly.
- `outlets.json`: list of `[cell_index, lat, lon, type, name]` existing businesses.
- `gaps.json`: `{type: {score:[0-100 or null per cell], unmet:[yearly demand not well served, per cell], new_outlet:[estimated yearly demand a new average outlet would draw, per cell]}}`.
- `spaces.json`: clean `spaces.json` plus `cell_index` and `best:[{type, score, new_outlet, why}]` (up to 5, allowed types only).
- `validation.json`: `{method, folds, seed, overall:{auc, ci_low, ci_high, n}, baseline:{name, auc}, by_type:{type:{auc, ci_low, ci_high, n}}, limits}`.
  Unfavourable results are published too.

## Shared formula, so that the page can recompute when someone adds a business

Demand in cell `i` for type `t` is `D[i]`. An outlet in cell `j` pulls with weight `w = exp(-d_ij / beta_km)`,
`d` = straight-line km between cell centres (0.12 km inside the same cell). An outside option (go elsewhere, shop online, go without)
always has weight `w0 = 0.5`. An outlet's draw is `sum_i D[i] * w_ij / (w0 + sum over outlets k of w_ik)`.
`new_outlet[j]` is exactly that draw for one outlet added at `j`; `unmet[i]` is `D[i] * w0 / (w0 + sum_k w_ik)`.

## Changes after the first real data

1. **Zoning not checked.** `spaces.json` in `data/site` gains `zoning_checked` (true or false). If `allowed_types` is `null`,
   `best` is still filled from all types, with `zoning_checked: false`, but only for spaces in a cell with commercial zoning.
   The page must say "Zoning not checked. Confirm with the City" on each of them, and must not call them allowed.
   `allowed_types` may be filled only from the City's published zoning rules, with the rule and its address in `evidence`; never from memory.
2. **Businesses from the City register.** `businesses.json` gains `source` (`osm` or `city_register`). Register rows may be added
   only if the business is active, the register's own category maps clearly to one of our types, it has a location inside the area,
   and it isn't already in OSM. Names that could be a person's are `null`.
3. **Thin data.** `meta.types[key]` gains `thin_data` (true or false): true when there is reason to think many existing businesses
   are missing from the sources. The page must warn that a gap for such a type may be missing data, not a missing business.

## Location fit (optional output; the page must load without it)

The gap score measures demand that is not well served. It does not measure where businesses tend to open.
Location fit is a separate figure for that. The two are never mixed in `score`.

- `gaps.json` `{type}.fit`: `[0-100 or null per cell]`. 80 means the cell looks more like the places where this type really is
  than 80% of the area's commercial land.
- `validation.json` `location_fit`: `{method, folds, seed, overall, baseline, by_type, differences:[{against, diff, ci_low, ci_high}], beats_baseline, limits}`.
  `overall`, `baseline` and `by_type` have the same shape as for the gap score.
- `spaces.json` `best` is ordered by the square root of gap score x fit if `beats_baseline` is true, else by gap score. `score` is always the gap score.

Plan, written before the first run on real data (one analysis, one report, no reruns to improve the result; the same analysis runs again only when the data changes):

- Model: ridge logistic regression of real outlets against random commercial land, per type (`scripts/location_fit.py`).
- Features: people present at night, midday and evening (commuting only), residents, jobs, transit departures, commercial zoning, and
  businesses of other types; in the cell and within 0.7 km. Outlets and jobs of the type's own trade are left out. No income, race or ethnicity.
- Folds: 5 outer and 4 inner folds made of whole 2 km blocks (1 km if the area has under 500 cells). Training cells within 0.7 km of a test cell are dropped.
  The penalty (0.01 to 100) is chosen on inner folds only.
- 30 or more outlets: own model. 10 to 29: one shared model. Fewer: `null`.
- Result: the chance that a real outlet's cell beats a random commercial spot in the same outer fold, over all outlets. Compared on the same folds with a coin toss,
  commercial share, and the number of other businesses nearby. Intervals redraw whole blocks 1,000 times.
- `beats_baseline` is true only if the whole interval of the difference from the number of other businesses nearby is above 0.
