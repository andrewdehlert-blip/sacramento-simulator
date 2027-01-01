"""Blend simulated cars with real counts, street piece by street piece.

Every count says how far the simulation is off at one spot. That error is carried along the same street and, more weakly, to
streets nearby, and fades with distance (a Gaussian process on the logarithm of counted over simulated cars). Far from any
count the simulation stands alone, corrected by kind of road.
Counts: the City's since 2010 (car_counts.py) and federal highway records for 2025 (data/counts/hpms.json), which cover most
main streets but are partly estimates themselves and may rest on some of the same City counts.
"""
import json
import pathlib
import re

import numpy as np
from scipy.linalg import cho_factor, cho_solve
from scipy.spatial import cKDTree

import car_counts as cc

HPMS = pathlib.Path("data/counts/hpms.json")
FLOOR = 60.0  # vehicles a day: keeps streets the simulation leaves empty in play
GROUP = np.array([0, 0, 1, 2, 3, 4, 4, 4, 5] + [6] * 4)  # freeway, main, secondary, connector, local, ramp, path
# found by leaving out neighborhoods in turn, among places not kept for the test
PAR = dict(along=2500.0, near=800.0, s_along=.6, s_near=.4, noise_city=.25, noise_hpms=.45, clash=2.0)


def both_ways(mid, head, name, one, flow):
    """Cars at the whole cross-section: a one-way piece adds its twin going the other way on the same street, if there is one within 45 m."""
    t, out = cKDTree(mid), flow.copy()
    idx = np.flatnonzero((one != 0) & (name > 0))
    for i, near in zip(idx, t.query_ball_point(mid[idx], 45)):
        k = [j for j in near if one[j] != 0 and name[j] == name[i] and head[j] @ head[i] < -.7]
        if k:
            out[i] += flow[min(k, key=lambda j: np.hypot(*(mid[j] - mid[i])))]
    return out


def base(sim, grp, core, coef=None, y=None, w=None):
    """A plain line through the counts: by kind of road, core or not, and the simulated cars."""
    x = np.log(sim + FLOOR)
    X = np.column_stack([np.eye(6)[np.minimum(grp, 5)], core, x - 8, (x - 8) * (grp >= 3)])
    if coef is not None:
        return X @ coef
    r = np.diag([.05] * 6 + [1, .05, .5])
    at = np.r_[np.full(6, 8.0), 0, .8, 0]
    W = X * w[:, None]
    return np.linalg.solve(W.T @ X + r, W.T @ y + r @ at)


def kernel(a, na, b, nb, p):
    d = np.hypot(a[:, None, 0] - b[None, :, 0], a[:, None, 1] - b[None, :, 1])
    return p["s_along"] ** 2 * np.exp(-d / p["along"]) * ((na[:, None] == nb[None]) & (na[:, None] > 0)) + p["s_near"] ** 2 * np.exp(-d / p["near"])


class Fit:
    """Learns from the City's counts. Gives vehicles a day and how unsure that is (one standard error, in logarithms)."""

    def __init__(self, xy, name, grp, core, sim, count, noise, p=PAR):
        y, w = np.log(count + FLOOR), 1 / (noise ** 2 + p["s_along"] ** 2)
        self.coef = base(sim, grp, core, y=y, w=w)
        self.xy, self.name, self.p = xy, name, p
        self.c = cho_factor(kernel(xy, name, xy, name, p) + np.diag(noise ** 2))
        self.a = cho_solve(self.c, y - base(sim, grp, core, self.coef))

    def __call__(self, xy, name, grp, core, sim):
        out, sd = np.empty(len(xy)), np.empty(len(xy))
        for s in range(0, len(xy), 4000):
            q = slice(s, s + 4000)
            k = kernel(xy[q], name[q], self.xy, self.name, self.p)
            out[q] = base(sim[q], grp[q], core[q], self.coef) + k @ self.a
            sd[q] = np.sqrt(np.maximum(self.p["s_along"] ** 2 + self.p["s_near"] ** 2 - (k * cho_solve(self.c, k.T).T).sum(1), .01))
        return out, sd


def blend(out, sd, record, p=PAR):
    """Where a highway record exists (not nan), lean on it or on the City's counts nearby, whichever is surer."""
    a = 1 / sd ** 2
    off = np.abs(np.log(np.where(np.isfinite(record), record, 1) + FLOOR) - out) / np.sqrt(sd ** 2 + p["noise_hpms"] ** 2)
    b = np.where(np.isfinite(record) & (off < p["clash"]), 1 / p["noise_hpms"] ** 2, 0)  # some records are plainly wrong, such as 872 cars on 16th Street
    y = (a * out + b * np.log(np.where(np.isfinite(record), record, 1) + FLOOR)) / (a + b)
    return np.maximum(np.exp(y) - FLOOR, 0)


def hpms_points(mid, head, name, names, grp, total, weekday, to_m):
    """Each highway record at the middle of the street pieces it runs along. Names must match on city streets; freeways go by place and direction."""
    got = {}
    t = cKDTree(mid)
    keys = np.array([str(cc.key(n)) if n else "" for n in names])
    for route, cls, way, aadt, lines in json.loads(HPMS.read_text())["rows"]:
        kind, part = route.split("_")[0], route.split("_")
        if kind == "RAMP" or not aadt:
            continue
        own = str(cc.key(part[2])) if kind == "SAC" and len(part) > 3 else None
        for ln in lines:
            p = to_m([q[0] for q in ln], [q[1] for q in ln])
            for a, b in zip(p, p[1:]):
                L = np.hypot(*(b - a))
                if L < 1:
                    continue
                h = (b - a) / L
                for j in t.query_ball_point((a + b) / 2, L / 2 + 25):
                    d = mid[j] - a
                    if abs(d[0] * h[1] - d[1] * h[0]) > (25 if own else 20) or not -5 < d @ h < L + 5 or abs(head[j] @ h) < .85:
                        continue
                    if own and (keys[name[j]] != own or grp[j] in (0, 5, 6)) or not own and grp[j] not in ((0,) if cls <= 2 else (1, 2)):
                        continue
                    got.setdefault(int(j), []).append((aadt, way))
    j = np.array(sorted(got))
    return j, np.array([np.median([v[0] for v in got[i]]) for i in j]) * weekday
