# Cars and walkers against real counts

## Latest, December 31, 2026 (evening): blended with real counts
**Cars.** The simulation is now corrected street by street (`scripts/fit_cars.py`) with 1,410 places the City counted and federal highway records for 2025 (`data/counts/hpms.json`). An error found at one place is carried along the same street and, more weakly, to streets nearby. Records that clash badly with the other evidence are ignored: one said 872 cars on 16th Street, where the City counted over 16,000.

At 441 places in neighborhoods never used for tuning:

| | Middle share | Total share | Rank match | Within a factor of 2 | Typical error |
|---|---|---|---|---|---|
| Before | 0.89 | 1.02 | 0.83 | 56% | 1.83 times |
| **Now** | **1.02** | **0.96** | **0.88** | **72%** | **1.46 times** |
| Downtown and Midtown before, 75 places | 0.97 | 1.69 | 0.69 | 53% | 1.94 times |
| **Downtown and Midtown now** | **1.09** | **1.20** | **0.69** | **76%** | **1.43 times** |

Three cautions. The highway records may rest on some of the same City counts, so the test is not fully independent. The fault on 16th Street was found by looking at counted places, test places included, though the cutoff was tuned on the others. The page itself uses every count, so it should do better than this next to a counted spot.

The busiest afternoon hour now carries 8.5% of the day (8.9% counted, 7.4% before).

**Walkers.** Added: real SacRT riders at each stop (2022 boardings times 1.6 for growth, estimated), walks for exercise and walks with dogs (national time-use survey, with assumed shares). Checked against the only usable counts, 10 intersections from 2013 to 2017 (`data/counts/foot.json`): the middle place shows 61% of the people counted (55% before), 65% of hours are within a factor of 2 (60% before), typical error 1.63 times (1.82 before). The order of the ten places did not improve (0.65 against 0.71), which is within chance for ten places. Foot traffic is still barely tested, and probably too low.

Everything below is the earlier write-up.

# Cars on streets: what was wrong, what changed, how good it is now

Made December 31, 2026. Every car total is an **estimate**. Settings are in `data/settings.json`, the full test in `data/car_check.json`.

## What was wrong
Measured at the same 441 test places, the first version showed 22% of the counted cars at the middle place. The causes:
1. **Too few car trips.** The model had about 1.0 vehicle trip a day per city resident. Regional figures work out to about 2.1 (estimated from SACOG, 2016). School runs, visits, drive-throughs, vans, trucks and traffic from other regions were missing.
2. **Too many cars on freeways.** Freeways never got busy, and drivers on main streets waited at every driveway and footpath crossing. Freeways carried 1.4 times the Caltrans figure while streets were short.
3. **Lost outings.** If an outing fell during work or school, it was deleted: 46,200 of 61,651 workers' outings. With the smaller local choice of places, this is why Downtown and Midtown lost about 24% of their cars when the model grew to the whole city. Outings from the rest of the city into the core fell from about 68,000 to 31,000.
4. **Errors the other way.** Trips out of the city by residents were counted twice, and outings were too long (9.9 miles on average, now 6.2).

The 93,207 jobs held by people beyond the region are still left out of the simulated people. Cars crossing the region's edge are now added from Caltrans volumes.

## What changed
- Missing trips are added as cars only. They add no walkers.
- Roads slow down as they fill, in four rounds. Waits happen only where streets for cars meet.
- Outings that clash with work or school move to a free hour.
- **A small correction at the end:** one factor per kind of road, for the core and the rest. It runs from 0.76 to 1.47 and is fitted on 967 places. It changes cars only, never walkers or the dots.

## The counts
Of 6,358 City rows since 2010, 4,524 could be placed, at 1,410 spots. Of the rest, 566 had no daily total, 777 had cross streets not found on the map or not meeting the street, 201 had a direction that did not fit the street, and 290 had other problems. At 726 spots with both, counts since 2010 are about 5% below older ones (middle value), so older ones are not used.

## The test: whole neighborhoods set aside
| | Middle share of counted cars | Total share | Rank match | Within a factor of 2 | Typical error |
|---|---|---|---|---|---|
| First version, 441 places | 0.22 | 0.37 | 0.74 | 23% | 4.7 times |
| Causes fixed, no correction | 0.78 | 0.93 | 0.83 | 58% | 1.8 times |
| **Now, with correction** | **0.96** | **1.05** | **0.82** | **58%** | **1.7 times** |
| Core only, no correction, 75 places | 1.06 | 1.65 | 0.65 | 60% | 1.8 times |
| **Core only, with correction** | **1.42** | **2.10** | **0.58** | **53%** | **1.9 times** |

**In the core, the correction made the test worse.** The core also ranks worse than in the first version (0.69). The choice was kept because a check on the other neighborhoods favored it. Leaving out each neighborhood in turn, the core gets 1.04, 1.26, 0.68 and 63%. That check is kinder, because it includes places used for tuning. I saw the test results between runs, but tuned on the other places.

## What is still weak
- **Some small streets get far too many cars.** G Street between 23rd and 29th shows about 30,000 a day against 3,000 to 5,000 counted. Youngs Avenue shows 29,900 against 613. 99 of 20,901 small-street pieces show more than 10,000. Do not trust drive-up coffee or car wash scores there.
- Freeways still carry about 1.24 times the Caltrans figure.
- The busiest hours are too flat: 7.4% of the day in the afternoon peak against 8.9% counted.
- Counts are from 2010 to 2020. Trip rates are from 2016, before remote work grew.
- Waits, road capacity, hours and trip lengths are assumed or set to match regional totals.

**Next step, not done:** let small streets slow down more when they fill (now capped at 3 times). It needs a full run and a fresh test.

## Foot traffic also changed
Causes 3 and 4 move walkers too. Foot traffic is still **untested**. Distance walked in the core fell 3% on weekdays and 10% on Saturdays; elsewhere it rose 10% and 6%. Core streets, weekday / Saturday:

Jimboom Street -18% / -20%; J Street -9% / -14%; L Street -8% / -15%; 7th Street -1% / -13%; 4th Street -10% / -16%; 8th Street -2% / -12%; 3rd Street -13% / -19%; K Street -7% / -12%; I Street -6% / -13%; 10th Street -4% / -12%; 2nd Street -10% / -16%; 5th Street -6% / -15%; Capitol Mall -6% / -15%; 16th Street +1% / -8%; N Street +1% / -9%; 11th Street +3% / -7%; Capitol Avenue -2% / -13%; 9th Street -1% / -11%; 29th Street -6% / -9%; 12th Street -8% / -15%; 13th Street -1% / -7%; H Street -1% / -6%; 28th Street -3% / -5%; 6th Street -1% / -9%; R Street +3% / -5%; 17th Street +1% / -5%; P Street +7% / -1%; 15th Street -3% / -3%; 14th Street -2% / -6%; S Street +6% / -4%; 18th Street +11% / +1%; 20th Street -6% / -11%; Q Street +7% / +4%; O Street +11% / +10%; 19th Street +6% / +2%; G Street +6% / +21%; Front Street -13% / -14%; 24th Street +6% / +4%; 25th Street +12% / +6%; E Street +4% / +7%; 26th Street +11% / +9%; 27th Street +14% / +7%; 21st Street +11% / +4%; 23rd Street +9% / +1%; T Street +19% / +3%; F Street +21% / +23%; D Street +7% / -5%; V Street +18% / +8%; 22nd Street +12% / +11%; U Street +17% / +5%; W Street +21% / +14%. Quieter streets (under 100 walkers a day) are left out.

## Sources
- SACOG 2020 plan, Appendix E, tables 12 and 14: https://www.sacog.ca.gov/home/showpublisheddocument/1802/638376412208770000
- SACOG travel model guide, June 2020. Trip lengths: https://www.sacog.ca.gov/home/showpublisheddocument/1628/638355571214330000. Vans and trucks: https://www.sacog.ca.gov/home/showpublisheddocument/1540/638355536825770000. Region's edge: https://www.sacog.ca.gov/home/showpublisheddocument/1542/638355537193300000
- Caltrans traffic volumes, read December 31, 2026 (`data/caltrans_counts.json`; the service does not state the year)
- City of Sacramento traffic counts, 2010 to 2020 (`scripts/car_counts.py`)
