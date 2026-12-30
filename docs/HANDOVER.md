# Handover, 29 December 2026

The live page (`main`) still says "Coming soon". Nothing has been merged. Read `CLAUDE.md` and `docs/DATA_FORMAT.md` first.

## The owner's rules
- GitHub Actions downloads the data and runs the model. Don't download from the data sites in a chat session, and don't ask to be allowed to.
- Bureau of Labor Statistics figures come from the official API, not `www.bls.gov`.
- If you can't save to this project, stop and say how to give access.
- The owner asked for the work to be split across parallel agents.

## Branches
- `claude/source-tests`: source tests, `results.md`, the shared data format, this note.
- `claude/data`: `scripts/fetch_data.py`, "Refresh data" workflow, `data/clean`.
- `claude/model`: `scripts/build_model.py`, tests, "Build Model" workflow.
- `claude/page`: the map page. Its agent finished and tested it locally at `1b14f64`.

The data and model agents may have been stopped partway. Look at each branch's newest commits and runs before assuming anything is done.

## Asked for, to be confirmed
Data:
1. Check that OpenStreetMap ways, relations and healthcare tags aren't being missed; add active City register businesses with a `source` field, without personal names.
2. Count transit on an ordinary weekday, not 31 December.
3. Describe lots as listed in the City's Vacant Lot Program; use a real case date or none; drop lots clearly in use. Every case says "Open", so that proves nothing.
4. Fill `allowed_types` only from the City's published rules, cited.
5. Run the whole city after core (Downtown and Midtown) passes.

Model:
1. Suggestions marked `zoning_checked: false`, and `thin_data` warnings.
2. "Location fit": one planned analysis with nested, location-blocked cross-validation. Don't rerun it until it looks good.

## Main finding so far
On core data, the gap score does no better than guessing at finding hidden real businesses: AUC 0.492 (0.444 to 0.545, n = 349),
against 0.659 for counting nearby businesses. As reported by the page agent; confirm it from `validation.json`. It must be stated on the page, whatever location fit shows.

## Left to do
1. Finish and check the data and model lists above.
2. Page: show location fit if it is there (`gaps.json` `fit`, `validation.json` `location_fit`). Not yet handled.
3. Combine the four branches, run it all on GitHub, and check that a data refresh leads to a model build.
4. Test the combined page with real citywide data, on desktop and at phone width.
5. Get the owner's go-ahead to merge into `main`, then check the live page.
