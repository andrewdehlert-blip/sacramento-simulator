"""Write made-up data/site files, only for testing the page.

    pip install h3 numpy
    python tests/make_site_fixture.py data/fixture            # Downtown + Midtown size
    python tests/make_site_fixture.py data/fixture-city --size city

Then serve the repo and open  index.html?data=data/fixture
Every number is invented and meta.fixture is true. Never commit the output.
"""
import argparse, json, math, pathlib, random

import h3
import numpy as np

TYPES = {  # key: label, beta_km, unit, yearly demand per person, outlets per 1000 people+jobs
    "grocery": ("Grocery", 1.1, "dollars_per_year", 2400, .25), "convenience": ("Convenience store", .5, "dollars_per_year", 310, .5),
    "pharmacy": ("Pharmacy", 1.0, "dollars_per_year", 420, .15), "restaurant": ("Restaurant", .9, "dollars_per_year", 1500, 2.4),
    "fast_food": ("Quick-serve food", .7, "dollars_per_year", 900, 1.1), "cafe": ("Cafe", .5, "dollars_per_year", 260, .9),
    "bar": ("Bar or pub", 1.0, "dollars_per_year", 210, .7), "bakery": ("Bakery", .8, "dollars_per_year", 95, .15),
    "gym": ("Gym", 1.0, "visits_per_year", 22, .25), "hair_beauty": ("Hair and beauty", 1.0, "dollars_per_year", 330, .8),
    "laundry": ("Laundry", .8, "dollars_per_year", 60, .2), "clothing": ("Clothing and shoes", 1.6, "dollars_per_year", 780, .5),
    "hardware": ("Hardware", 1.8, "dollars_per_year", 190, .06), "childcare": ("Childcare", 1.1, "visits_per_year", 9, .15),
    "clinic": ("Doctor or clinic", 1.6, "visits_per_year", 3, .4), "dentist": ("Dentist", 1.6, "visits_per_year", 1.4, .35),
    "bank": ("Bank", 1.0, "visits_per_year", 11, .25), "pet": ("Pet store or vet", 1.5, "dollars_per_year", 240, .12),
    "bookstore": ("Bookstore", 1.8, "dollars_per_year", 45, .08), "bike": ("Bike shop", 2.0, "dollars_per_year", 30, .08)}
HOODS = {"Downtown": (38.5795, -121.4935), "Old Sacramento": (38.5835, -121.5045), "Midtown": (38.5735, -121.4765),
         "Southside Park": (38.5685, -121.4960), "Mansion Flats": (38.5868, -121.4870), "Boulevard Park": (38.5825, -121.4735),
         "Richmond Grove": (38.5645, -121.4865), "New Era Park": (38.5815, -121.4640), "Newton Booth": (38.5620, -121.4760)}
CITY = {"Land Park": (38.5400, -121.5000), "Oak Park": (38.5480, -121.4600), "East Sacramento": (38.5700, -121.4400),
        "Natomas": (38.6450, -121.5050), "Del Paso Heights": (38.6320, -121.4400), "Pocket": (38.4850, -121.5300),
        "Meadowview": (38.4750, -121.4850), "Tahoe Park": (38.5480, -121.4350), "Arden": (38.6000, -121.4250),
        "Curtis Park": (38.5480, -121.4830), "Valley Hi": (38.4550, -121.4400), "River Gardens": (38.6300, -121.4800)}
CENTER = (38.5760, -121.4850)


def km(a, b, c, d):
    p = np.radians
    x = np.sin(p(c - a) / 2) ** 2 + np.cos(p(a)) * np.cos(p(c)) * np.sin(p(d - b) / 2) ** 2
    return 2 * 6371.0088 * np.arcsin(np.sqrt(x))


def norm(v):
    s = sum(v)
    return [round(x / s, 5) for x in v]


def bump(h, at, width):
    d = min(abs(h - at), 24 - abs(h - at))
    return math.exp(-(d / width) ** 2)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out")
    ap.add_argument("--size", choices=["core", "city"], default="core")
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    rnd = random.Random(a.seed)
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    def dump(name, obj):
        (out / name).write_text(json.dumps(obj, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")

    rings = 31 if a.size == "city" else 13
    ids = sorted(h3.grid_disk(h3.latlng_to_cell(*CENTER, 9), rings))
    pos = [h3.cell_to_latlng(c) for c in ids]
    lat, lon = np.array([p[0] for p in pos]), np.array([p[1] for p in pos])
    n = len(ids)
    hoods = {**HOODS, **(CITY if a.size == "city" else {})}
    dc = km(lat, lon, *CENTER)
    if a.size == "core":
        in_area = (lat > 38.558) & (lat < 38.592) & (lon > -121.508) & (lon < -121.458)
    else:
        in_area = dc < 0.92 * dc.max()
    names = list(hoods)
    near = np.array([km(lat, lon, *hoods[h]) for h in names]).argmin(axis=0)
    hood = [names[k] if in_area[i] else None for i, k in enumerate(near)]
    noise = np.array([rnd.lognormvariate(0, .6) for _ in range(n)])
    jobs = np.round(5200 * np.exp(-(km(lat, lon, 38.5785, -121.4950) / .75) ** 2) * noise + 60 * noise)
    pop = np.round((350 + 700 * np.exp(-(km(lat, lon, 38.5735, -121.4765) / 1.3) ** 2)) * noise[::-1])
    income = np.round(np.array([rnd.gauss(68000, 17000) for _ in range(n)]), -2).clip(22000)
    comm = np.clip(np.exp(-dc / 1.6) + np.array([rnd.uniform(-.2, .3) for _ in range(n)]), 0, 1).round(2)
    dump("cells.json", {"ids": ids, "lat": lat.round(5).tolist(), "lon": lon.round(5).tolist(), "in_area": in_area.tolist(),
                        "neighborhood": hood, "pop": pop.tolist(), "jobs": jobs.tolist(),
                        "median_income": [None if rnd.random() < .06 else v for v in income.tolist()], "commercial_share": comm.tolist()})

    home = [1 - .55 * bump(h, 13, 4.5) for h in range(24)]
    work = [.03 + .8 * bump(h, 12.5, 3.8) for h in range(24)]
    visit = [.5 * bump(h, 12.5, 1.6) + .7 * bump(h, 18.5, 2.4) + .15 * bump(h, 15, 4) for h in range(24)]
    r = lambda arr: arr.round(1).tolist()
    pull = jobs * .25 + pop * .2 + comm * 260
    parts = {"home": [r(pop * home[h]) for h in range(24)], "work": [r(jobs * work[h]) for h in range(24)],
             "visit": [r(pull * visit[h]) for h in range(24)]}
    wd = [r(np.array(parts["home"][h]) + parts["work"][h] + parts["visit"][h]) for h in range(24)]
    we = [r(pop * (1 - .3 * bump(h, 15, 4)) + jobs * work[h] * .2 + pull * 1.3 * bump(h, 15, 5)) for h in range(24)]
    dump("presence.json", {"weekday": wd, "weekend": we, "parts": {"weekday": parts}, "status": "estimated", "weekend_status": "assumed"})

    inside = [i for i in range(n) if in_area[i]]
    trips = []
    for _ in range(2600):
        kind = rnd.choice(["commute_out", "commute_home", "visit"])
        h_ = rnd.choices(range(n), weights=pop)[0]
        w_ = rnd.choices(inside, weights=(jobs if kind != "visit" else pull)[inside])[0]
        if h_ != w_:
            f, t = (w_, h_) if kind == "commute_home" else (h_, w_)
            trips.append([f, t, round(rnd.lognormvariate(3, .7), 1), kind, kind])
    trips.sort(key=lambda t: -t[2])
    dump("flows.json", {"trips": trips[:2500], "note": "Made-up trips for testing.", "profiles": {
        "commute_out": norm([bump(h, 8, 1.6) for h in range(24)]), "commute_home": norm([bump(h, 17, 1.9) for h in range(24)]), "visit": norm(visit)}})

    D_all, gaps, outlets, places = {}, {}, [], np.arange(n)
    dist = np.array([km(lat, lon, lat[j], lon[j]) for j in range(n)])
    np.fill_diagonal(dist, .12)
    people = float((pop + jobs)[in_area].sum())
    for t, (label, beta, unit, per, rate) in TYPES.items():
        D = (per * (pop + .22 * jobs) * (np.nan_to_num(income) / 68000) ** .4).round(1)
        k = max(1, round(rate * people / 1000 * rnd.uniform(.5, 1.1)))
        at = rnd.choices(range(n), weights=(comm + .03) * (jobs + pop + 50), k=k)
        for q, j in enumerate(at):
            nm = f"Test {label} {q + 1}"
            if t == "cafe" and q == 0:
                nm = '<img src=x onerror="window.__xss=1"> & "Sons" Cafe'
            if q % 17 == 5:
                nm = None
            outlets.append([j, round(lat[j] + rnd.uniform(-.0009, .0009), 5), round(lon[j] + rnd.uniform(-.0011, .0011), 5), t, nm])
        w = np.exp(-dist / beta)
        W = w[:, at].sum(axis=1)
        unmet = D * .5 / (.5 + W)
        new = np.array([(D * w[:, j] / (.5 + W + w[:, j])).sum() for j in range(n)])
        base = np.where(in_area & (comm > .08), new * (.4 + comm), np.nan)
        rank = np.full(n, np.nan)
        ok = ~np.isnan(base)
        rank[ok] = base[ok].argsort().argsort() / max(1, ok.sum() - 1) * 100
        gaps[t] = {"score": [None if math.isnan(v) else round(v) for v in rank.tolist()], "unmet": unmet.round(1).tolist(), "new_outlet": new.round(1).tolist()}
        D_all[t] = D.tolist()
    dump("demand.json", D_all)
    dump("outlets.json", outlets)
    dump("gaps.json", gaps)

    spaces = []
    pick = rnd.choices(inside, weights=(comm + .02)[inside], k=130 if a.size == "city" else 48)
    for q, j in enumerate(pick):
        lot = rnd.random() < .4
        allowed = None if rnd.random() < .12 else rnd.sample(list(TYPES), rnd.randint(4, 18))
        best = sorted((t for t in allowed or list(TYPES) if gaps[t]["score"][j] is not None), key=lambda t: -gaps[t]["score"][j])[:5]
        sized = rnd.random() < (.8 if lot else .25)
        spaces.append({"id": f"test-{q}", "kind": "vacant_lot" if lot else "vacant_unit", "lat": round(lat[j] + rnd.uniform(-.0008, .0008), 5),
                       "lon": round(lon[j] + rnd.uniform(-.001, .001), 5), "cell": ids[j], "cell_index": j,
                       "address": None if rnd.random() < .15 else f"{rnd.randint(100, 2900)} Test Street", "zone": rnd.choice(["C-2", "C-3", "RMX", None]),
                       "size_sqft": rnd.randint(8, 120) * 100 if sized else None, "size_status": "measured" if sized else None,
                       "rent": None, "condition": rnd.choice([None, None, None, "Boarded up"]), "source": "Made-up test record",
                       "date": None if rnd.random() < .2 else f"2026-{rnd.randint(1, 12):02d}-{rnd.randint(1, 28):02d}", "evidence": "Invented for testing", "allowed_types": allowed, "zoning_checked": allowed is not None,
                       "best": [{"type": t, "score": gaps[t]["score"][j], "new_outlet": gaps[t]["new_outlet"][j],
                                 "why": f"Few {TYPES[t][0].lower()} options within a short walk (test text)"} for t in best]})
    dump("spaces.json", spaces)
    dump("validation.json", {"method": "Test text: hide one fifth of the businesses, then see if the model scores their spots above random commercial spots.",
                             "folds": 5, "seed": 1, "overall": {"auc": .56, "ci_low": .49, "ci_high": .62, "n": 400},
                             "baseline": {"name": "Count of jobs nearby", "auc": .61},
                             "by_type": {t: {"auc": round(rnd.uniform(.4, .75), 2), "ci_low": .38, "ci_high": .78, "n": rnd.randint(3, 90)} for t in TYPES},
                             "limits": ["Made-up numbers.", "A real shop is not proof of a good location."]})
    dump("meta.json", {"generated": "2026-12-29T00:00:00Z", "area": a.size, "center": [CENTER[1], CENTER[0]], "fixture": True,
                       "types": {t: {"label": v[0], "beta_km": v[1], "status": "assumed" if v[2].startswith("visits") else "estimated",
                                     "note": "Made-up demand for testing.", "demand_unit": v[2], "thin_data": t in ("childcare", "dentist")} for t, v in TYPES.items()},
                       "sources": [{"name": "Made-up source", "what": "Nothing real", "url": "https://example.com/", "date": "2026-12-29", "rows": n, "status": "assumed", "licence": "none"},
                                   {"name": "Bad link test", "what": "Must not become a link", "url": "javascript:alert(1)", "date": None, "rows": None, "status": "measured", "licence": None}],
                       "assumptions": [{"text": "Going elsewhere, online or without always has the same pull", "value": .5, "status": "assumed"}],
                       "counts": {"cells": n, "businesses": len(outlets), "spaces": len(spaces)}})
    print(f"{n} cells ({int(in_area.sum())} in area), {len(outlets)} businesses, {len(spaces)} spaces -> {out}")


if __name__ == "__main__":
    main()
