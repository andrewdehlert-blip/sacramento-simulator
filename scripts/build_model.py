"""Build data/site from data/clean. The file formats are in docs/DATA_FORMAT.md.

    python scripts/build_model.py [--clean data/clean] [--site data/site]

Same input gives the same output, apart from the `generated` time in meta.json.
Race and ethnicity are never read or used.
"""
import argparse
import datetime as dt
import json
import os
import pathlib

import numpy as np

SEED = 20261229
FOLDS = 5
BOOTSTRAPS = 1000
W0 = 0.5            # weight of going elsewhere (shared formula)
SAME_CELL_KM = 0.12  # distance inside one cell (shared formula)
MIN_COMMERCIAL = 0.02
# Fewer mapped outlets than this: no score. Raised from 3 after the first real data, where types with
# 1 to 5 mapped outlets (pharmacy, clinic, dentist...) had the biggest gaps only because the list is thin.
MIN_OUTLETS = 6
MIN_TEST = 10        # fewer testable outlets than this: no result for the type
MAX_TRIPS = 2500

# key: label, beta_km, share of a worker's demand spent near work, visits per household per year
# (used only when there is no spending series), pull on visitors, job sectors of the trade itself.
# All of these are assumed.
TYPES = {
    "grocery": ("Grocery", 1.5, .10, 100, 5.0, ("CNS07",)),
    "convenience": ("Convenience store", 0.5, .30, 50, 2.0, ("CNS07",)),
    "pharmacy": ("Pharmacy", 1.2, .20, 15, 1.5, ("CNS07",)),
    "restaurant": ("Restaurant", 1.2, .30, 75, 2.0, ("CNS18",)),
    "fast_food": ("Quick-serve food", 0.8, .40, 100, 2.5, ("CNS18",)),
    "cafe": ("Cafe", 0.6, .45, 60, 2.0, ("CNS18",)),
    "bar": ("Bar or pub", 1.0, .20, 20, 1.5, ("CNS18",)),
    "bakery": ("Bakery", 0.9, .30, 15, 1.0, ("CNS05", "CNS07", "CNS18")),
    "gym": ("Gym", 1.5, .30, 40, 1.5, ("CNS17",)),
    "hair_beauty": ("Hair and beauty", 1.2, .20, 14, 0.5, ("CNS07", "CNS19")),
    "laundry": ("Laundry", 0.9, .15, 12, 0.5, ("CNS19",)),
    "clothing": ("Clothing and shoes", 2.5, .15, 15, 1.5, ("CNS07",)),
    "hardware": ("Hardware", 2.5, .10, 8, 2.0, ("CNS07",)),
    "childcare": ("Childcare", 1.5, .20, 25, 0.5, ("CNS15", "CNS16")),
    "clinic": ("Doctor or clinic", 2.5, .15, 8, 0.7, ("CNS16",)),
    "dentist": ("Dentist", 2.5, .25, 3, 0.4, ("CNS16",)),
    "bank": ("Bank", 1.2, .35, 15, 1.0, ("CNS10",)),
    "pet": ("Pet store or vet", 2.0, .05, 8, 0.7, ("CNS07", "CNS12")),
    "bookstore": ("Bookstore", 3.0, .20, 3, 0.7, ("CNS07",)),
    "bike": ("Bike shop", 3.0, .15, 1, 0.4, ("CNS07",)),
}
KEYS = list(TYPES)
# Rough number of outlets we would expect per 10,000 residents (assumed, order of magnitude only).
# Used only to flag thin data: a type is thin if fewer than half of these are listed.
EXPECTED = dict(zip(KEYS, [2, 4, 1.3, 10, 7, 2, 1.5, .5, 1, 8, 1, 3, .5, 2.5, 6, 4, 2, 1, .2, .2]))
SECTORS = [f"CNS{i:02d}" for i in range(1, 21)]
# hours at work, share of jobs filled on site on a weekday, and on a weekend day (all assumed)
_OFFICE = (8.5, .60, .05)
_GOODS = (8.5, .85, .15)
WORK = dict(zip(SECTORS, [
    (8.5, .80, .20), (8.5, .80, .20), (8.5, .80, .20), _GOODS, _GOODS, _GOODS,
    (7.0, .65, .60), (9.0, .75, .40), _OFFICE, _OFFICE, _OFFICE, _OFFICE, _OFFICE,
    (8.0, .70, .25), (7.5, .80, .05), (9.0, .70, .35), (6.5, .55, .60),
    (6.5, .60, .65), (7.5, .70, .30), (8.5, .60, .08)]))
TRAVEL_H = 0.5  # one-way trip; the traveller is counted where the trip began
# share of the people at home who are out on a visit, by hour (assumed)
OUT_WEEKDAY = np.array([.01, .005, .003, .003, .005, .01, .03, .05, .08, .11, .14, .16,
                        .17, .16, .15, .16, .18, .20, .19, .15, .10, .07, .04, .02])
OUT_WEEKEND = np.array([.02, .01, .005, .003, .003, .01, .02, .04, .08, .14, .20, .24,
                        .26, .26, .25, .24, .23, .22, .21, .17, .13, .09, .06, .03])
# share of the people at work who are out on a visit, by hour (assumed)
OUT_WORKERS = np.array([0.] * 11 + [.08, .20, .10] + [0.] * 10)
VISIT_BETA_KM, LUNCH_BETA_KM = 2.0, 0.5
OUTSIDE_VISITS = .15   # share of residents' visits that leave the area; as many come in
VISIT_HOURS = 1.5
VISITOR_SPEND_DAYS = .5  # an outside visitor's spending per visit, in days of average spending
TRANSIT_BOOST = .25


# ---------- reading ----------
def _read(folder, name, default=None):
    p = pathlib.Path(folder) / name
    if not p.exists():
        if default is None:
            raise FileNotFoundError(f"{p} is missing. Run fetch_data.py first.")
        return default
    return json.loads(p.read_text(encoding="utf-8"))


def _num(rows, key):
    return np.array([float(r.get(key) or 0) for r in rows])


def distances(lat, lon):
    """Straight-line km between cell centres."""
    la, lo = np.radians(lat), np.radians(lon)
    h = np.sin((la[:, None] - la) / 2) ** 2 + np.cos(la)[:, None] * np.cos(la) * np.sin((lo[:, None] - lo) / 2) ** 2
    d = 2 * 6371.0088 * np.arcsin(np.sqrt(np.clip(h, 0, 1)))
    np.fill_diagonal(d, SAME_CELL_KM)
    return d


def load(folder):
    cells = _read(folder, "cells.json")
    n = len(cells)
    idx = {c["id"]: i for i, c in enumerate(cells)}
    d = {"cells": cells, "n": n, "idx": idx, "folder": str(folder)}
    for k in ("lat", "lon", "pop", "households", "jobs"):
        d[k] = _num(cells, k)
    d["in_area"] = np.array([bool(c["in_area"]) for c in cells])
    d["commercial"] = np.array([np.nan if c.get("commercial_share") is None else c["commercial_share"] for c in cells], float)
    d["income"] = np.array([np.nan if c.get("median_income") is None else c["median_income"] for c in cells], float)
    d["sector"] = np.array([[float((c.get("jobs_sector") or {}).get(s) or 0) for s in SECTORS] for c in cells])
    d["transit"] = np.array([sum(c.get("transit_departures") or [0]) for c in cells], float)
    d["dist"] = distances(d["lat"], d["lon"])

    # commuters: flow[home][work]; row n and column n are "outside the cells list"
    flow = np.zeros((n + 1, n + 1))
    pairs = _read(folder, "commute.json")
    if pairs:
        h = [idx.get(p[0], n) for p in pairs]
        w = [idx.get(p[1], n) for p in pairs]
        np.add.at(flow, (h, w), [float(p[2]) for p in pairs])
    flow[n, n] = 0
    # jobs with no known home are filled from outside
    short = np.maximum(d["jobs"] - flow[:, :n].sum(0), 0)
    flow[n, :n] += short
    d["jobs_without_home"] = float(short.sum())
    d["flow"] = flow

    dep = _read(folder, "depart_time.json")
    s = np.array(dep["hours"], float)
    d["depart"], d["depart_meta"] = s / s.sum(), dep
    d["spending"] = _read(folder, "spending.json", {})
    d["outlets"] = [b for b in _read(folder, "businesses.json") if b["type"] in TYPES and b["cell"] in idx]
    d["o_cell"] = np.array([idx[b["cell"]] for b in d["outlets"]], int)
    d["o_type"] = np.array([KEYS.index(b["type"]) for b in d["outlets"]], int)
    d["spaces"] = _read(folder, "spaces.json", [])
    d["sources"] = _read(folder, "sources.json", [])
    d["fixture"] = bool(_read(folder, "fixture.json", {"fixture": False})["fixture"])
    return d


def only(d, keep):
    """The same data with only some of the outlets."""
    return {**d, "outlets": [b for b, k in zip(d["outlets"], keep) if k],
            "o_cell": d["o_cell"][keep], "o_type": d["o_type"][keep]}


def thin_data(d, counts):
    """Types for which many existing businesses are probably missing from the sources."""
    people = d["pop"].sum() / 10000
    return {t: bool(counts[k].sum() < max(MIN_OUTLETS, EXPECTED[t] * people / 2)) for k, t in enumerate(KEYS)}


def count_outlets(d, keep=None):
    """Outlets per type and cell. `keep` is a true/false list: only these are seen."""
    c = np.zeros((len(KEYS), d["n"]))
    k = slice(None) if keep is None else keep
    np.add.at(c, (d["o_type"][k], d["o_cell"][k]), 1)
    return c


# ---------- presence ----------
def at_work_curve(depart, hours):
    """Share of a day's workers who are at work in each hour; wraps past midnight."""
    fine = 4
    dep = np.repeat(depart, fine) / fine
    out = np.zeros(24 * fine)
    start, length = int(TRAVEL_H * fine), int(round((hours + TRAVEL_H) * fine))
    for k in range(length):  # until they reach home, they count at work
        out += np.roll(dep, start + k)
    return out.reshape(24, fine).mean(1)


def workers(d, day):
    """Commuters on this kind of day and the hourly share of them at work, by workplace."""
    n = d["n"]
    col = 1 if day == "weekday" else 2
    curves = np.array([at_work_curve(d["depart"], WORK[s][0]) for s in SECTORS])
    onsite = np.array([WORK[s][col] for s in SECTORS])
    sec = np.vstack([d["sector"], d["sector"].sum(0)])  # outside: the area's mix
    if not sec[n].sum():
        sec[n] = 1
    sec = np.where(sec.sum(1, keepdims=True) > 0, sec, sec[n])
    sec = sec / sec.sum(1, keepdims=True)
    rate = sec @ onsite
    curve = (sec * onsite) @ curves / rate[:, None]
    f = d["flow"] * rate
    # a cell cannot send out more workers than 90% of its people; the rest come from outside
    sent = f[:n].sum(1)
    cap = np.where(sent > 0, np.minimum(1, .9 * d["pop"] / np.where(sent > 0, sent, 1)), 1)
    moved = (f[:n] * (1 - cap[:, None])).sum(0)
    f[:n] *= cap[:, None]
    f[n, :n] += moved[:n]
    return f, curve, float(moved[:n].sum())


def attraction(d, counts):
    """How strongly each cell pulls visitors."""
    pull = np.array([TYPES[t][4] for t in KEYS])
    busy = d["transit"] / max(np.percentile(d["transit"], 90), 1)
    a = pull @ counts + .5 * np.nan_to_num(d["commercial"])
    a = a * (1 + TRANSIT_BOOST * np.minimum(busy, 1))
    return a if a.sum() > 0 else np.ones(d["n"])


def choice(d, a, beta):
    """Chance that a visit from each cell goes to each cell."""
    p = np.exp(-d["dist"] / beta) * a
    s = p.sum(1, keepdims=True)
    return np.where(s > 0, p / np.where(s > 0, s, 1), a / a.sum())


def presence(d, counts, day):
    n = d["n"]
    f, curve, moved = workers(d, day)
    work = (f[:, :n].sum(0)[:, None] * curve[:n]).T
    home = d["pop"] - (f[:n] @ curve).T
    share = OUT_WEEKDAY if day == "weekday" else OUT_WEEKEND
    a = attraction(d, counts)
    go = home * share[:, None]
    lunch = work * OUT_WORKERS[:, None]
    from_out = OUTSIDE_VISITS * go.sum(1)
    visit = (1 - OUTSIDE_VISITS) * go @ choice(d, a, VISIT_BETA_KM) \
        + lunch @ choice(d, a, LUNCH_BETA_KM) + from_out[:, None] * (a / a.sum())
    return {"home": home - go, "work": work - lunch, "visit": visit, "flow": f, "curve": curve,
            "go": go, "from_out": from_out, "moved": moved}


# ---------- demand ----------
def spend_per_household(d, t):
    """Yearly demand of one household in each cell, and its unit."""
    if t in d["spending"]:
        pts = sorted(d["spending"][t]["by_income"])
        inc = d["income"].copy()
        ok = ~np.isnan(inc)
        hh = d["households"]
        mid = np.average(inc[ok], weights=hh[ok] + 1e-9) if ok.any() else np.median([p[0] for p in pts])
        inc[~ok] = mid
        return np.interp(inc, [p[0] for p in pts], [p[1] for p in pts]), "dollars_per_year"
    return np.full(d["n"], float(TYPES[t][3])), "visits_per_year"


def visitor_days(d, counts):
    """Outside visitors per year in each cell. Depends only on the outlets passed in."""
    a = attraction(d, counts)
    per_day = {}
    for day, share in (("weekday", OUT_WEEKDAY), ("weekend", OUT_WEEKEND)):
        f, curve, _ = workers(d, day)
        home = d["pop"] - (f[:d["n"]] @ curve).T
        per_day[day] = OUTSIDE_VISITS * (home * share[:, None]).sum() / VISIT_HOURS
    return (per_day["weekday"] * 261 + per_day["weekend"] * 104) * a / a.sum()


def demand(d, visitors, parts=False):
    """Yearly demand by type and cell. A worker's near-work share is moved from the
    home cell to the work cell, never added twice."""
    n, out, info = d["n"], {}, {}
    f = d["flow"].copy()
    sent = f[:n].sum(1)
    f[:n] *= np.where(sent > 0, np.minimum(1, .9 * d["pop"] / np.where(sent > 0, sent, 1)), 1)[:, None]
    sec = d["sector"]
    tot = np.where(sec.sum(1) > 0, sec.sum(1), 1)
    for t in KEYS:
        _, _, near_work, _, _, own = TYPES[t]
        per_hh, unit = spend_per_household(d, t)
        total = d["households"] * per_hh
        each = np.where(d["pop"] > 0, total / np.where(d["pop"] > 0, d["pop"], 1), 0)
        avg = total.sum() / max(d["pop"].sum(), 1)
        # workers of the trade itself are not counted as its customers. This also keeps
        # a hidden shop's own staff out of the holdout test.
        others = np.append(1 - sec[:, [SECTORS.index(s) for s in own]].sum(1) / tot, 1.0)
        g = f * others * near_work
        moved_out = each * g[:n].sum(1)
        at_work = each @ g[:n, :n] + avg * g[n, :n]
        vis = visitors * avg / 365 * VISITOR_SPEND_DAYS
        out[t] = np.round(total - moved_out + at_work + vis, 1)
        info[t] = {"unit": unit, "residents": total, "moved_out": moved_out, "at_work": at_work, "visitors": vis,
                   "left_area": each * g[:n, n], "from_outside": avg * g[n, :n]}
    return (out, info) if parts else out


# ---------- gaps ----------
def gap(D, C, K):
    """Shared formula. D demand and C outlets per cell; K = exp(-km / beta)."""
    W = K @ C
    unmet = D * W0 / (W0 + W)
    new = (D[:, None] * K / (W0 + W[:, None] + K)).sum(0)
    draw = (D / (W0 + W)) @ K  # yearly draw of one existing outlet in each cell
    return unmet, new, draw


def score(D, C, K):
    """0-100. Square root of (share of nearby demand not well served) x (new draw set
    against the typical existing outlet: equal draws give 0.5)."""
    unmet, new, draw = gap(D, C, K)
    if C.sum() < MIN_OUTLETS or D.sum() <= 0:
        return np.full(len(D), np.nan), unmet, new, None
    typical = float(np.median(np.repeat(draw, C.astype(int))))
    reach = D @ K
    share = np.where(reach > 0, (unmet @ K) / np.where(reach > 0, reach, 1), np.nan)
    r = new / max(typical, 1e-9)
    return 100 * np.sqrt(share * r / (1 + r)), unmet, new, typical


def open_cells(d):
    return d["in_area"] & (np.nan_to_num(d["commercial"]) >= MIN_COMMERCIAL)


def all_scores(d, counts, dem):
    res = {}
    for k, t in enumerate(KEYS):
        res[t] = score(dem[t], counts[k], np.exp(-d["dist"] / TYPES[t][1]))
    return res


# ---------- validation ----------
def place_rank(values, weights, at):
    """Chance that each place in `at` beats a random place drawn with `weights`; ties half."""
    order = np.argsort(values, kind="stable")
    v, w = values[order], np.append(0, np.cumsum(weights[order]))
    lo, hi = np.searchsorted(v, values[at], "left"), np.searchsorted(v, values[at], "right")
    return (w[lo] + w[hi]) / 2 / w[-1]


def boot(ranks, cells, rng):
    """Mean rank (= AUC) with a 95% interval; outlets in one cell are redrawn together."""
    _, g = np.unique(cells, return_inverse=True)
    s, c = np.bincount(g, ranks), np.bincount(g)
    pick = rng.integers(0, len(s), (BOOTSTRAPS, len(s)))
    lo, hi = np.percentile(s[pick].sum(1) / c[pick].sum(1), [2.5, 97.5])
    return {"auc": round(float(ranks.mean()), 3), "ci_low": round(float(lo), 3),
            "ci_high": round(float(hi), 3), "n": int(len(ranks))}


def fold_of(d):
    """Fold number of each outlet, spread evenly within each type."""
    rng = np.random.default_rng(SEED)
    fold = np.zeros(len(d["outlets"]), int)
    for k in range(len(KEYS)):
        at = np.flatnonzero(d["o_type"] == k)
        fold[rng.permutation(at)] = np.arange(len(at)) % FOLDS
    return fold


def holdout_scores(d, visible):
    """Rebuild everything from the visible outlets only."""
    counts = count_outlets(d, visible)
    dem = demand(d, visitor_days(d, counts))
    near = counts.sum(0) @ np.exp(-d["dist"] / .5)  # baseline: visible businesses nearby
    return {t: s[0] for t, s in all_scores(d, counts, dem).items()}, near


def validate(d):
    """Test on every listed business. If some come from the City register, also say what
    the same test gives with OpenStreetMap alone."""
    v = holdout(d)
    osm = np.array([b.get("source", "osm") != "city_register" for b in d["outlets"]], bool)
    if len(osm) and osm.any() and not osm.all():
        o, a = holdout(only(d, osm)), v["overall"]
        if o["overall"]["auc"] is not None and a["auc"] is not None:
            x = o["overall"]
            v["limits"].insert(1, f"This test uses OpenStreetMap and the City register together. With OpenStreetMap alone the score got "
                                  f"{x['auc']:.2f} ({x['ci_low']:.2f} to {x['ci_high']:.2f}, {x['n']} businesses), and counting "
                                  f"nearby businesses got {o['baseline']['auc']:.2f}.")
    return v


def holdout(d):
    ok = open_cells(d)
    fold = fold_of(d)
    hits = []  # type, cell, model rank, density rank, commercial-share rank
    outside = int((~d["in_area"][d["o_cell"]]).sum())
    skipped = 0
    w_all = np.where(ok, np.nan_to_num(d["commercial"]), 0)
    for f in range(FOLDS):
        hidden = fold == f
        if not hidden.any() or not ok.any():
            continue
        scores, near = holdout_scores(d, ~hidden)
        for k, t in enumerate(KEYS):
            at = d["o_cell"][hidden & (d["o_type"] == k)]
            at = at[d["in_area"][at]]
            use = ok & ~np.isnan(scores[t])
            keep = at[use[at]]
            skipped += len(at) - len(keep)
            if not len(keep):
                continue
            w = np.where(use, w_all, 0)
            # cells that cannot be drawn have weight 0, so their values do not matter
            hits.append(np.column_stack([np.full(len(keep), k), keep] + [
                place_rank(np.where(use, v, -1), w, keep) for v in (scores[t], near, np.nan_to_num(d["commercial"]))]))
    out = {"folds": FOLDS, "seed": SEED,
           "method": "The gap score measures demand that is not well served. It does not measure where businesses tend to open. "
                     "We split the listed businesses into 5 groups. Each time we hid one group, rebuilt the scores "
                     "without it, and checked how often a hidden business's cell scored above a random commercial spot "
                     "in the same area. 0.5 is a coin toss and 1 is perfect. The range is a 95% interval."}
    empty = {"auc": None, "ci_low": None, "ci_high": None, "n": 0}
    limits = ["Shops tend to open near other shops, but a gap score goes down where there is already competition. "
              "So a low result here does not prove the gaps are wrong, and a high one does not prove a new business would succeed.",
              "The test cannot show sales, rent, profit or whether a business would survive.",
              "The list of existing businesses is not complete.",
              "Hidden businesses may already have shaped zoning, transit and homes nearby."]
    if not hits:
        return out | {"overall": empty, "baseline": {"name": "Number of businesses nearby", "auc": None},
                      "by_type": {}, "limits": ["Too few businesses to test."] + limits}
    h = np.vstack(hits)
    rng = np.random.default_rng(SEED)
    out["overall"] = boot(h[:, 2], h[:, 1], rng)
    out["baseline"] = {"name": "Number of businesses nearby", "auc": round(float(h[:, 3].mean()), 3)}
    out["by_type"] = {}
    for k, t in enumerate(KEYS):
        x = h[h[:, 0] == k]
        if len(x) >= MIN_TEST:
            out["by_type"][t] = boot(x[:, 2], x[:, 1], rng)
    o, b = out["overall"], out["baseline"]["auc"]
    if o["ci_high"] < .5:
        head = f"The score did worse than a coin toss at finding real businesses ({o['auc']:.2f})."
    elif o["ci_low"] <= .5:
        head = f"The score did no better than a coin toss at finding real businesses ({o['auc']:.2f})."
    else:
        head = f"The score found real businesses more often than a coin toss ({o['auc']:.2f})."
    head += (f" Counting nearby businesses did {'better' if b > o['auc'] else 'no better'} ({b:.2f}). "
             f"The share of commercial land alone got {h[:, 4].mean():.2f}.")
    if skipped:
        limits.append(f"{skipped} businesses in the area could not be tested, because their cell has almost no commercial "
                      "zoning or too few businesses of their type are listed.")
    if outside:
        limits.append(f"{outside} businesses just outside the area count as competition but were not tested.")
    few = [TYPES[t][0] for t in KEYS if t not in out["by_type"]]
    if few:
        limits.append("Too few to test on their own: " + ", ".join(few) + ".")
    out["limits"] = [head] + limits
    return out


# ---------- output ----------
def r1(a):
    return np.round(np.asarray(a, float), 1).tolist()


def nulls(a, digits=1):
    return [None if not np.isfinite(x) else round(float(x), digits) for x in a]


def flows(d, wd):
    n = d["n"]
    f = wd["flow"][:n, :n].copy()
    np.fill_diagonal(f, 0)
    a = attraction(d, count_outlets(d))
    v = (wd["go"].sum(0) / VISIT_HOURS * (1 - OUTSIDE_VISITS))[:, None] * choice(d, a, VISIT_BETA_KM)
    np.fill_diagonal(v, 0)

    def top(m, k):
        at = np.argsort(-m, axis=None, kind="stable")[:k]
        i, j = np.unravel_index(at, m.shape)
        return [(int(x), int(y), round(float(m[x, y]), 1)) for x, y in zip(i, j) if m[x, y] >= .05]

    c, vis = top(f, 900), top(v, MAX_TRIPS - 1800)
    trips = [[i, j, p, "commute_out", "commute_out"] for i, j, p in c] + \
            [[j, i, p, "commute_home", "commute_home"] for i, j, p in c] + \
            [[i, j, p, "visit", "visit"] for i, j, p in vis]
    # hour of leaving work: departure + travel + the average time at work
    sec = d["sector"].sum(0)
    sec = sec / sec.sum() if sec.sum() else np.full(20, .05)
    back = np.zeros(96)
    for s, share in zip(SECTORS, sec):
        back += share * np.roll(np.repeat(d["depart"], 4) / 4, int(round((TRAVEL_H + WORK[s][0]) * 4)))
    prof = {"commute_out": d["depart"], "commute_home": back.reshape(24, 4).sum(1),
            "visit": wd["go"].sum(1) / max(wd["go"].sum(), 1e-9)}
    seen_c = sum(x[2] for x in c) / max(f.sum(), 1e-9)
    seen_v = sum(x[2] for x in vis) / max(v.sum(), 1e-9)
    return {"trips": trips, "profiles": {k: [round(float(x), 5) for x in p] for k, p in prof.items()},
            "note": f"Estimated weekday trips between cells. Only the largest are shown: {seen_c:.0%} of commutes and "
                    f"{seen_v:.0%} of visits inside the area. Trips to and from places outside are not drawn."}


def money(x, unit):
    if unit == "visits_per_year":
        return f"{float(f'{x:.2g}'):,.0f} visits a year"
    return f"${x / 1e6:.1f} million a year" if x >= 1e6 else f"${float(f'{x:.2g}'):,.0f} a year"


def match_spaces(d, scores, counts, info, fits=None):
    """Best types for each space. If allowed types are unknown, all types are ranked, but only
    in cells with commercial zoning, and the space is marked as not checked.
    `fits` is given only if location fit beat its baseline; then gap and fit set the order together."""
    out = []
    thin, zoned = thin_data(d, counts), open_cells(d)
    near = {t: counts[k] @ (d["dist"] <= 1.0) for k, t in enumerate(KEYS)}
    for s in d["spaces"]:
        j = d["idx"].get(s.get("cell"))
        best = []
        checked = s.get("allowed_types") is not None
        if j is not None and (checked or zoned[j]):
            for t in s["allowed_types"] if checked else KEYS:
                if t in TYPES and np.isfinite(scores[t][0][j]):
                    sc = float(scores[t][0][j])
                    x = 50.0  # no location fit for this type here: count it as average
                    if fits and t in fits and np.isfinite(fits[t][j]):
                        x = float(fits[t][j])
                    best.append((np.sqrt(sc * x) if fits else sc, sc, t))
        rows = []
        for _, sc, t in sorted(best, key=lambda x: (-x[0], x[2]))[:5]:
            c = int(near[t][j])
            seen = "none is listed" if c == 0 else "1 is listed" if c == 1 else f"{c} are listed"
            new = float(scores[t][2][j])
            rows.append({"type": t, "score": round(sc, 1), "new_outlet": round(new, 1),
                         "why": f"{TYPES[t][0]}: {seen} within 1 km. A new one could draw about "
                                f"{money(new, info[t]['unit'])} (estimate)."
                                + (" Some existing ones may be missing from our list." if thin[t] else "")
                                + (" Check that the lot is still empty." if s.get("kind") == "vacant_lot" else "")})
        out.append({**s, "cell_index": j, "zoning_checked": checked, "best": rows})
    return out


def assumptions(d):
    A = [
        ("A business loses pull with distance. The distance scale for each type is our judgement, not fitted.",
         "0.5 to 3 km", "assumed"),
        ("Weight of going elsewhere, shopping online or going without", W0, "assumed"),
        ("Score: the square root of two parts multiplied, from 0 to 100. One is the share of nearby demand not well "
         "served. The other compares a new outlet's draw with a typical existing one.", "0 to 100", "assumed"),
        ("Smallest share of commercial zoning for a cell to get a score", MIN_COMMERCIAL, "assumed"),
        ("Fewest listed businesses of a type needed to give a score", MIN_OUTLETS, "assumed"),
        ("A type has thin data if fewer than half the businesses we would expect for the number of residents are listed. "
         "The expected numbers are rough.", f"{min(EXPECTED.values())} to {max(EXPECTED.values())} per 10,000 residents", "assumed"),
        ("National household spending is applied to local homes by median income.", "US average by income", "estimated"),
        ("Cells with no published income use the average of the other cells.", "average", "assumed"),
        ("Types with no spending figures use a visits-per-household rate.", "1 to 100 visits a year", "assumed"),
        ("Share of a worker's spending made near work. It is moved from home, not added.", "5% to 45% by type", "assumed"),
        ("Staff of the same trade are not counted as its daytime customers.", "excluded", "assumed"),
        ("Hours at work by job sector", "6.5 to 9 hours", "assumed"),
        ("Share of jobs filled on site on a weekday, by sector, after days off and home working", "55% to 85%", "assumed"),
        ("Share of jobs filled on site on a weekend day, by sector", "5% to 65%", "assumed"),
        ("Location fit: settings of the model of where businesses open. Income is not used.", "see docs/DATA_FORMAT.md", "assumed"),
        ("One-way commute time. Travellers are counted where the trip began.", "30 minutes", "assumed"),
        ("People commuting in from outside leave home at the same hours as Sacramento residents.", "same hours", "assumed"),
        ("Most people at home who are out on a visit in any hour", f"{OUT_WEEKDAY.max():.0%} weekday, {OUT_WEEKEND.max():.0%} weekend", "assumed"),
        ("Most people at work who are out on a visit (noon)", "20%", "assumed"),
        ("Visits go to cells with more businesses, commercial land and transit. The distance scale is 2 km from home and 0.5 km from work.",
         "2 km, 0.5 km", "assumed"),
        ("Share of residents' visits that leave the area. As many visitors come in.", f"{OUTSIDE_VISITS:.0%}", "assumed"),
        ("Length of a visit", "1.5 hours", "assumed"),
        ("An outside visitor's spending on one visit", "half a day of average spending", "assumed"),
        ("Weekends: the same commuters, with weekend job shares, home departure times and visit hours", "no weekend counts exist", "assumed"),
        ("School and college students are not moved to school. They count as at home or on visits.", "not modelled", "assumed"),
        ("A cell sends at most 90% of its people to work. Any extra workers are counted as coming from outside.", "90%", "assumed"),
    ]
    return [{"text": a, "value": v, "status": s} for a, v, s in A]


def build(d):
    import location_fit  # it uses this module, so it is loaded here
    n = d["n"]
    counts = count_outlets(d)
    wd, we = presence(d, counts, "weekday"), presence(d, counts, "weekend")
    dem, info = demand(d, visitor_days(d, counts), parts=True)
    scores = all_scores(d, counts, dem)
    ok = open_cells(d)
    cells = d["cells"]
    fits, fit_test = location_fit.run(d)
    parts = {k: np.round(wd[k], 1) for k in ("home", "work", "visit")}
    wparts = {k: np.round(we[k], 1) for k in ("home", "work", "visit")}

    types, thin = {}, thin_data(d, counts)
    for k, t in enumerate(KEYS):
        label, beta = TYPES[t][0], TYPES[t][1]
        c = int(counts[k].sum())
        if t in d["spending"]:
            s = d["spending"][t]
            note = f"Demand: national household spending by income ({s['source']}, {s['year']}), applied to local homes."
            if s.get("note"):
                note += " " + s["note"]
            status = "estimated"
        else:
            note, status = f"Demand: we assume {TYPES[t][3]} visits per household per year.", "assumed"
        note += f" The {beta} km distance scale is assumed."
        if c < MIN_OUTLETS:
            note += f" Only {c} listed. That is too few to trust, so there is no score."
        elif thin[t]:
            note += f" Only {c} listed, less than half of what we would expect. A gap may be missing data."
        types[t] = {"label": label, "beta_km": beta, "status": status, "note": note, "demand_unit": info[t]["unit"],
                    "thin_data": thin[t]}

    a = d["in_area"]
    lat, lon = d["lat"], d["lon"]
    f = wd["flow"]
    num = lambda key: [None if c.get(key) is None else c[key] for c in cells]
    site = {
        "cells.json": {"ids": num("id"), "lat": num("lat"), "lon": num("lon"), "in_area": a.tolist(),
                       "neighborhood": num("neighborhood"), "pop": num("pop"), "jobs": num("jobs"),
                       "median_income": num("median_income"), "commercial_share": num("commercial_share")},
        "presence.json": {"weekday": r1(sum(parts.values())), "weekend": r1(sum(wparts.values())),
                          "parts": {"weekday": {k: r1(v) for k, v in parts.items()}},
                          "status": "estimated", "weekend_status": "assumed"},
        "flows.json": flows(d, wd),
        "demand.json": {t: r1(dem[t]) for t in KEYS},
        "outlets.json": [[int(i), b["lat"], b["lon"], b["type"], b["name"]] for i, b in zip(d["o_cell"], d["outlets"])],
        "gaps.json": {t: {"score": nulls(np.where(ok, scores[t][0], np.nan)), "unmet": r1(scores[t][1]),
                          "new_outlet": r1(scores[t][2]),
                          "fit": nulls(fits[t]) if t in fits else [None] * n} for t in KEYS},
        "spaces.json": match_spaces(d, scores, counts, info, fits if fit_test["beats_baseline"] else None),
        "validation.json": validate(d) | {"location_fit": fit_test},
    }
    site["meta.json"] = {
        "generated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "area": os.environ.get("SIM_AREA") or ("city" if a.all() else "core"),
        "center": [round(float(lon[a].mean()), 5), round(float(lat[a].mean()), 5)] if a.any() else [-121.4944, 38.5816],
        "types": types, "sources": d["sources"], "assumptions": assumptions(d),
        "counts": {
            "cells": n, "cells_in_area": int(a.sum()), "cells_with_scores": int(ok.sum()),
            "people": round(float(d["pop"][a].sum())), "jobs": round(float(d["jobs"][a].sum())),
            "businesses": int(a[d["o_cell"]].sum()), "spaces": len(d["spaces"]),
            "weekday_commuters_from_outside": round(float(f[n, :n].sum())),
            "weekday_commuters_to_outside": round(float(f[:n, n].sum())),
            "jobs_with_unknown_home": round(d["jobs_without_home"]),
            "businesses_by_type": {t: int(counts[k].sum()) for k, t in enumerate(KEYS)}},
        "fixture": d["fixture"]}
    return site


def write(site, folder):
    folder = pathlib.Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for name, obj in site.items():
        text = json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        (folder / name).write_text(text + "\n", encoding="utf-8", newline="\n")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--clean", default="data/clean")
    p.add_argument("--site", default="data/site")
    a = p.parse_args()
    site = build(load(a.clean))
    write(site, a.site)
    m, v = site["meta.json"], site["validation.json"]
    print(json.dumps({"counts": m["counts"], "fixture": m["fixture"], "overall": v["overall"], "baseline": v["baseline"]}))


if __name__ == "__main__":
    import sys
    sys.modules["build_model"] = sys.modules["__main__"]  # one copy, shared with location_fit
    main()
