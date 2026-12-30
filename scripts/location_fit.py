"""Location fit: where do businesses of each type really open?

Separate from the gap score, which measures demand that is not well served.
The analysis was fixed in docs/DATA_FORMAT.md before it was run on real data.
Income, race and ethnicity are not used.
"""
import numpy as np

import build_model as m

OUTER, INNER = 5, 4
PENALTIES = (.01, .1, 1.0, 10.0, 100.0)  # chosen on the inner folds only
OWN_MODEL = 30    # this many outlets or more: the type gets its own model
SOME_MODEL = 10   # this many up to OWN_MODEL: one model shared by all types; fewer: none
NEAR_KM = 0.7     # reach of the "nearby" features, and the gap kept between training and test cells
SMALL_AREA = 500  # cells; a smaller area is split into 1 km blocks instead of 2 km


def features(d, k):
    """One row per cell, for type number k. Own-type outlets and own-trade jobs are left out,
    so nothing here depends on the businesses we try to find."""
    own = m.TYPES[m.KEYS[k]][5]
    use = np.array([s not in own for s in m.SECTORS])
    curves = np.array([m.at_work_curve(d["depart"], m.WORK[s][0]) for s in m.SECTORS])
    onsite = np.array([m.WORK[s][1] for s in m.SECTORS])
    staff = (d["sector"] * onsite * use) @ curves  # cell x hour
    mean_curve = onsite @ curves / len(onsite)
    leave = np.minimum(d["resident_workers"], .9 * d["pop"])
    people = d["pop"][:, None] - leave[:, None] * mean_curve + staff
    jobs = d["sector"] @ use
    others = np.delete(m.count_outlets(d), k, axis=0).sum(0)
    near = d["dist"] <= NEAR_KM
    cols = [people[:, 0:5].mean(1), people[:, 10:15].mean(1), people[:, 17:21].mean(1), jobs, near @ jobs,
            d["pop"], near @ d["pop"], d["transit"], near @ d["transit"], others, near @ others]
    return np.column_stack([np.log1p(np.maximum(c, 0)) for c in cols] + [np.nan_to_num(d["commercial"])])


def split_blocks(d, use, n, seed):
    """Fold per cell. Whole blocks of land go to one fold. Cells not in `use` get -1."""
    fold = np.full(d["n"], -1)
    ids = np.unique(d["block"][use])
    order = np.random.default_rng(seed).permutation(len(ids)) % n
    fold[use] = order[np.searchsorted(ids, d["block"][use])]
    return fold


def blocks(d):
    km = 2.0 if d["in_area"].sum() > SMALL_AREA else 1.0
    y = np.floor((d["lat"] - d["lat"].min()) * 111.2 / km).astype(int)
    x = np.floor((d["lon"] - d["lon"].min()) * 111.32 * np.cos(np.radians(d["lat"].mean())) / km).astype(int)
    return y * 10000 + x


def away_from(d, train, test):
    """Training cells farther than NEAR_KM from every test cell."""
    if not test.any():
        return train
    return train & (d["dist"][:, test].min(1) > NEAR_KM)


def logistic(X, y, w, penalty):
    """Ridge logistic regression by Newton's method; the intercept is not penalised."""
    A = np.column_stack([np.ones(len(X)), X])
    P = np.eye(A.shape[1]) * penalty
    P[0, 0] = 1e-6
    b = np.zeros(A.shape[1])
    for _ in range(30):
        p = 1 / (1 + np.exp(-np.clip(A @ b, -30, 30)))
        step = np.linalg.solve((A * (w * np.maximum(p * (1 - p), 1e-6))[:, None]).T @ A + P, A.T @ (w * (y - p)) - P @ b)
        b += np.clip(step, -3, 3)
        if np.abs(step).max() < 1e-7:
            break
    return b


def fit(d, F, counts, types, cells, penalty):
    """Outlets against random commercial land, in the given cells. Each type and each
    side has the same total weight."""
    at = np.flatnonzero(cells)
    X, y, w = [], [], []
    for k in types:
        c, z = counts[k][at], np.nan_to_num(d["commercial"])[at]
        if c.sum() == 0:
            continue
        has = c > 0
        X += [F[k][at[has]], F[k][at]]
        y += [np.ones(has.sum()), np.zeros(len(at))]
        size = min(c.sum(), 200)
        w += [c[has] / c.sum() * size, z / z.sum() * size]
    if not X:
        return None
    X, y, w = np.vstack(X), np.concatenate(y), np.concatenate(w)
    mu, sd = X.mean(0), X.std(0)
    sd[sd == 0] = 1
    return logistic((X - mu) / sd, y, w, penalty), mu, sd


def predict(model, X):
    b, mu, sd = model
    return b[0] + (X - mu) / sd @ b[1:]


def ranks(d, values, counts_k, cells):
    """Rank of each outlet's cell against random commercial spots in the same cells."""
    at = np.repeat(np.arange(d["n"]), np.where(cells, counts_k, 0).astype(int))
    w = np.where(cells, np.nan_to_num(d["commercial"]), 0)
    return (m.place_rank(np.where(cells, values, -1e9), w, at), at) if len(at) and w.sum() else (np.zeros(0), at)


def choose(d, F, counts, types, train, seed):
    """Penalty with the best inner-fold result. Sees training cells only."""
    inner = split_blocks(d, train, INNER, seed)
    best, pick = -1, 1.0
    for pen in PENALTIES:
        got = []
        for f in range(INNER):
            test = inner == f
            mod = fit(d, F, counts, types, away_from(d, train & ~test, test), pen)
            if mod is not None:
                got += [ranks(d, predict(mod, F[k]), counts[k], test)[0].mean() for k in types if counts[k][test].sum()]
        if got and np.mean(got) > best + 1e-9:
            best, pick = np.mean(got), pen
    return pick


def interval(values, group, seed=m.SEED):
    """Mean with a 95% interval; whole blocks of land are redrawn."""
    _, g = np.unique(group, return_inverse=True)
    s, c = np.bincount(g, values), np.bincount(g)
    pick = np.random.default_rng(seed).integers(0, len(s), (m.BOOTSTRAPS, len(s)))
    lo, hi = np.percentile(s[pick].sum(1) / c[pick].sum(1), [2.5, 97.5])
    return round(float(values.mean()), 3), round(float(lo), 3), round(float(hi), 3)


def run(d):
    """Returns (fit per type or None, the validation block)."""
    d = {**d, "block": blocks(d), "resident_workers": m._num(d["cells"], "resident_workers")}
    counts = m.count_outlets(d)
    land = np.nan_to_num(d["commercial"]) >= m.MIN_COMMERCIAL  # all may train; only in-area cells are tested
    ok = m.open_cells(d)
    n_type = (counts * ok).sum(1)
    own = [k for k in range(len(m.KEYS)) if n_type[k] >= OWN_MODEL]
    shared = [k for k in range(len(m.KEYS)) if SOME_MODEL <= n_type[k] < OWN_MODEL]
    F = [features(d, k) for k in range(len(m.KEYS))]
    groups = [([k], [k]) for k in own] + ([(own + shared, shared)] if shared else [])  # (trained on, used for)

    outer = split_blocks(d, land, OUTER, m.SEED)
    rows = []
    for f in range(OUTER):
        test = (outer == f) & ok
        train = away_from(d, land & (outer != f), test)
        for on, used in groups:
            if not sum(counts[k][test].sum() for k in used):
                continue
            pen = choose(d, F, counts, on, train, m.SEED + 1 + f)
            mod = fit(d, F, counts, on, train, pen)
            if mod is None:
                continue
            for k in used:
                r, at = ranks(d, predict(mod, F[k]), counts[k], test)
                if len(r):
                    others = np.delete(counts, k, axis=0).sum(0)
                    dens = ranks(d, np.exp(-d["dist"] / .5) @ others, counts[k], test)[0]
                    comm = ranks(d, np.nan_to_num(d["commercial"]), counts[k], test)[0]
                    rows.append(np.column_stack([np.full(len(r), k), d["block"][at], r, dens, comm]))

    val = {"method": "A separate test of location fit: a simple model of where businesses of each type really are. It uses people "
                     "present, homes, jobs, transit, commercial zoning and other kinds of business nearby. It does not use income. "
                     "We split the area into blocks of land and predicted each block from the others, with a gap in between.",
           "folds": OUTER, "seed": m.SEED, "overall": {"auc": None, "ci_low": None, "ci_high": None, "n": 0},
           "baseline": {"name": "Number of other businesses nearby", "auc": None}, "by_type": {}, "differences": [],
           "beats_baseline": False, "limits": []}
    if not rows:
        val["limits"] = ["Too few businesses to test."]
        return {}, val
    h = np.vstack(rows)

    def block(x):
        a, lo, hi = interval(x[:, 2], x[:, 1])
        return {"auc": a, "ci_low": lo, "ci_high": hi, "n": len(x)}
    val["overall"] = block(h)
    val["baseline"]["auc"] = round(float(h[:, 3].mean()), 3)
    for name, base in (("A coin toss", .5), ("Share of commercial land", h[:, 4]), (val["baseline"]["name"], h[:, 3])):
        a, lo, hi = interval(h[:, 2] - base, h[:, 1])
        val["differences"].append({"against": name, "diff": a, "ci_low": lo, "ci_high": hi})
    val["beats_baseline"] = val["differences"][-1]["ci_low"] > 0
    for k in own + shared:
        x = h[h[:, 0] == k]
        if len(x) >= m.MIN_TEST:
            val["by_type"][m.KEYS[k]] = block(x)
    z = val["differences"][-1]
    val["limits"] = [
        ("Location fit found real businesses better than counting other businesses nearby" if val["beats_baseline"]
         else "Location fit did not clearly beat counting other businesses nearby")
        + f" ({val['overall']['auc']:.2f} against {val['baseline']['auc']:.2f}; difference {z['diff']:+.3f}, "
          f"95% interval {z['ci_low']:+.3f} to {z['ci_high']:+.3f}).",
        "It shows where businesses tend to be, not whether a new one would do well.",
        "It copies past choices, so areas that were passed over before can score low."]
    if shared:
        val["limits"].append("Few businesses, so these share one model: " + ", ".join(m.TYPES[m.KEYS[k]][0] for k in shared) + ".")
    none = [m.TYPES[t][0] for k, t in enumerate(m.KEYS) if k not in own + shared]
    if none:
        val["limits"].append("Too few businesses for location fit: " + ", ".join(none) + ".")

    # published values: refit on everything; 80 means better than 80% of the area's commercial land
    out = {}
    for on, used in groups:
        mod = fit(d, F, counts, on, land, choose(d, F, counts, on, land, m.SEED))
        for k in used:
            v = predict(mod, F[k])
            r = m.place_rank(np.where(ok, v, -1e9), np.where(ok, np.nan_to_num(d["commercial"]), 0), np.arange(d["n"]))
            out[m.KEYS[k]] = np.where(ok, 100 * r, np.nan)
    return out, val
