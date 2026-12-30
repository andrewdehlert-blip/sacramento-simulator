"""Write MADE-UP clean data, so that the model can be tested without real data.

    python scripts/make_test_data.py some/folder

Never writes inside data/. The page shows a TEST DATA banner for its results.
"""
import json
import math
import pathlib
import random
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from build_model import KEYS, SECTORS  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
ZONES = ["C-2", "C-3", "RMX", None]


def make(folder, seed=1):
    folder = pathlib.Path(folder).resolve()
    data = (HERE.parent / "data").resolve()
    if folder == data or data in folder.parents:
        raise SystemExit("Test data must not go into data/.")
    folder.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    # real H3 ids around Downtown; every figure below is made up
    base = json.loads((HERE / "test_cells.json").read_text())
    lat0, lon0 = 38.5790, -121.4930
    cells = []
    for cid, lat, lon in base:
        km = math.hypot((lat - lat0) * 111.2, (lon - lon0) * 86.9)
        core = math.exp(-km / 1.0)
        homes = max(0, round(rng.gauss(90, 45) * (1 - .6 * core)))
        jobs = round(rng.expovariate(1) * 60 + 6000 * core * rng.random())
        weights = [rng.random() * (8 if s == "CNS20" and km < 1.5 else 1) for s in SECTORS]
        sector = {s: round(jobs * w / sum(weights)) for s, w in zip(SECTORS, weights)}
        jobs = sum(sector.values())
        pop = round(homes * 2.3)
        dep = round(40 * core + rng.random() * 6)
        cells.append({"id": cid, "lat": lat, "lon": lon, "in_area": km < 3, "neighborhood": f"Test area {int(km)}",
                      "pop": pop, "households": homes, "median_income": None if rng.random() < .05 else round(rng.uniform(30000, 140000)),
                      "no_car_households": round(homes * .12), "jobs": jobs, "jobs_sector": sector,
                      "resident_workers": round(pop * .45),
                      "transit_departures": [0] * 5 + [dep] * 18 + [0],
                      "commercial_share": round(min(1, max(0, rng.gauss(.1 + .6 * core, .2))), 3)})
    ids = [c["id"] for c in cells]
    pairs = {}
    for c in cells:
        for _ in range(12):  # residents of the cells
            w = "OUT" if rng.random() < .45 else rng.choices(ids, [x["jobs"] for x in cells])[0]
            pairs[c["id"], w] = pairs.get((c["id"], w), 0) + c["resident_workers"] / 12
    filled = {}
    for (_, w), j in pairs.items():
        filled[w] = filled.get(w, 0) + j
    for c in cells:
        extra = c["jobs"] - filled.get(c["id"], 0)
        if extra > 0:
            pairs["OUT", c["id"]] = extra
    businesses = []
    for k in range(700):
        c = rng.choices(cells, [x["commercial_share"] ** 2 + .001 for x in cells])[0]
        t = rng.choices(KEYS, [6, 6, 3, 20, 14, 8, 6, 2, 3, 8, 3, 5, 2, 2, 3, 3, 3, 2, 1, .4])[0]
        businesses.append({"id": f"test/{k}", "name": f"Test {t} {k}", "type": t, "lat": c["lat"], "lon": c["lon"],
                           "cell": c["id"], "date": "2026-01-01"})
    spaces = []
    for k in range(40):
        c = rng.choices(cells, [x["commercial_share"] for x in cells])[0]
        lot = k % 2
        spaces.append({"id": f"test-space/{k}", "kind": "vacant_lot" if lot else "vacant_unit", "lat": c["lat"], "lon": c["lon"],
                       "cell": c["id"], "address": None, "zone": rng.choice(ZONES), "size_sqft": None, "size_status": "unknown",
                       "rent": None, "condition": None, "source": "Made up", "date": "2026-01-01", "evidence": "Made up for testing",
                       "allowed_types": None if k % 7 == 0 else sorted(rng.sample(KEYS, 12))})
    hours = [1, 1, 1, 2, 4, 9, 15, 20, 15, 8, 4, 3, 3, 2, 3, 3, 2, 1, 1, 1, .5, .5, .5, .5]
    incomes = [16000, 42000, 72000, 118000, 260000]
    spending = {t: {"by_income": [[i, round(b * m)] for i, m in zip(incomes, (.55, .75, 1, 1.35, 2.1))], "year": 2025,
                    "status": "estimated", "source": "Made up", "note": "Made up for testing."}
                for t, b in {"grocery": 6000, "restaurant": 1700, "fast_food": 1400, "clothing": 1500, "pharmacy": 600}.items()}
    d = .03
    outline = [[lon0 - d, lat0 - d], [lon0 + d, lat0 - d], [lon0 + d, lat0 + d], [lon0 - d, lat0 + d], [lon0 - d, lat0 - d]]
    files = {
        "cells": cells, "commute": [[h, w, round(j, 2)] for (h, w), j in pairs.items()],
        "depart_time": {"hours": [h / sum(hours) for h in hours], "status": "assumed", "source": "Made up", "date": "2026"},
        "businesses": businesses, "spaces": spaces, "spending": spending,
        "sources": [{"name": "Test data", "what": "Made-up numbers", "url": None, "date": "2026-01-01", "rows": len(cells),
                     "status": "assumed", "licence": None}],
        "fixture": {"fixture": True}}
    for name, obj in files.items():
        (folder / f"{name}.json").write_text(json.dumps(obj, separators=(",", ":"), allow_nan=False), encoding="utf-8")
    (folder / "area.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"name": "Test area"}, "geometry": {"type": "Polygon", "coordinates": [outline]}}]}), encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    make(sys.argv[1])
    print("Made-up test data written to", sys.argv[1])
