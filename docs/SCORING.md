# How the scores are worked out

**Status: failed its first check against real shops (docs/ACCURACY.md).** These are estimates, not financial advice. The check that hides whole neighborhoods has not been run, so nothing here says the model is right.

Two parts:
1. `scripts/score_sites.py` estimates customers and sales for eleven business types at every empty storefront and every Downtown and Midtown lot. It writes `data/site/site_scores.json`.
2. `js/risk.js` opens each business 1,000 times on the page, with good, normal and bad luck, and counts how often it fails.

## Customers and sales
- **Who spends.** Homes by block with income, renters, cars and children (Census, 5 years ending 2024). Jobs by block (Census LODES 2024), less the share working from home (assumed). People on foot and cars on each street come from our simulation, which is **untested**. The 0 to 100 index is never used. Race and ethnicity are never read.
- **How much.** One yearly budget per household and type, from US household spending by income fifth (Bureau of Labor Statistics, 2025; childcare 2022; tutoring the average of 2022 to 2025). Most types have no line of their own, so they take an **assumed** share of the nearest one. Childcare instead counts children aged 2 to 4 with working parents, times tuition.
- **Nobody is counted twice.** Each budget is split between home, work and the way, adding to 1. The script stops if sales, leaks and money spent elsewhere don't add up to the budget.
- **Where they go.** People choose among all shops by minutes along real streets, size or brand, and income. Each shop's pull falls with travel time. Some money leaks online, to home or out of the area (assumed).

| Type | Main customers | Split: home, work, on the way |
| --- | --- | --- |
| Luxury coffee | Higher incomes; people walking by, offices | 35, 30, 35 |
| Budget coffee | Stops along the way, mostly mornings | 20, 30, 50 |
| Drive-up coffee | Passing cars only, never people on foot | 25, 10, 65 |
| Gym | Homes and jobs nearby | 75, 25, 0 |
| Convenience store | Closest shop, half of passers-by in cars | 45, 15, 40 |
| Laundromat | Renters nearby | 100, 0, 0 |
| Car wash | Passing cars, homes with a car | 35, 5, 60 |
| Salon or barber | Homes and work | 70, 25, 5 |
| Spa | Homes and work, higher incomes | 70, 30, 0 |
| Childcare | Working parents, against licensed places | 75, 25, 0 |
| Tutoring | Homes with children aged 5 to 17 | 100, 0, 0 |

- **Rivals.** OpenStreetMap, the City register's Downtown and Midtown shops, and the state's licensed childcare centers (file dated May 2025; 69 of 435 have no position). Coffee is sorted by brand, name and tags: sure for drive-up chains, likely for known names, a guess for other cafes. A shop of another coffee kind counts a quarter.
- **Gap.** How much more a usual-size new shop would sell there than the middle existing shop of its type in the city. Under 20% is not a gap. Tutoring has only 2 mapped shops in the city, so no gap is given.
- **Salon.** The shop is paid by chair renters, so income is chairs filled times chair rent, never haircuts. Half of what fills a chair follows local demand (assumed).
- **Bare land.** Uses the small building in `building_costs.json`. Where the zone requires a bigger one (`min_building_sqft`), the building price grows in step with its size. Site work and fees are not raised, so the real cost is probably higher. Whether a hut or open wash is exempt is unknown.

### Model against published sales, per usual shop a year
Where they differ by more than 25%, the budget is corrected, with one factor per type. The three coffee types are solved together because they share customers. Both numbers are in `types[...].check`.

| Type | Model before | Cost file | Model after | County average, 2022 |
| --- | ---: | ---: | ---: | ---: |
| Luxury coffee | $362,000 | $450,000 | $362,000 | $1,010,000 |
| Budget coffee | $369,000 | $300,000 | $369,000 | $1,010,000 |
| Drive-up coffee | $457,000 | $700,000 | $700,000 | $1,010,000 |
| Gym | $405,000 | $234,000 | $234,000 | $1,049,000 |
| Convenience store | $722,000 | $791,000 | $722,000 | $1,390,000 |
| Laundromat | $689,000 | $271,000 | $271,000 | hidden by the Census |
| Car wash | $214,000 | $103,000 | $103,000 | $900,000 |
| Salon (clients' spending) | $873,000 | $374,000 | $374,000 | $306,000 |
| Spa | $888,000 | $250,000 | $250,000 | $440,000 |
| Childcare | $354,000 | $571,000 | $571,000 | $621,000 |
| Tutoring | $1,261,000 | $176,000 | $176,000 | $769,000 |

County averages are the 2022 Economic Census: places with staff, all sizes, chains included.
**Matching these figures is not proof.** The correction forces the match. A factor far below 1 (tutoring 0.14, spa 0.28, laundromat 0.39, salon 0.43, car wash 0.48) most likely means rivals are missing from the map.

## Risk
- **The page no longer has a budget limit.** Each place starts with the middle "money needed" below. The results with $150,000 further down are from before that change.
- 36 months from signing. **A try fails if the money runs out, or if the third year loses money.** Low is under 20%, medium 20 to 40%, high over 40%.
- **Luck** moves sales (1 chance in 10 of the low figure or worse, 1 in 10 of the high figure or better), each year's trade (6%), wages, repairs, opening costs, opening date, the build-up of sales, unknown rent and unknown condition.
- **Opening** counts equipment, repairs, permits, insurance, stock, deposit and all rent until opening day.
- **Build-up** takes 6 to 18 months, as the brief says. Our research suggests up to 30 for childcare and tutoring, so the brief's limit is kinder to them.
- **Wages** are Sacramento middle wages (May 2025) raised 0 to 12%, never under the 2027 minimum of $17.40, plus payroll tax and workers' compensation. Paid hours follow sales. My hours replace only staff who need no license; in childcare that means the aide.
- **Money needed** is opening plus 6 months of rent, bills and the least staff a shop can run with. "Tight" is over 80% of the money; "over budget" is more than all of it. No loan.
- **Left for me** is before tax and before the pay slider is taken out. The pay slider starts on opening day.
- **Inflation** is left out on both sides: sales, wages and rent are in today's dollars.
- **Closing early** is shown as 3 to 12 months of rent (assumed). It does not change the count of failures.
- Same seed, same answer. Every place meets the same 1,000 runs of luck, so sliders move the result smoothly.

## What the results say (December 31, 2026; $150,000, 20 hours, $0 pay)
- **No pair is low risk.** Of 24 core storefronts, three fit the money at medium risk, all tutoring: 630 K Street (38 of 100 fail), 727 K Street (40) and 1019-1021 9th Street (40). See weak point 1 before trusting them.
- **Every type on all 133 core lots is over budget** and fails 100 of 100.
- Is the model broken, or is it the money? Mostly the money. At the middle storefront, a convenience store fails 100 of 100 with $150,000, 37 with $300,000 and 23 with $1,000,000. Budget coffee fails 95, 46 and 37.
- Salons fail because chair rent rarely covers the shop's own rent, whatever the money.
- It may be too gloomy: about 36% of new California workplaces close within 3 years (Bureau of Labor Statistics). Nothing was tuned to close that difference.

## Assumed numbers
All are in `data/score_settings.json`, each with a note, or marked "assumed" in `data/research/costs_*.json`. Each was lowered and raised by 25% (`node scripts/check_risk.mjs`). The ones that matter most:

| Changed by 25% | Affordable pairs at low or medium risk (now 3): lower / higher |
| --- | --- |
| Paid hours | 8 / 0 |
| All sales | 0 / 7 |
| Other monthly bills | 4 / 0 |
| How far people travel | 0 / 4 |
| Parking minutes | 4 / 0 |
| Goods and supplies share | 3 / 1 |
| Extra charges on top of rent | 3 / 1 |

No single change moved any storefront's first choice, which is always tutoring. Opening costs change the order of the 15 least risky pairs most (12 or 13 of 15 stay).

## The five weakest points
1. **Tutoring, the only affordable type, has the weakest evidence.** Two rivals are mapped in the city, out of up to 226 in the register, and its budget was cut to a seventh to match one published figure.
2. **Foot traffic is untested and cars run at about a third of the City's counts.** Sales use each street's share, not the total, but wrong shares would move coffee, convenience, drive-up and car wash sales.
3. **Typical sales and paid hours are mostly assumed**, and they decide most results.
4. **Many rivals are missing from the map**: register matches are missing for up to 92% of spas, 74% of gyms and 71% of salons. Many of those are homes, trainers or single chairs.
5. **No test against real shops yet.** Rent, condition and owners' prices are often unknown, and every lot is costed with rough building prices.

## Run it again
```
python scripts/site_rules.py            # fills "allowed" in storefronts.json and land.json
python scripts/score_sites.py           # about 1 minute, 1.2 GB of memory; needs data/inputs/
python tests/score_test.py
node --test tests/risk.test.mjs
node scripts/check_risk.mjs --brief     # leave out --brief to see every site
```
`python scripts/score_sites.py --vary` (about 4 minutes) also remakes the 25% tests of demand. Run it again after streets.json, places.json, building_costs.json or the sites change.
`python scripts/score_sites.py --fetch` renews the childcare and sales lists. It needs GitHub Actions (`.github/workflows/sites.yml`).
