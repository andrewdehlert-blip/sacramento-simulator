# Run log

Each Monday run adds a line here. The every-other-Monday test is listed so tests rotate and none repeats.

## Tests

| Date | Test | Result | Changes the shortlist? |
| --- | --- | --- | --- |
| 2026-12-31 (practice run) | Hide one neighborhood: do simulated cars rank streets like the city's counts when Downtown and Midtown are judged alone? `scripts/test_car_ranks_by_area.py`, counts from 2010 on, streets matched by name. | Downtown: rank correlation 0.76 over 30 street stretches. Midtown: 0.85 over 36. Both: 0.81 over 66 (the earlier 0.89 over 44 streets used another matching). Simulated cars are about 46% of counted cars Downtown and 34% in Midtown (measured, this test). So the ranking holds in each part, but the shortfall in totals is bigger in Midtown. | No shortlist exists yet. |

Next test ideas, not yet run: a business type in a neighborhood not tried; budget against luxury coffee on one street; rent up 15%; a new competitor next door. These need the scoring, which waits on the owner's OK of the first draft.

## Runs

| Date | GitHub refresh | Spaces | City business data | Notes |
| --- | --- | --- | --- | --- |
| 2026-12-31 (practice run) | No scheduled run yet (first due 2027-01-04). Started run of 2026-12-31 22:07 UTC succeeded. | 61 checked, 61 still listed, none changed. No new-space search: the list was built from the same sites today. | Register last edited 2026-12-31. First run, so this is the starting record (`data/checks/businesses-2026-12-31.json`). | Rollback: git history for the page data and spaces list; dated files in `data/checks/`. The downloaded inputs keep only the latest copy. |
