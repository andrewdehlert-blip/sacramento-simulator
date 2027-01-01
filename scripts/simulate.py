"""Step 2. Create the people, give each a day, and move them along real streets.

Reads data/inputs/, writes data/model/ (full results) and data/site/ (what the page loads).
Race and ethnicity are never read. Everything here is an estimate; assumed figures are in data/settings.json.
"""
import collections
import json
import multiprocessing
import os
import pathlib
import re
from concurrent.futures import ProcessPoolExecutor

import numba as nb
import numpy as np
import shapely
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.spatial import cKDTree

import car_counts
import fit_cars
from common import log, write_json

IN, MODEL, SITE = (pathlib.Path("data") / x for x in ("inputs", "model", "site"))
MODEL.mkdir(parents=True, exist_ok=True)
SITE.mkdir(parents=True, exist_ok=True)
SET = json.loads(pathlib.Path("data/settings.json").read_text())
AREA = os.environ.get("SIM_AREA", "city")
rng = np.random.default_rng(SET["seed"])
DAYS = ("weekday", "saturday")
CPU = os.cpu_count() or 2
WALK_M_MIN = SET["walk_km_per_hour"] * 1000 / 60
KINDS = ("resident", "worker", "student", "visitor")
MODES = ("walk", "car", "transit", "bike")
WHY = ("home", "work", "school", "eat", "shop", "fun", "service", "leave")
LON0, LAT0 = -121.49, 38.575
KX, KY = 111320 * np.cos(np.radians(LAT0)), 110990.0


def m(lon, lat):
    return np.column_stack([(np.asarray(lon) - LON0) * KX, (np.asarray(lat) - LAT0) * KY])


def lonlat(p):
    return np.column_stack([p[:, 0] / KX + LON0, p[:, 1] / KY + LAT0])


# ================================================================ the area
A = json.loads((IN / "area.json").read_text())


def poly(rings):
    """City map rings: joined with even-odd, so holes stay holes."""
    g = shapely.Polygon()
    for r in rings:
        p = shapely.Polygon(m(*np.array(r).T))
        g = g.symmetric_difference(p if p.is_valid else p.buffer(0))
    return g


HOODS = {h["name"]: poly(h["rings"]) for h in A["hoods"]}
CITY = shapely.union_all([poly(r) for r in A["city"]])
if AREA == "core":
    missing = [n for n in SET["area_core"] if n not in HOODS]
    assert not missing, f"neighborhoods not found: {missing}"
    ZONE = shapely.union_all([HOODS[n] for n in SET["area_core"]]).buffer(25).buffer(-15)
else:
    ZONE = CITY
shapely.prepare(ZONE)
inside = lambda p: shapely.contains_xy(ZONE, p[:, 0], p[:, 1])
x0, y0, x1, y1 = ZONE.bounds

# ================================================================ streets
Z = np.load(IN / "net.npz")
NXY, ENDS, ATT, GPTR = m(*Z["xy"].T), Z["ends"], Z["attrs"], Z["gptr"]
GEO, NAMES = m(*Z["geo"].T), Z["names"]
_d = np.r_[0, np.hypot(*np.diff(GEO, axis=0).T)]
_d[GPTR[:-1]] = 0
_c = np.cumsum(_d)
ELEN = np.maximum(_c[GPTR[1:] - 1] - _c[GPTR[:-1]], 1.0)
CLS, ONE, MPH, FOOT = ATT[:, 0], ATT[:, 1], ATT[:, 2], ATT[:, 4]
KMH = np.array([100, 80, 48, 42, 38, 32, 28, 15, 45] + [10] * 4)[CLS].astype(float)
KMH = np.where((MPH > 0) & (CLS < 9), MPH * 1.609 * np.where(CLS < 2, .95, np.where(CLS <= 3, .8, .62)), KMH)


class Graph:
    """One travel network. `w` is what people minimise; `t` is minutes."""

    def __init__(self, use, t, oneway):
        e = np.flatnonzero(use)
        f, r = (e[ONE[e] >= 0], e[ONE[e] <= 0]) if oneway else (e, e)
        u, v, ed = np.r_[ENDS[f, 0], ENDS[r, 1]], np.r_[ENDS[f, 1], ENDS[r, 0]], np.r_[f, r]
        k = u != v
        u, v, ed = u[k], v[k], ed[k]
        n = len(NXY)
        g = csr_matrix((np.ones(len(u)), (u, v)), shape=(n, n))
        _, lab = connected_components(g, connection="strong")
        big = lab == np.bincount(lab).argmax()
        k = big[u] & big[v]
        u, v, ed = u[k], v[k], ed[k]
        self.nodes = np.unique(np.r_[u, v])
        ren = np.full(n, -1)
        ren[self.nodes] = np.arange(len(self.nodes))
        u, v = ren[u], ren[v]
        o = np.lexsort((t[ed], v, u))  # keep the quickest of parallel streets
        u, v, ed = u[o], v[o], ed[o]
        k = np.r_[True, (np.diff(u) != 0) | (np.diff(v) != 0)]
        self.u, self.v, self.e, self.n = u[k], v[k], ed[k], len(self.nodes)
        self.t = t[self.e]
        self.tree = cKDTree(NXY[self.nodes])
        self.busy = []

    def near(self, p):
        return self.tree.query(p)[1].astype(np.int64)

    def matrix(self, noise, back):
        """CSR parts. Noise makes different people prefer slightly different streets."""
        z = np.random.default_rng(noise + 7).normal(0, .16, len(ELEN))[self.e]
        t = self.busy[noise % len(self.busy)] if self.busy else self.t  # with other cars on the road
        w = t * np.exp(z)
        a, b = (self.v, self.u) if back else (self.u, self.v)
        o = np.lexsort((b, a))
        ptr = np.r_[0, np.cumsum(np.bincount(a, minlength=self.n))]
        return ptr.astype(np.int64), b[o].astype(np.int64), w[o], self.e[o].astype(np.int64), t[o]


box = shapely.box(x0 - 1800, y0 - 1800, x1 + 1800, y1 + 1800)
near_box = shapely.contains_xy(box, *NXY[ENDS[:, 0]].T) & shapely.contains_xy(box, *NXY[ENDS[:, 1]].T)
steps = np.where(CLS == 12, 1.25, 1.0)  # alleys and service roads are a little less inviting
WALK = Graph((FOOT == 1) & near_box, ELEN / WALK_M_MIN * steps, False)


def waits():
    """Minutes lost at junctions, by piece (assumed, in data/settings.json). Only where two different streets for cars meet: OpenStreetMap
    also cuts a street at every driveway and footpath, and nobody waits there. Half of each wait goes to the piece on either side."""
    e = np.flatnonzero((CLS >= 2) & (CLS <= 8))
    j, own = np.r_[ENDS[e, 0], ENDS[e, 1]], np.r_[e, e]
    name = np.where(ATT[own, 5] > 0, ATT[own, 5], -own - 1)
    out, w_ = np.zeros(len(CLS)), SET["junction_wait_minutes"]
    o = np.lexsort((CLS[own], j))
    j, own, name = j[o], own[o], name[o]
    cut_ = np.r_[0, np.flatnonzero(np.diff(j)) + 1, len(j)]
    size = np.repeat(np.diff(cut_), np.diff(cut_))
    first = np.repeat(cut_[:-1], np.diff(cut_))
    best = np.full(len(j), 99)  # the most important other street at the junction
    for step in range(8):
        q = first + step
        ok_ = (step < size) & (best == 99)
        q = np.minimum(q, len(j) - 1)
        ok_ &= name[q] != name
        best[ok_] = CLS[own[q[ok_]]]
    big, small = CLS[own] <= 4, best <= 4
    wait = np.where(best == 99, 0, np.where(big & small, w_["main_meets_main"], np.where(big, w_["main_passes_side_street"], np.where(small, w_["side_street_meets_main"], w_["side_meets_side"]))))
    np.add.at(out, own, wait / 2)
    return out


DRIVE = Graph(CLS <= 8, ELEN / (KMH * 1000 / 60) + waits(), True)
log("area", AREA, "walk junctions", WALK.n, "drive junctions", DRIVE.n)

# ================================================================ places
P = json.loads((IN / "places.json").read_text())
EAT = dict(restaurant=1, fast_food=1.3, cafe=.9, bar=.7, pub=.7, food_court=2, ice_cream=.5, biergarten=.7)
FUN = dict(cinema=5, theatre=4, nightclub=2, arts_centre=2, library=2.5, community_centre=1, bar=1.0, pub=1.0, casino=5, events_venue=2, music_venue=2)
SERVICE = dict(clinic=1.5, doctors=1, dentist=.8, bank=1, post_office=1.5, townhall=2, courthouse=4, hospital=6, veterinary=.6, childcare=.5, place_of_worship=.5, social_facility=.6, pharmacy=.5, car_rental=.4, fuel=1.2, car_wash=.8)
SHOPS = dict(supermarket=6, department_store=7, mall=8, wholesale=7, convenience=1.2, hairdresser=0, beauty=0, massage=0, laundry=0, dry_cleaning=0, tattoo=0, vacant=0, chemist=1.5, doityourself=3, bakery=.8, coffee=.8, clothes=.8)
pts, why, wt, pname = [], [], [], []
parks = []
for q in P:
    a, s, l, t = (q.get(k) for k in ("amenity", "shop", "leisure", "tourism"))
    if a == "parking":
        if q.get("access") in ("private", "no", "permit"):
            continue
        multi = q.get("parking") in ("multi-storey", "underground")
        cap = int(q["capacity"]) if str(q.get("capacity", "")).isdigit() else max(4, min(1200, q.get("m2", 300) / 30 * (4 if multi else 1)))
        parks.append((q["lon"], q["lat"], cap, multi))
        continue
    opts = []
    if a in EAT:
        opts.append(("eat", EAT[a]))
    if a in FUN:
        opts.append(("fun", FUN[a]))
    if a in SERVICE:
        opts.append(("service", SERVICE[a]))
    if s in ("hairdresser", "beauty", "massage", "laundry", "dry_cleaning", "tattoo"):
        opts.append(("service", .7))
    elif s and s != "vacant":
        opts.append(("shop", SHOPS.get(s, .6)))
    if a == "pharmacy":
        opts.append(("shop", 1.2))
    if l in ("fitness_centre", "sports_centre", "bowling_alley", "amusement_arcade", "dance", "escape_game"):
        opts.append(("fun", 1.3))
    if l == "park":
        opts.append(("fun", min(3, .6 + q.get("m2", 0) / 20000)))
    if l == "stadium":
        opts.append(("fun", 2))
    if t in ("museum", "gallery", "attraction", "zoo", "aquarium", "theme_park"):
        opts.append(("fun", dict(museum=4, zoo=6).get(t, 1.5)))
    for w, v in opts:
        if v > 0:
            pts.append((q["lon"], q["lat"]))
            why.append(w)
            wt.append(v)
            pname.append(q.get("name", ""))
PXY, PWHY, PWT = m(*np.array(pts).T), np.array(why), np.array(wt)
k = inside(PXY)
PXY, PWHY, PWT = PXY[k], PWHY[k], PWT[k]
PARK, PCAP, PMULTI = m(*np.array(parks)[:, :2].T), np.array(parks)[:, 2], np.array(parks)[:, 3] > 0
k = shapely.contains_xy(ZONE.buffer(200), *PARK.T)
PARK, PCAP, PMULTI = PARK[k], PCAP[k], PMULTI[k]
log("places in the area", dict(collections.Counter(PWHY)), "parking places", len(PARK), "spaces (estimated)", int(PCAP.sum()))

# ================================================================ Census
C = np.load(IN / "census.npz")
BLK, BID = C["block"], C["block_id"]
BXY = m(BLK[:, 0], BLK[:, 1])
BPOP = BLK[:, 2]
bg_ids = np.array(sorted(i for i in C["b01001_id"] if len(i) == 12))
bgpos = {g: i for i, g in enumerate(bg_ids)}
BBG = np.array([bgpos.get(b[:12], -1) for b in BID])


def acs(t):
    """Table by block group; block groups with no figure take their tract's, shared equally."""
    ids, v = C[t + "_id"], C[t]
    pos = {i: r for r, i in enumerate(ids)}
    out, used = np.zeros((len(bg_ids), v.shape[1])), 0
    per = collections.Counter(g[:11] for g in bg_ids)
    for i, g in enumerate(bg_ids):
        r = pos.get(g)
        if r is not None and np.isfinite(v[r]).all():
            out[i] = v[r]
        elif g[:11] in pos:
            out[i] = np.nan_to_num(v[pos[g[:11]]]) / per[g[:11]]
            used += 1
    if used:
        log(t, "tract figures used for", used, "of", len(bg_ids), "block groups")
    return out


AGE, INC, SIZE, CARS, EMP, HOW, WHEN, SCH = (acs(t) for t in "b01001 b19001 b11016 b25044 b23025 b08301 b08302 b14007".split())
POP = AGE[:, 0]
w = np.where(BPOP > 0, BPOP, 1e-6)
ok = BBG >= 0
BGXY = np.column_stack([np.bincount(BBG[ok], w[ok] * BXY[ok, i], len(bg_ids)) for i in (0, 1)]) / np.bincount(BBG[ok], w[ok], len(bg_ids))[:, None]
BIN = inside(BXY)  # block is in the area
main = np.flatnonzero((CLS[DRIVE.e] >= 2))
BGN = DRIVE.near(BGXY)
AGE23 = AGE[:, 3 - 1:25] + AGE[:, 27 - 1:49]  # men + women, 23 age groups
AGE_LO = np.array([0, 5, 10, 15, 18, 20, 21, 22, 25, 30, 35, 40, 45, 50, 55, 60, 62, 65, 67, 70, 75, 80, 85])
AGE_HI = np.r_[AGE_LO[1:], 96]
H_SIZE = np.column_stack([SIZE[:, 9], *[SIZE[:, 2 + i] + SIZE[:, 10 + i] for i in range(6)]])
INC16, CAR12 = INC[:, 1:17], np.column_stack([CARS[:, 2:8], CARS[:, 9:15]])  # owner 0..5+, renter 0..5+
INC_GROUP = np.array([0] * 9 + [1] * 4 + [2] * 3)
CAR_ORDER = [6, 0, 7, 1, 8, 2, 9, 3, 10, 4, 11, 5]  # renters without a car first, owners with many last


def whole(v, total=None):
    """Round so that the sum is kept."""
    v = np.maximum(v, 0)
    total = int(round(v.sum())) if total is None else int(total)
    if v.sum() <= 0:
        return np.zeros(len(v), int)
    q = v * total / v.sum()
    f = np.floor(q).astype(int)
    f[np.argsort(f - q)[:total - f.sum()]] += 1
    return f


def ranked(values, counts, z):
    """Give out exactly `counts` of each value, larger values to larger z."""
    out = np.empty(len(z), int)
    out[np.argsort(z)] = np.repeat(values, counts)
    return out


def people_of(g):
    """People and homes for one block group; every Census total below is matched exactly."""
    pop, nh = int(round(POP[g])), int(round(H_SIZE[g].sum()))
    z = rng.normal(size=(4, nh))
    size = ranked(np.arange(1, 8), whole(H_SIZE[g], nh), .35 * z[0] + z[1])
    inc = ranked(np.arange(16), whole(INC16[g], nh), z[0]) if INC16[g].sum() > 0 else rng.integers(0, 16, nh)
    car = ranked(np.arange(12), whole(CAR12[g][CAR_ORDER], nh), .7 * z[0] + .4 * z[1] + z[2]) if nh else np.zeros(0, int)
    cars = np.array(CAR_ORDER)[car] % 6 if nh else car
    hh, slot = np.repeat(np.arange(nh), size), np.concatenate([np.arange(s) for s in size]) if nh else np.zeros(0, int)
    o = np.argsort(slot + rng.random(len(slot)) * .9)
    hh, slot = hh[o][:pop], slot[o][:pop]  # rounding of "7 or more" can overshoot; group housing makes up a shortfall
    hh = np.r_[hh, np.full(pop - len(hh), -1)]
    slot = np.r_[slot, np.zeros(pop - len(slot), int)]
    ages = np.repeat(np.arange(23), whole(AGE23[g], pop))
    kid = ages < 4
    pref = np.where(slot >= 1, rng.random(pop) - .25 * np.minimum(slot, 4), 9 + rng.random(pop))
    order = np.argsort(pref)
    a = np.empty(pop, int)
    a[order[:kid.sum()]] = rng.permutation(ages[kid])
    a[order[kid.sum():]] = rng.permutation(ages[~kid])
    age = rng.integers(AGE_LO[a], AGE_HI[a])
    ig = np.where(hh >= 0, INC_GROUP[inc[hh]] if nh else 0, 0)
    nc = np.where(hh >= 0, cars[hh] if nh else 0, 0)
    # who works: exact count, more likely in mid life and in better paid homes
    lean = np.interp(age, [15, 16, 20, 25, 55, 62, 67, 75, 96], [0, .15, .55, 1, 1, .6, .22, .06, .01]) * (1 + .25 * ig) * np.where(hh < 0, .3, 1)
    e = np.zeros(pop, bool)
    n = min(int(round(EMP[g, 3] + EMP[g, 5])), (lean > 0).sum())
    e[np.argsort(-lean * rng.gumbel(3, 1, pop).clip(.01))[:n]] = True
    s = ((age >= 5) & (age < 18)).astype(int)
    c = np.flatnonzero((age >= 18) & (age < 35))
    s[rng.permutation(c)[:int(round(SCH[g, 16] + SCH[g, 17]))]] = 2
    b = np.flatnonzero(BBG == g)
    pb = np.maximum(BPOP[b], 1e-9)
    block = np.where(hh >= 0, rng.choice(b, nh, p=pb / pb.sum())[hh] if nh else 0, rng.choice(b, pop, p=pb / pb.sum()))
    return np.column_stack([np.full(pop, g), block, age, ig, nc, e, s, np.where(hh >= 0, hh, -1)])


local = np.unique(BBG[BIN & (BBG >= 0) & (BPOP > 0)])
R = np.concatenate([people_of(g) for g in local])
chk = np.bincount(R[:, 0], minlength=len(bg_ids))[local]
assert (chk == np.round(POP[local])).all(), "simulated people do not match the Census"
checks = dict(block_groups_simulated=len(local), census_people=int(POP[local].round().sum()), simulated_people=len(R))
R = R[BIN[R[:, 1]]]
log("residents in the area", len(R), checks)

# ================================================================ helpers for days
OD, FAR, WACB, WAC = (np.load(IN / "jobs.npz")[k] for k in ("od", "far", "wac_block", "wac"))
SEC = np.zeros((len(BLK), 20))
SEC[WACB] = WAC[:, 4:]
SECTOR_KIND = ["goods"] * 6 + ["retail_food_fun"] + ["goods"] + ["office"] * 5 + ["other"] + ["health_education"] * 2 + ["retail_food_fun"] * 2 + ["other"] + ["public_admin"]
ONSITE = {d: np.array([SET["on_site_share_" + d][k] for k in SECTOR_KIND]) for d in DAYS}
LATE = np.array([k == "retail_food_fun" for k in SECTOR_KIND])
WHEN_EDGE = np.array([0, 300, 330, 360, 390, 420, 450, 480, 510, 540, 600, 660, 720, 960, 1440])
WHEN_ALL = WHEN[:, 1:].sum(0)
HOURS = {  # when outings start, hours 0 to 23. Assumed, except weekday shopping: American Time Use Survey 2025, table A-3
    "weekday": dict(eat=[1, 0, 0, 0, 0, 1, 3, 6, 7, 6, 5, 12, 18, 12, 6, 5, 7, 14, 18, 13, 8, 5, 3, 2], shop=[.2, 0, 0, 0, .2, .1, .4, 1.3, 2.2, 4.5, 6.2, 7.4, 7.2, 6.4, 6.4, 6.3, 6.7, 6.4, 4.5, 3, 1.8, .8, .7, .4],
                    fun=[1, 1, 0, 0, 0, 3, 4, 4, 4, 6, 7, 6, 5, 5, 6, 7, 9, 13, 16, 15, 10, 6, 4, 2], service=[0, 0, 0, 0, 0, 1, 2, 6, 11, 13, 13, 11, 9, 10, 11, 10, 8, 6, 4, 2, 1, 0, 0, 0]),
    "saturday": dict(eat=[2, 1, 0, 0, 0, 0, 1, 4, 8, 11, 12, 13, 16, 13, 9, 7, 9, 14, 19, 18, 13, 8, 5, 4], shop=[0, 0, 0, 0, 0, 0, 1, 3, 7, 11, 14, 15, 14, 14, 13, 12, 10, 8, 6, 4, 2, 1, 1, 0],
                     fun=[3, 2, 1, 0, 0, 1, 3, 5, 7, 9, 10, 10, 10, 10, 10, 9, 9, 10, 13, 15, 14, 11, 8, 5], service=[0, 0, 0, 0, 0, 0, 1, 3, 9, 14, 15, 13, 10, 8, 7, 5, 4, 3, 2, 1, 0, 0, 0, 0])}
PUR = list(SET["outing_purpose_share"])
PSH = np.array([SET["outing_purpose_share"][p] for p in PUR])


def start_times(pur, day):
    t = np.empty(len(pur))
    for i, p in enumerate(PUR):
        k = np.flatnonzero(pur == i)
        h = np.array(HOURS[day][p], float)
        t[k] = rng.choice(24, len(k), p=h / h.sum()) * 60 + rng.random(len(k)) * 60
    return np.where(t < 240, t + 1440, t)  # the day runs from 4 am to 4 am


def later_times(pur, after, day):
    """Start times after the minute `after`, in proportion to the hours when people start that kind of outing. 1440 if none is left before 10 pm."""
    out = np.full(len(pur), 1440.0)
    for i, p in enumerate(PUR):
        k = np.flatnonzero((pur == i) & (after < 1320))
        c = np.r_[0, np.cumsum(HOURS[day][p])]
        at = np.interp(after[k] / 60, np.arange(25), c)
        out[k] = np.interp(at + rng.random(len(k)) * (c[22] - at), c, np.arange(25)) * 60
    return out


def leave_times(bg, sector):
    """When workers leave home: Census figures for their block group, later shifts for shop and restaurant staff (assumed)."""
    out = np.empty(len(bg))
    for g in np.unique(bg):
        k = np.flatnonzero(bg == g)
        v = WHEN[g, 1:] if g >= 0 and WHEN[g, 1:].sum() > 0 else WHEN_ALL
        b = rng.choice(14, len(k), p=v / v.sum())
        out[k] = rng.uniform(WHEN_EDGE[b], WHEN_EDGE[b + 1])
    k = LATE[sector] & (rng.random(len(bg)) < .45)
    out[k] = rng.choice([9.5, 10.5, 11.5, 14, 15, 16, 17], k.sum()) * 60 + rng.uniform(-20, 20, k.sum())
    return np.where(out < 240, out + 1440 * (out < 180), out)


def draw_rows(cdf, row, u=None):
    """For each person, draw a column from their row of `cdf`."""
    n = cdf.shape[1]
    flat = (cdf + np.arange(len(cdf))[:, None]).ravel()
    i = np.searchsorted(flat, row + (rng.random(len(row)) if u is None else u) * .999999, side="right")
    return np.clip(i - row * n, 0, n - 1)


def cdf(w):
    c = np.cumsum(w, 1)
    return c / np.maximum(c[:, -1:], 1e-300)


def dist(a, b):
    return np.hypot(a[:, None, 0] - b[None, :, 0], a[:, None, 1] - b[None, :, 1]) / 1000


# One list of every location in the area: blocks, then shops and services, then parking, then transit stops
blocks = np.flatnonzero(BIN)
T = json.loads((IN / "transit.json").read_text())
stops = [s for s in T["stops"]]
SXY = m([s["lon"] for s in stops], [s["lat"] for s in stops])
SW = {d: np.array([sum(s[d] or [0]) * (3 if s["rail"] else 1) for s in stops], float) for d in DAYS}
k = IN_ZONE = shapely.contains_xy(ZONE.buffer(250), *SXY.T)
SXY, SW = SXY[k], {d: v[k] for d, v in SW.items()}
# how many people really get on and off at each stop (SacRT, 2022). Stops the list doesn't have count as the quietest tenth.
RIDE = np.zeros((len(SXY), 2))
_r = json.loads(pathlib.Path("data/counts/sacrt_stops.json").read_text())["rows"]
_d, _i = cKDTree(SXY).query(m([q[1] for q in _r], [q[2] for q in _r]))
np.add.at(RIDE, _i[_d < 120], np.array([q[3:5] for q in _r], float)[_d < 120])
RIDERS = {"weekday": RIDE * SET["transit_riders"]["since_2022"], "saturday": RIDE * SET["transit_riders"]["since_2022"] * SET["transit_riders"]["saturday"]}
SW = {d: np.where(v > 0, RIDE.sum(1) + 1, 0) for d, v in SW.items()}
LXY = np.concatenate([BXY[blocks], PXY, PARK, SXY])
o_pt, o_pk, o_st = len(blocks), len(blocks) + len(PXY), len(blocks) + len(PXY) + len(PARK)
LW, LD = WALK.near(LXY), DRIVE.near(LXY)
bl = np.full(len(BLK), -1)
bl[blocks] = np.arange(len(blocks))


class Nearby:
    """From every block and shop: the chance of choosing each of the nearest options. Returns places in LXY."""

    def __init__(self, xy, weight, km, first, most, own=0.0):
        ids = np.flatnonzero(weight > 0)
        n = min(most, len(ids))
        d, i = cKDTree(xy[ids]).query(LXY[:o_pk], k=n)
        d, i = d.reshape(-1, n) / 1000, i.reshape(-1, n)
        w_ = weight[ids][i] * np.exp(-d / km) + 1e-12
        self.to = ids[i] + first
        if own:  # the kerb outside is always an option
            w_ = np.column_stack([w_, np.full(len(w_), own)])
            self.to = np.column_stack([self.to, np.arange(o_pk)])
        self.c, self.km = cdf(w_), d[:, 0]

    def draw(self, at):
        return self.to[at, draw_rows(self.c, at)]


NEARP = {}
for r, km, most in (("lunch", SET["lunch_walk_km"], 80), ("local", SET["local_walk_km"], 160)):
    for i, p in enumerate(PUR):
        NEARP[r, i] = Nearby(PXY, np.where(PWHY == p, PWT, 0), km, o_pt, most)
PKC = Nearby(PARK, PCAP ** .7, SET["park_walk_km"], o_pk, 30, own=SET["kerb_spaces"] ** .7)
# an open lot beside the place is its own lot: people cross it, not the street, so it adds no street foot traffic
_lot = PKC.to[:, :-1] - o_pk
_own = ~PMULTI[_lot] & (np.hypot(*np.moveaxis(PARK[_lot] - LXY[:o_pk][:, None], 2, 0)) < SET["own_lot_m"])
PKC.to[:, :-1] = np.where(_own, np.arange(o_pk)[:, None], PKC.to[:, :-1])
STC = {d: Nearby(SXY, SW[d] ** .8, .22, o_st, 12) for d in DAYS}

LEGS = {d: [] for d in DAYS}  # person, kind, income, mode, from, to, start, minutes, reason at the end; from/to < 0 mean block group -(x+1) outside
HERE = {d: [] for d in DAYS}  # person, kind, from minute, to minute spent in the area
NEXT = dict(weekday=0, saturday=0)


def add(day, who, kind, inc, mode, a, b, t0, mins, why_):
    n = len(who)
    LEGS[day].append(np.column_stack([np.asarray(x) if np.ndim(x) else np.full(n, x) for x in (who, kind, inc, mode, a, b, t0, mins, why_)]).astype(float))


def walk_min(a, b):
    return np.hypot(*(LXY[a] - LXY[b]).T) * 1.27 / WALK_M_MIN + .3


def ride_min(ax, bx, mode):
    km = np.hypot(*(ax - bx).T) / 1000 * 1.3
    return np.where(mode == 1, 2 + km / np.interp(km, [1, 5, 20, 60], [22, 32, 55, 80]) * 60, np.where(mode == 2, 6 + km / 20 * 60, 1 + km / 14 * 60))


def anchor(loc, mode, day):
    """Where someone gets out of the car or off the bus near `loc`, or the place itself on foot or by bike.
    Anyone more than 1 km from a stop drives instead (changes `mode`)."""
    a = loc.copy()
    mode[(mode == 2) & (STC[day].km[loc] > 1.0)] = 1
    c = mode == 1
    a[c] = PKC.draw(loc[c])
    c = mode == 2
    a[c] = STC[day].draw(loc[c])
    return a


def tour(day, who, kind, inc, anc, chain, whys, t, stay):
    """Walk from an anchor through up to three places and back. Returns the time back at the anchor."""
    here = anc.copy()
    for j in range(chain.shape[1]):
        k = np.flatnonzero(chain[:, j] >= 0)
        if not len(k):
            continue
        b, w_ = chain[k, j], walk_min(here[k], chain[k, j])
        mv = here[k] != b
        add(day, who[k][mv], kind, inc[k][mv], 0, here[k][mv], b[mv], t[k][mv], w_[mv], whys[k, j][mv])
        t[k] += w_ + stay[k, j]
        here[k] = b
    return here, t


def home_walk(day, who, kind, inc, here, anc, t, why_):
    k = here != anc
    w_ = walk_min(here[k], anc[k])
    add(day, who[k], kind, inc[k], 0, here[k], anc[k], t[k], w_, why_)
    t[k] += w_
    return t


def in_reach(a, b):
    """People only add a stop on foot when it is close by."""
    return np.hypot(*(LXY[a] - LXY[b]).T) <= SET["extra_stop_max_km"] * 1000


def side_stops(at, t, day):
    """A coffee or errand near a place."""
    pur = np.where(rng.random(len(at)) < .7, 0, 1)
    out = np.empty(len(at), int)
    for i in (0, 1):
        k = pur == i
        out[k] = NEARP["lunch", i].draw(at[k])
    return out, pur + 3


def lunch(day, who, kind, inc, at, t_in, t_out):
    k = np.flatnonzero((rng.random(len(at)) < SET["lunch_out_chance"]) & (t_in < 690) & (t_out > 840))
    if not len(k):
        return
    pl = NEARP["lunch", 0].draw(at[k])
    near = in_reach(at[k], pl)
    k, pl = k[near], pl[near]
    t = 720 + rng.normal(20, 32, len(k)).clip(-60, 110)
    here, t = tour(day, who[k], kind, inc[k], at[k], pl[:, None], np.full((len(k), 1), 3), t, rng.normal(28, 9, (len(k), 1)).clip(6, 60))
    home_walk(day, who[k], kind, inc[k], here, at[k], t, 1)


# ================================================================ pull of the area on the whole region
mass = SEC[:, 6] + 1.2 * SEC[:, 17] + 2.5 * SEC[:, 16] + .3 * SEC[:, 15] + .3 * SEC[:, 18]
mb = np.flatnonzero(mass > 0)
kmh = lambda d: np.interp(d, [0, 5, 20, 60], [24, 32, 55, 80])


def pull():
    """Chance that an outing from each block group ends in each other block group (rows add up to 1)."""
    G, inn = np.zeros((len(bg_ids), len(bg_ids))), np.zeros(len(bg_ids))
    for s in range(0, len(bg_ids), 100):
        d = dist(BGXY[s:s + 100], BXY[mb]) * 1.3 + .25
        f = mass[mb] * np.exp(-(d / kmh(d) * 60) / SET["drive_to_outing_minutes"])
        f /= f.sum(1, keepdims=True)
        inn[s:s + 100] = f[:, BIN[mb]].sum(1)
        out = ~BIN[mb] & (BBG[mb] >= 0)
        for r in range(len(f)):
            G[s + r] = np.bincount(BBG[mb][out], f[r, out], len(bg_ids))
    return G, inn


GRAV, TO_AREA = pull()
log("outings by city and suburb residents that end in the area:", round(float((POP * TO_AREA).sum() / POP.sum()), 4))
mode_share = np.column_stack([HOW[:, 1], HOW[:, 9], HOW[:, 17]])
mode_share = np.where(mode_share.sum(1, keepdims=True) > 0, mode_share / np.maximum(mode_share.sum(1, keepdims=True), 1), [.93, .04, .03])
WFH = np.where(HOW[:, 0] > 0, HOW[:, 20] / np.maximum(HOW[:, 0], 1), .15)
INC3 = np.column_stack([INC16[:, INC_GROUP == i].sum(1) for i in range(3)]) + 1e-6
INC3 /= INC3.sum(1, keepdims=True)


def pick_mode(km, bg, cars, boost, short=1.25):
    """0 walk, 1 car, 2 transit, 3 bike."""
    n = len(km)
    foot = rng.random(n) < 1 / (1 + np.exp((km * 1.27 - short) / .33))
    s = mode_share[np.maximum(bg, 0)].copy()
    s[:, 1] = np.minimum(s[:, 1] * boost, .45)
    s[:, 2] *= np.where(km < 6, 1.5, .25)
    s[cars == 0, 0] *= .15
    c = np.cumsum(s, 1) / s.sum(1, keepdims=True)
    return np.where(foot, 0, 1 + (rng.random(n)[:, None] > c).sum(1).clip(0, 2))


def region_xy(z):
    """Place for a block group; workers from beyond the region arrive along its edge."""
    return BGXY[z]


# ================================================================ days
def workers_in(day):
    """People who live elsewhere and work in the area (Census home-to-work pairs)."""
    k = (OD[:, 1] >= 0) & BIN[OD[:, 1]] & ~BIN[OD[:, 0]] & (BBG[OD[:, 0]] >= 0)
    q = OD[k]
    i = np.repeat(np.arange(len(q)), q[:, 2])
    pay = (rng.random(len(i))[:, None] > np.cumsum(q[i, 3:6], 1) / np.maximum(q[i, 2:3], 1)).sum(1).clip(0, 2)
    f = FAR[BIN[FAR[:, 1]]]
    j = np.repeat(np.arange(len(f)), f[:, 2])
    checks["jobs_in_area_held_by_people_beyond_the_region"] = int(len(j))
    bg, wb = BBG[q[i, 0]], q[i, 1]
    sector = draw_rows(cdf(SEC[blocks] + 1e-12), bl[wb])
    on = rng.random(len(i)) < ONSITE[day][sector]
    bg, wb, sector, pay = bg[on], wb[on], sector[on], pay[on]
    lean = np.array([[.5, .4, .1], [.35, .45, .2], [.12, .4, .48]])[pay] * INC3[bg]
    inc = (rng.random(len(bg))[:, None] > np.cumsum(lean, 1) / lean.sum(1, keepdims=True)).sum(1).clip(0, 2)
    n = len(bg)
    who = NEXT[day] + np.arange(n)
    NEXT[day] += n
    at = bl[wb]
    km = np.hypot(*(BGXY[bg] - LXY[at]).T) / 1000
    mode = pick_mode(km, bg, np.ones(n), SET["transit_boost_to_core"])
    work_day(day, who, 1, inc, bg, at, sector, mode, -(bg + 1), BGXY[bg])
    return n


def work_day(day, who, kind, inc, bg, at, sector, mode, home, hxy):
    """Home, maybe a coffee stop, work, maybe lunch out, maybe a stop after work, home."""
    n = len(who)
    anc = anchor(at, mode, day)
    foot = mode == 0
    t = leave_times(bg, sector)
    ride = ride_min(hxy, LXY[anc], mode)
    ext = home < 0
    r = ~foot
    add(day, who[r], kind, inc[r], mode[r], home[r], anc[r], t[r], ride[r], 1)
    far = foot & ext  # walks in from just outside: shown from the nearest place on the edge
    t = t + np.where(foot, 0, ride)
    start = np.where(foot & ~ext, home, anc)
    t_in = t.copy()
    s1, w1 = side_stops(at, t, day)
    s1 = np.where((rng.random(n) < SET["coffee_stop_chance"]) & in_reach(at, s1), s1, -1)
    dur = np.where(LATE[sector], rng.normal(390, 70, n), rng.normal(505, 45, n)).clip(180, 720)
    here, t = tour(day, who, kind, inc, start, np.column_stack([s1, at]), np.column_stack([w1, np.ones(n, int)]), t, np.column_stack([rng.normal(9, 4, n).clip(3, 25), dur]))
    lunch(day, who, kind, inc, at, t - dur, t)
    s2, w2 = side_stops(at, t, day)
    s2 = np.where((rng.random(n) < SET["leaves_after_work_stop"]) & in_reach(at, s2), s2, -1)
    here2, t = tour(day, who, kind, inc, here, s2[:, None], w2[:, None], t, rng.normal(50, 25, (n, 1)).clip(8, 150))
    t = home_walk(day, who, kind, inc, here2, start, t, np.where(r, 7, 0)[here2 != start] if kind else 0)
    add(day, who[r], kind, inc[r], mode[r], anc[r], home[r], t[r], ride[r], 0)
    if kind:
        HERE[day].append(np.column_stack([who, np.full(n, kind), t_in, t]))
    return t


def job_pull():
    """How big a draw each place is. The Census jobs of every block are handed to the places nearest to it, so that districts
    where the map lists few shops still pull the right number of people."""
    big = np.zeros(len(PXY))
    b_ = mb[BIN[mb]]
    for p in PUR:
        k_ = np.flatnonzero(PWHY == p)
        d, i = cKDTree(PXY[k_]).query(BXY[b_], k=min(6, len(k_)))
        w_ = PWT[k_][i] * np.exp(-d / 150) + 1e-9
        np.add.at(big, k_[i].ravel(), (mass[b_][:, None] * w_ / w_.sum(1, keepdims=True)).ravel())
        big[k_] = big[k_] / big[k_].sum() + .15 * PWT[k_] / PWT[k_].sum()
    return big


PBIG = job_pull()
FARP = []  # from each block group to every shop or service in the area, by travel time
for p in PUR:
    d_ = dist(BGXY, PXY) * 1.3 + .25
    FARP.append(cdf(np.where(PWHY == p, PBIG, 0)[None] * np.exp(-(d_ / kmh(d_) * 60) / SET["drive_to_outing_minutes"]) + 1e-15 * (PWHY == p)))


def visitors(day):
    """Outings into the area by people who live elsewhere in the region."""
    working = EMP[:, 3] / np.maximum(POP, 1)
    o = SET["outings_per_person"]
    rate = o["saturday"] if day == "saturday" else working * o["weekday_working"] + (1 - working) * o["weekday_not_working"]
    away = np.bincount(BBG[BBG >= 0], BPOP[BBG >= 0] * ~BIN[BBG >= 0], len(bg_ids)) / np.maximum(np.bincount(BBG[BBG >= 0], BPOP[BBG >= 0], len(bg_ids)), 1)
    n = rng.poisson(POP * away * rate * TO_AREA)
    bg = np.repeat(np.arange(len(bg_ids)), n)
    n = len(bg)
    who = NEXT[day] + np.arange(n)
    NEXT[day] += n
    pur = rng.choice(4, n, p=PSH)
    dest = np.empty(n, int)
    for i, p in enumerate(PUR):  # near neighbours lean to near places; others choose across the area
        k = np.flatnonzero(pur == i)
        c = FARP[i]
        dest[k] = o_pt + draw_rows(c, bg[k])
    km = np.hypot(*(BGXY[bg] - LXY[dest]).T) / 1000
    mode = pick_mode(km, bg, np.ones(n), 1.0)
    outing(day, who, 3, (rng.random(n)[:, None] > np.cumsum(INC3[bg], 1)).sum(1).clip(0, 2), pur, dest, mode, -(bg + 1), BGXY[bg], start_times(pur, day))
    return n


def outing(day, who, kind, inc, pur, dest, mode, home, hxy, t):
    n = len(who)
    anc = anchor(dest, mode, day)
    foot, ext = mode == 0, home < 0
    r = ~foot
    ride = np.where(foot, 0, ride_min(hxy, LXY[anc], mode))
    add(day, who[r], kind, inc[r], mode[r], home[r], anc[r], t[r], ride[r], pur[r] + 3)
    t = t + ride
    start = np.where(foot & ~ext, home, anc)
    t_in = t.copy()
    p2 = rng.choice(4, n, p=PSH)
    s2 = np.empty(n, int)
    for i in range(4):
        k = p2 == i
        s2[k] = NEARP["lunch", i].draw(dest[k])
    s2 = np.where((rng.random(n) < SET["extra_stop_chance"]) & (s2 != dest) & in_reach(dest, s2), s2, -1)
    mins = np.array([SET["outing_minutes"][p] for p in PUR])
    stay = np.column_stack([mins[pur], mins[p2] * .6]) * rng.lognormal(0, .4, (n, 2))
    here, t = tour(day, who, kind, inc, start, np.column_stack([dest, s2]), np.column_stack([pur, p2]) + 3, t, stay)
    t = home_walk(day, who, kind, inc, here, start, t, 7 if kind == 3 else 0)
    add(day, who[r], kind, inc[r], mode[r], anc[r], home[r], t[r], ride[r], 0)
    if kind:
        HERE[day].append(np.column_stack([who, np.full(n, kind), t_in, t]))
    return t


SCHOOLS = [(q["lon"], q["lat"], q.get("name", "")) for q in P if q.get("amenity") == "school"]
COLLEGE = [(q["lon"], q["lat"], q.get("m2", 0)) for q in P if q.get("amenity") in ("college", "university") and q.get("m2", 0) > 20000]
lv = [2 if re.search(r"high|academy of", s[2], re.I) else 1 if re.search("middle|junior", s[2], re.I) else 0 for s in SCHOOLS]
SCXY, LV = m(*np.array([s[:2] for s in SCHOOLS]).T), np.array(lv)
COXY = m(*np.array([c[:2] for c in COLLEGE]).T)


def residents(day):
    n = len(R)
    who = NEXT[day] + np.arange(n)
    assert NEXT[day] == 0, "residents come first, so that person number = row in R"
    NEXT[day] += n
    bg, blk, age, inc, cars, emp, sch = R[:, :7].T
    home = bl[blk]
    hxy = LXY[home]
    busy_to = np.full(n, 0.0)
    away = []
    # --- work: sampled from the Census home-to-work pairs of the person's block group
    wk = np.flatnonzero(emp == 1)
    w_on = np.zeros(n, bool)
    dest, sector = np.full(n, -2), np.zeros(n, int)
    for g in np.unique(bg[wk]):
        q = OD[BBG[OD[:, 0]] == g]
        k = wk[bg[wk] == g]
        if len(q):
            dest[k] = q[rng.choice(len(q), len(k), p=q[:, 2] / q[:, 2].sum()), 1]
    k = wk[dest[wk] >= 0]
    sector[k] = draw_rows(cdf(SEC + 1e-12), dest[k])
    w_on[k] = rng.random(len(k)) < ONSITE[day][sector[k]]
    k = np.flatnonzero(w_on)
    inn = BIN[dest[k]]
    a, b = k[inn], k[~inn]
    at = bl[dest[a]]
    mode = pick_mode(np.hypot(*(hxy[a] - LXY[at]).T) / 1000, bg[a], cars[a], SET["transit_boost_to_core"], 1.7)
    busy_to[a] = work_day(day, who[a], 0, inc[a], bg[a], at, sector[a], mode, home[a], hxy[a])
    db = BBG[dest[b]]
    b, db = b[db >= 0], db[db >= 0]
    mode = np.maximum(pick_mode(np.hypot(*(hxy[b] - BGXY[db]).T) / 1000, bg[b], cars[b], 1.0), 1)
    busy_to[b] = out_and_back(day, who[b], inc[b], home[b], mode, db, leave_times(bg[b], sector[b]), rng.normal(500, 60, len(b)).clip(180, 720), 1, away)
    # --- school and college
    if day == "weekday":
        k = np.flatnonzero((sch == 1) & ~w_on)
        lev = np.where(age[k] < 11, 0, np.where(age[k] < 14, 1, 2))
        s = np.empty(len(k), int)
        for i in range(3):
            c = np.flatnonzero(LV == i)
            s[lev == i] = c[cKDTree(SCXY[c]).query(hxy[k][lev == i])[1]]
        busy_to[k] = school_day(day, who[k], 0, inc[k], home[k], hxy[k], s, cars[k], bg[k], away)
        k = np.flatnonzero((sch == 2) & ~w_on & (rng.random(n) < .55))
        if len(COXY) and len(k):
            c = draw_rows(cdf(np.exp(-dist(hxy[k], COXY) / 5) * np.sqrt([x[2] for x in COLLEGE])), np.arange(len(k)))
            z = BGTREE.query(COXY[c])[1]
            busy_to[k] = out_and_back(day, who[k], inc[k], home[k], np.maximum(pick_mode(np.hypot(*(hxy[k] - BGXY[z]).T) / 1000, bg[k], cars[k], 2.5), 1), z, rng.uniform(450, 780, len(k)), rng.normal(270, 80, len(k)).clip(60, 540), 2, away)
    # --- outings
    o = SET["outings_per_person"]
    rate = np.full(n, o["saturday"]) if day == "saturday" else np.where(w_on, o["weekday_working"], o["weekday_not_working"])
    rate = np.where(age < 5, 0, np.where(age < 16, rate * .5, np.where(age > 80, rate * .55, rate)))
    free = busy_to.copy()
    for turn in range(3):
        k = np.flatnonzero(rng.random(n) < np.clip(rate - turn, 0, .92) * (1 if turn == 0 else .8))
        if not len(k):
            break
        pur = rng.choice(4, len(k), p=PSH)
        t = start_times(pur, day)
        ok_ = t > free[k] + 10
        t[~ok_] = later_times(pur[~ok_], free[k[~ok_]] + 10, day)  # still at work, school or out: they go when they are free
        ok_ |= t < 1320
        k, pur, t = k[ok_], pur[ok_], t[ok_]
        near = rng.random(len(k)) < np.clip(TO_AREA[bg[k]] * 1.0, 0, 1)
        a = k[near]
        d_ = np.empty(len(a), int)
        for i in range(4):
            j = pur[near] == i
            q = a[j]
            loc_ = rng.random(len(q)) < SET["local_outing_share"]
            to = np.empty(len(q), int)
            to[loc_] = NEARP["local", i].draw(home[q[loc_]])
            to[~loc_] = o_pt + draw_rows(FARP[i], bg[q[~loc_]])
            d_[j] = to
        mode = pick_mode(np.hypot(*(hxy[a] - LXY[d_]).T) / 1000, bg[a], cars[a], 1.5, 1.35)
        free[a] = outing(day, who[a], 0, inc[a], pur[near], d_, mode, home[a], hxy[a], t[near])
        b = k[~near]
        z = draw_rows(GCDF, bg[b])
        mode = np.maximum(pick_mode(np.hypot(*(hxy[b] - BGXY[z]).T) / 1000, bg[b], cars[b], 1.2), 1)
        mins = np.array([SET["outing_minutes"][p] for p in PUR])[pur[~near]]
        free[b] = out_and_back(day, who[b], inc[b], home[b], mode, z, t[~near], mins * rng.lognormal(.1, .4, len(b)), pur[~near] + 3, away)
    away = np.concatenate(away)
    HERE[day].append(np.column_stack([who, np.zeros(n), np.full(n, 240.), np.full(n, 1680.)]))
    HERE[day].append(np.column_stack([away[:, 0], np.full(len(away), -1.), away[:, 1:]]))
    return n


def out_and_back(day, who, inc, home, mode, z, t, stay, why_, away):
    """A resident leaves the area and returns; transit riders walk to and from a stop."""
    stop = anchor(home, mode, day)
    anc = np.where(mode == 2, stop, home)
    tr = mode == 2
    w_ = np.where(tr, walk_min(home, anc), 0)
    add(day, who[tr], 0, inc[tr], 0, home[tr], anc[tr], t[tr], w_[tr], 7)
    t = t + w_
    ride = ride_min(LXY[anc], BGXY[z], mode)
    add(day, who, 0, inc, mode, anc, -(z + 1), t, ride, why_)
    away.append(np.column_stack([who, t, t + 2 * ride + stay]))
    t = t + ride + stay
    add(day, who, 0, inc, mode, -(z + 1), anc, t, ride, 0)
    t = t + ride
    add(day, who[tr], 0, inc[tr], 0, anc[tr], home[tr], t[tr], w_[tr], 0)
    return t + w_


def school_day(day, who, kind, inc, home, hxy, s, cars, bg, away):
    n, t = len(who), rng.normal(468, 14, len(who))
    inn = inside(SCXY)[s] if n else np.zeros(0, bool)
    end = np.full(n, 915.0)
    # schools in the area are reached on foot when near, else by car to the school door
    at = o_pt * 0 + SCLOC[s] if n else np.zeros(0, int)
    km = np.hypot(*(hxy - SCXY[s]).T) / 1000
    mode = np.where(rng.random(n) < 1 / (1 + np.exp((km * 1.27 - 1.1) / .3)), 0, 1)
    k = inn & (mode == 0) & (home >= 0)
    w_ = walk_min(np.where(home >= 0, home, 0), at)
    add(day, who[k], kind, inc[k], 0, home[k], at[k], t[k], w_[k], 2)
    add(day, who[k], kind, inc[k], 0, at[k], home[k], end[k] + rng.uniform(0, 25, k.sum()), w_[k], 0)
    k = inn & ~k
    ride = ride_min(hxy, SCXY[s], np.ones(n, int))
    add(day, who[k], kind, inc[k], 1, home[k], at[k], t[k], ride[k], 2)
    add(day, who[k], kind, inc[k], 1, at[k], home[k], end[k] + rng.uniform(0, 25, k.sum()), ride[k], 0)
    k = ~inn & (home >= 0)
    if k.any():
        out_and_back(day, who[k], inc[k], home[k], np.where(mode[k] == 0, 3, 1), BGTREE.query(SCXY[s[k]])[1], t[k], np.full(k.sum(), 430.), 2, away)
    if kind:
        HERE[day].append(np.column_stack([who, np.full(n, kind), t + ride, end]))
    return end + 25


def pupils(day):
    """Children from outside the area whose nearest school is inside it."""
    k = np.flatnonzero(POP > 0)
    bg, s, a = [], [], []
    for i, (c0, c1) in enumerate(((1, 2), (2, 3), (3, 4))):
        c = np.flatnonzero(LV == i)
        near = c[cKDTree(SCXY[c]).query(BGXY[k])[1]]
        q = inside(SCXY)[near] & ~np.isin(k, local)
        num = np.round(AGE23[k][:, [1, 2, 3][i]] * (1.2, .6, 1.4)[i]).astype(int)
        bg.append(np.repeat(k[q], num[q]))
        s.append(np.repeat(near[q], num[q]))
    bg, s = np.concatenate(bg), np.concatenate(s)
    n = len(bg)
    who = NEXT[day] + np.arange(n)
    NEXT[day] += n
    if n:
        school_day(day, who, 2, (rng.random(n)[:, None] > np.cumsum(INC3[bg], 1)).sum(1).clip(0, 2), -(bg + 1), BGXY[bg], s, np.ones(n), bg, [])
    return n


BGTREE = cKDTree(BGXY)
GCDF = cdf(GRAV + 1e-15)
SCLOC = cKDTree(LXY[:o_pt]).query(SCXY)[1]
count = {}
for d in DAYS:
    a = NEXT[d]
    count[d] = dict(residents=residents(d), workers=workers_in(d), visitors=visitors(d), students=pupils(d) if d == "weekday" else 0)
    log(d, count[d])
    LEGS[d] = np.concatenate(LEGS[d])
    HERE[d] = np.concatenate(HERE[d])
    pupil = lambda w_: (w_ < len(R)) & (R[np.minimum(w_, len(R) - 1).astype(int), 6] > 0)  # residents who are students
    k = pupil(LEGS[d][:, 0])
    LEGS[d][k, 1] = 2
    k = pupil(HERE[d][:, 0])
    HERE[d][k, 1] = np.where(HERE[d][k, 1] < 0, -2, 2)
    count[d]["students"] += int((R[:, 6] > 0).sum())
    count[d]["residents"] -= int((R[:, 6] > 0).sum())


# ================================================================ cars that nobody walks from, and how busy the roads get
# Everything here is in vehicles a weekday between block groups. The people above are simulated one by one; these trips are not.
NB, CT_ = len(bg_ids), SET["cars"]
q = BBG >= 0
per_bg = lambda v: np.bincount(BBG[q], v[q], NB)
AWAY = per_bg(BPOP * ~BIN) / np.maximum(per_bg(BPOP), 1)  # share of a block group's people who live outside the area
WORKING = EMP[:, 3] / np.maximum(POP, 1)
OUTINGS = POP * (WORKING * SET["outings_per_person"]["weekday_working"] + (1 - WORKING) * SET["outings_per_person"]["weekday_not_working"])
CAR_OUT = SET["outings_by_car"] / SET["people_per_car_outing"]
bjobs, bmass = per_bg(SEC.sum(1)), per_bg(mass)
on_site = per_bg(SEC @ ONSITE["weekday"]) / np.maximum(bjobs, 1)
away_ = HOW[:, 0] - HOW[:, 20]  # workers who travel; those at home are already left out by the on-site shares
drives = np.where(away_ > 0, HOW[:, 1] / np.maximum(away_, 1), .85)
homes, vehicles = H_SIZE.sum(1), CAR12 @ np.tile([0, 1, 2, 3, 4, 5.3], 2)
gap = dist(BGXY, BGXY) * 1.3 + .4  # km by road, roughly
minutes = gap / kmh(gap) * 60


def spread(out, to, mean_km, d=gap, t=minutes):
    """Trips from each row to each column, fewer with travel time, so that the average trip is `mean_km` long. Rows add up to `out`."""
    lo, hi = 1.0, 60.0
    for _ in range(14):
        k = (lo + hi) / 2
        f = to[None] * np.exp(-t / k)
        f /= f.sum(1, keepdims=True)
        lo, hi = (k, hi) if (out[:, None] * f * d).sum() / out.sum() < mean_km else (lo, k)
    return (f * out[:, None]).astype(np.float32)


def commutes(k):
    """Cars driven to work on a weekday, block group by block group, for the chosen rows of the Census home-to-work pairs."""
    k &= (OD[:, 1] >= 0) & (BBG[OD[:, 0]] >= 0) & (BBG[np.maximum(OD[:, 1], 0)] >= 0)
    t = np.zeros((NB, NB), np.float32)
    np.add.at(t, (BBG[OD[k, 0]], BBG[OD[k, 1]]), OD[k, 2])
    return t * (drives[:, None] * on_site[None] / SET["people_per_car_commute"]).astype(np.float32)


work_all = commutes(OD[:, 1] >= 0)
f_ = bmass[None] * np.exp(-minutes / SET["drive_to_outing_minutes"])
out_all = (f_ / f_.sum(1, keepdims=True) * (OUTINGS * CAR_OUT)[:, None]).astype(np.float32)
L = LEGS["weekday"]
kids = R[L[(L[:, 3] == 1) & (L[:, 8] == 2) & (L[:, 0] < len(R)), 0].astype(int), 6] == 1
school = 2 * kids.sum() * (1 + CT_["school_run_empty_leg"]) / SET["people_per_car_outing"] / len(R)  # vehicle trips per resident of the area
have = 2 * (work_all.sum() + out_all.sum()) / POP.sum()
rest = POP * (CT_["vehicle_trips_per_person"] - have - np.where(AWAY < .5, school, 0)) * (vehicles / np.maximum(POP, 1)) / (vehicles.sum() / POP.sum())
rest_all = spread(rest / 2, .5 * bmass / bmass.sum() + .5 * POP / POP.sum(), CT_["other_trip_km"])
shop_jobs = per_bg(SEC[:, 6] + SEC[:, 17])
van = homes * CT_["van_trips_per_home"] + shop_jobs * CT_["van_trips_per_shop_job"] + (bjobs - shop_jobs) * CT_["van_trips_per_other_job"]
van_all = spread(van / 2, van / van.sum(), CT_["van_trip_km"])
each = lambda v: round(2 * float(v.sum() / POP.sum()), 2)
log("weekday vehicle trips per person in the region: to work and back", each(work_all), "outings", each(out_all), "school (area only)", round(school, 2), "other trips added", each(rest_all), "vans and trucks", each(van_all),
    "| miles per person", {k_: round(2 * float((v * gap).sum() / POP.sum()) / 1.609, 1) for k_, v in dict(work=work_all, outings=out_all, other=rest_all, vans=van_all).items()})

# traffic to and from other regions, at the edge of the map
GATE = CT_["gateways"]
fast = np.unique(np.r_[DRIVE.u[CLS[DRIVE.e] == 0], DRIVE.v[CLS[DRIVE.e] == 0]])
gn = fast[cKDTree(NXY[DRIVE.nodes[fast]]).query(m([g["lon"] for g in GATE], [g["lat"] for g in GATE]))[1]]  # on the freeway itself
gate_v = np.array([g["cars"] for g in GATE], float) * CT_["weekday_over_average_day"]
gd = dist(NXY[DRIVE.nodes[gn]], BGXY) * 1.3
gate_all = spread(gate_v * (1 - CT_["passes_right_through"]) / 2, bjobs / bjobs.sum() + POP / POP.sum(), CT_["other_region_trip_km"], gd, gd / kmh(gd) * 60)
side = np.array([g["side"] for g in GATE])
x_ = gate_v[None] * (side[:, None] != side[None])
gate_gate = gate_v[:, None] * CT_["passes_right_through"] / 2 * x_ / x_.sum(1, keepdims=True)

# where in a block group trips begin and end: spread over its blocks, by homes and jobs
bg0 = np.maximum(BBG, 0)
at_block = .5 * BPOP / np.maximum(per_bg(BPOP), 1)[bg0] + .5 * SEC.sum(1) / np.maximum(bjobs, 1)[bg0]
fine = q & (at_block > 0) & shapely.contains_xy(ZONE.buffer(3000), *BXY.T)
cut_up = np.bincount(BBG[fine], minlength=NB) > 0
part_ = at_block / np.maximum(np.bincount(BBG[fine], at_block[fine], NB), 1e-12)[bg0]
BN = DRIVE.near(BXY)
ENDS_AT = csr_matrix((np.r_[part_[fine], np.ones((~cut_up).sum())], (np.r_[BN[fine], BGN[~cut_up]], np.r_[BBG[fine], np.flatnonzero(~cut_up)])), shape=(DRIVE.n, NB))  # junctions x block groups
r2 = np.random.default_rng(SET["seed"] + 1)  # a separate stream of chance, so that the simulated people do not change
ROOTS = []  # junction, block group, share of its trips
for g in range(NB):
    b = np.flatnonzero(fine & (BBG == g))
    ROOTS += [(BN[i], g, 1 / 3) for i in r2.choice(b, 3, p=at_block[b] / at_block[b].sum())] if len(b) > 1 else [(BGN[g], g, 1.0)]


@nb.njit(cache=True)
def climb1(order, pred, ptr, idx, eid, sub, out):
    """Push demand from every end point up the tree of quickest routes, adding it to each street on the way."""
    for i in range(len(order) - 1, 0, -1):
        v = order[i]
        p = pred[v]
        if p < 0 or sub[v] == 0:
            continue
        for j in range(ptr[p], ptr[p + 1]):
            if idx[j] == v:
                out[eid[j]] += sub[v]
                break
        sub[p] += sub[v]


def all_cars(job):
    """Every vehicle of a weekday on its quickest route, for one share of the starting points."""
    part, turn = job
    out = np.zeros(len(ENDS))
    for back in (False, True):
        ptr, idx, w_, eid, tm = DRIVE.matrix(turn, back)
        M = csr_matrix((w_, idx, ptr), shape=(DRIVE.n, DRIVE.n))
        rows = np.arange(NB + len(GATE))
        rows = rows[((rows + turn + back) % 2 == 0) & (rows // 2 % CPU == part)]  # half of them outward, half on the way home; the other way round in the next round
        for s in range(0, len(rows), 32):
            z = rows[s:s + 32]
            di, pred = dijkstra(M, indices=np.r_[BGN, gn][z], return_predecessors=True)
            for j, g in enumerate(z):
                sub = ENDS_AT @ ((EVERY[g] if g < NB else gate_all[g - NB]) * 2.0)
                if g >= NB:
                    np.add.at(sub, gn, gate_gate[g - NB] * 2)
                climb1(np.argsort(di[j]), pred[j], ptr, idx, eid, sub, out)
    return out


EVERY = work_all + out_all + rest_all + van_all
LANES = np.where(ATT[:, 3] > 0, ATT[:, 3], np.where(ONE != 0, np.array([3, 2, 2, 2, 1, 1, 1, 1, 1] + [1] * 4)[CLS], np.array([4, 4, 4, 2, 2, 2, 2, 2, 2] + [2] * 4)[CLS]))
ROOM = LANES * np.array([CT_["cars_per_lane_day"][k_] for k_ in ("freeway", "freeway", "main", "main", "connector", "connector", "local", "local", "ramp")] + [1] * 4)[CLS]
road_km = lambda v, k: round(float((v * ELEN)[k].sum() / 1e9), 1)
slow = np.ones(len(ENDS))
for turn in range(CT_["rounds"]):
    with ProcessPoolExecutor(CPU, mp_context=multiprocessing.get_context("fork")) as ex:
        v = sum(ex.map(all_cars, [(i, turn) for i in range(CPU)]))
    new = np.minimum(1 + CT_["slowing"]["at_full"] * (v / ROOM) ** CT_["slowing"]["power"], CT_["slowing"]["at_most"])
    slow = slow ** (1 - CT_["newest_round_weight"]) * new ** CT_["newest_round_weight"]  # change part of the way each round, or cars swing back and forth
    DRIVE.busy = (DRIVE.busy + [DRIVE.t * slow[DRIVE.e]])[-2:]
    log("round", turn + 1, "of finding quicker ways round traffic: million km a day on freeways", road_km(v, CLS <= 1), "ramps", road_km(v, CLS == 8), "streets", road_km(v, (CLS > 1) & (CLS < 8)))


# ================================================================ routes
@nb.njit(cache=True)
def follow(ptr, idx, eid, tm, pred, root, node, back, buf):
    """Edges along one route, in travel order. -1 if there is no way through."""
    n, v = 0, node
    while v != root:
        p = pred[v]
        if p < 0 or n >= len(buf):
            return -1
        for j in range(ptr[p], ptr[p + 1]):
            if idx[j] == v:
                buf[n] = j
                break
        n += 1
        v = p
    if not back:
        buf[:n] = buf[:n][::-1].copy()
    return n


@nb.njit(cache=True)
def load(ptr, idx, eid, tm, pred, root, nodes, t0, inc, wgt, back, flow, slot, buf):
    lost = 0
    for i in range(len(nodes)):
        n = follow(ptr, idx, eid, tm, pred, root, nodes[i], back, buf)
        if n < 0:
            lost += 1
            continue
        t = t0[i]
        for q in range(n):
            e = slot[eid[buf[q]]]
            if e >= 0:
                flow[e, int(t // 60) % 24, inc[i]] += wgt[i]
            t += tm[buf[q]]
    return lost


SHOW = np.flatnonzero(shapely.intersects(ZONE.buffer(60), shapely.linestrings(np.stack([NXY[ENDS[:, 0]], NXY[ENDS[:, 1]]], 1))) & ((CLS <= 11)))
SLOT = np.full(len(ENDS), -1, np.int64)
SLOT[SHOW] = np.arange(len(SHOW))
KEEP = {}  # legs of the people shown as dots: (day, leg row) -> street pieces
JOB = {}


def share(part):
    """One processor's share of the route finding."""
    G, a, b, t0, inc, wgt, day, row, shown, back, limit, count_, tasks = (JOB[k] for k in "G a b t0 inc wgt day row shown back limit count tasks".split())
    flow = np.zeros((2 if count_ else 0, len(SHOW), 24, 3), np.float32)
    none, keep, lost, buf, v0 = np.zeros((1, 24, 3), np.float32), {}, 0, np.empty(9000, np.int64), -1
    noslot = np.full(len(SLOT), -1, np.int64)
    for k, roots, lo in tasks[part::CPU]:
        if k != v0:
            ptr, idx, w_, eid, tm = G.matrix(k, back)
            M, v0 = csr_matrix((w_, idx, ptr), shape=(G.n, G.n)), k
        for s in range(0, len(roots), 32):
            _, pred = dijkstra(M, indices=roots[s:s + 32], return_predecessors=True, limit=limit)
            for j in range(len(pred)):
                q = lo[s + j]
                for dd in ((0, 1) if count_ else ()):
                    x = q[day[q] == dd]
                    lost += load(ptr, idx, eid, tm, pred[j], roots[s + j], b[x], t0[x], inc[x], wgt[x], back, flow[dd], SLOT, buf)
                for x in q[shown[q]]:
                    n = follow(ptr, idx, eid, tm, pred[j], roots[s + j], b[x], back, buf)
                    if n > 0:
                        keep[day[x], row[x]] = (eid[buf[:n]].copy(), (b if back else a)[x], G is WALK, float(tm[buf[:n]].sum()))
    return flow, keep, lost


def route(G, a, b, t0, inc, wgt, day, row, shown, back, variants, limit, count_):
    """Find routes and load them on the streets. `a` is the end shared by many trips; back=True means they travel towards it."""
    v = rng.integers(0, variants, len(a))
    order = np.lexsort((a, v))
    cut = np.flatnonzero((np.diff(a[order]) != 0) | (np.diff(v[order]) != 0)) + 1
    groups = np.split(order, cut)
    tasks = []
    for k in range(variants):
        g = [q for q in groups if v[q[0]] == k]
        tasks += [(k, np.array([a[q[0]] for q in g[i:i + 128]]), g[i:i + 128]) for i in range(0, len(g), 128)]
    JOB.update(G=G, a=a, b=b, t0=t0, inc=inc, wgt=wgt, day=day, row=row, shown=shown, back=back, limit=limit, count=count_, tasks=tasks)
    with ProcessPoolExecutor(CPU, mp_context=multiprocessing.get_context("fork")) as ex:
        got = list(ex.map(share, range(CPU)))
    for _, keep, _ in got:
        for (dd, r), val in keep.items():
            KEEP[DAYS[dd], int(r)] = val
    return sum(g[0] for g in got) if count_ else None, sum(g[2] for g in got), len(groups)


def node_of(L, z):
    out = np.empty(len(z), np.int64)
    e = z < 0
    out[~e] = L[z[~e]]
    out[e] = BGN[(-z[e] - 1)]
    return out


def school_run(L):
    """Which trips are children on the way to or from school by car: residents under 18, and pupils from outside."""
    w_ = L[:, 0].astype(int)
    child = np.where(w_ < len(R), R[np.minimum(w_, len(R) - 1), 6] == 1, L[:, 1] == 2)
    to = child & (L[:, 3] == 1) & (L[:, 8] == 2)
    home = child & (L[:, 3] == 1) & (L[:, 8] == 0) & np.isin(w_, w_[to]) & (L[:, 6] < 945)
    return to | home


PICK, tabs = {}, []
for i, d in enumerate(DAYS):
    L = LEGS[d]
    # people shown as dots: an even draw from everyone who sets foot in the area
    who = np.unique(L[:, 0]).astype(int)
    PICK[d] = rng.choice(who, min(SET["sample_people"], len(who)), replace=False)
    tabs.append(np.column_stack([L[:, [4, 5, 6, 2, 3, 1]], np.full(len(L), i), np.arange(len(L)), np.isin(L[:, 0].astype(int), PICK[d]), school_run(L)]))
Q = np.concatenate(tabs)
qa, qb, qt, qi, qm, qk, qd, qr, qs = Q[:, 0].astype(int), Q[:, 1].astype(int), Q[:, 2], Q[:, 3].astype(np.int64), Q[:, 4].astype(int), Q[:, 5].astype(int), Q[:, 6].astype(int), Q[:, 7].astype(int), Q[:, 8] > 0
qrun = Q[:, 9] > 0
del Q, tabs
FLOW = {d: {} for d in DAYS}
k = np.flatnonzero((qm == 0) & (qa >= 0) & (qb >= 0))


def more_walks(i, day):
    """Walks the day plans above leave out: real transit riders beyond the simulated ones, and walks for exercise or with a dog.
    They add people to the streets, not to the dots or the number of people in the area. Returns from, to, minute, income group."""
    r3, got = np.random.default_rng(SET["seed"] + 10 + i), []
    # transit: counted riders at each stop, less the simulated ones
    L = LEGS[day]
    w_ = L[:, 3] == 0
    have = np.column_stack([np.bincount(L[w_ & (L[:, c] >= o_st), c].astype(int) - o_st, minlength=len(SXY)) for c in (5, 4)])
    short = np.maximum(RIDERS[day] * (1 - SET["transit_riders"]["transfers"]) - have, 0)
    checks[f"transit_walks_{day}"] = dict(simulated=int(have.sum()), added=int(short.sum()), counted_riders=int(RIDERS[day].sum()))
    draw = BPOP[blocks] + SEC[blocks] @ ONSITE[day]
    near = cKDTree(LXY[:o_pt]).query_ball_point(SXY, 1000)
    served = np.array([q_[day] or [0] * 24 for q_, yes in zip(T["stops"], IN_ZONE) if yes], float)
    hours = np.array(CT_["hours"]["other_trips"]) * (served > 0)
    for s_ in np.flatnonzero(short.sum(1) > 0):
        b_ = np.array(near[s_], int)
        if not len(b_) or not hours[s_].sum():
            continue
        p_ = (draw[b_] + 1) * np.exp(-np.hypot(*(LXY[b_] - SXY[s_]).T) / SET["transit_riders"]["walk_m"])
        for c in (0, 1):  # getting on: walk to the stop; getting off: walk from it
            n_ = r3.poisson(short[s_, c])
            to_ = r3.choice(b_, n_, p=p_ / p_.sum())
            t_ = (r3.choice(24, n_, p=hours[s_] / hours[s_].sum()) + r3.random(n_)) * 60
            st_ = np.full(n_, o_st + s_)
            inc_ = (r3.random(n_)[:, None] > np.cumsum(INC3[np.maximum(BBG[blocks[to_]], 0)] * [.5, .35, .15], 1) / (INC3[np.maximum(BBG[blocks[to_]], 0)] * [.5, .35, .15]).sum(1, keepdims=True)).sum(1).clip(0, 2)
            got.append(np.column_stack([to_, st_, t_, inc_] if c == 0 else [st_, to_, t_, inc_]))
    # walks for their own sake, out and back from home
    X = SET["walks_for_exercise"]
    grown = np.flatnonzero(R[:, 2] >= 15)
    h_ = np.array(X["hours"]) / sum(X["hours"])
    tree = cKDTree(LXY[:o_pt])
    for share_, mins_ in ((X["exercise_share"] * X["exercise_from_home"], X["exercise_minutes"]), (X["animal_share"] * X["animal_walks_outside"], X["dog_minutes"])):
        who_ = grown[r3.random(len(grown)) < share_]
        at_ = bl[R[who_, 1]]
        out_ = mins_ * r3.lognormal(-.08, .4, len(who_)).clip(.3, 1.35) / 2
        far_, turn_ = out_ * WALK_M_MIN / 1.27, r3.random(len(who_)) * 2 * np.pi
        to_ = tree.query(LXY[at_] + np.column_stack([np.cos(turn_), np.sin(turn_)]) * far_[:, None])[1]
        t_ = (r3.choice(24, len(who_), p=h_) + r3.random(len(who_))) * 60
        for a_, b_, t2 in ((at_, to_, t_), (to_, at_, t_ + out_)):
            got.append(np.column_stack([a_, b_, t2, R[who_, 3]]))
    got = np.concatenate(got)
    return got[got[:, 0] != got[:, 1]]


MORE = [more_walks(i, d) for i, d in enumerate(DAYS)]
add_ = np.concatenate([np.column_stack([q_, np.full(len(q_), i)]) for i, q_ in enumerate(MORE)])
n_ = len(add_)
foot, lost, n = route(WALK, LW[np.r_[qa[k], add_[:, 0].astype(int)]], LW[np.r_[qb[k], add_[:, 1].astype(int)]], np.r_[qt[k], add_[:, 2]], np.r_[qi[k], add_[:, 3].astype(np.int64)], np.ones(len(k) + n_),
                      np.r_[qd[k], add_[:, 4].astype(int)], np.r_[qr[k], np.full(n_, -1)], np.r_[qs[k], np.zeros(n_, bool)], False, SET["walk_variants"], 45., True)
log("walks added for transit riders, exercise and dogs", n_, {k_: v for k_, v in checks.items() if "transit" in k_})
log("walks", len(k), "from", n, "starting points; no way through", lost)
checks.update(walks=int(len(k)), walks_without_a_route=int(lost))
car = np.zeros((2, len(SHOW), 24, 3), np.float32)
wg = np.where(qk == 1, 1 / SET["people_per_car_commute"], 1 / SET["people_per_car_outing"])
wg[qrun] *= 1 + CT_["school_run_empty_leg"]  # a parent also drives home after the drop-off, and to school before the pick-up
for md in (1, 2, 3):
    for back in (False, True):
        k = np.flatnonzero((qm == md) & ((qb >= 0) if back else (qb < 0)) & ((qa >= 0) | (qb >= 0)))
        if md > 1:
            k = k[qs[k]]  # buses and bikes are only drawn, not counted
        if not len(k):
            continue
        ins, oth = (qb, qa) if back else (qa, qb)
        f, lost, n = route(DRIVE, node_of(LD, ins[k]), node_of(LD, oth[k]), qt[k], qi[k], wg[k], qd[k], qr[k], qs[k], back, 2, np.inf, md == 1)
        if md == 1:
            car += f
        log(MODES[md], "in or around" if back else "out", len(k), "from", n, "points; no way through", lost)
for i, d in enumerate(DAYS):
    FLOW[d] = dict(foot=foot[i], car=car[i])


# ---------------------------------------------------------------- cars that only pass through
@nb.njit(cache=True)
def climb(order, pred, ptr, idx, eid, sub, out, slot):
    """Push demand from every end point up the tree of quickest routes, adding it to each street on the way."""
    for i in range(len(order) - 1, 0, -1):
        v = order[i]
        p = pred[v]
        if p < 0:
            continue
        s = sub[v]
        if s.any():
            for j in range(ptr[p], ptr[p + 1]):
                if idx[j] == v:
                    e = slot[eid[j]]
                    if e >= 0:
                        out[e] += s
                    break
            sub[p] += s


def passing(args):
    """Vehicles that are not tied to a simulated person, from one share of the starting points. The columns are KIND_OF_CAR."""
    part, back = args
    out = np.zeros((len(SHOW), 5))
    for turn in (0, 1):
        ptr, idx, w_, eid, tm = DRIVE.matrix(turn, back)
        M = csr_matrix((w_, idx, ptr), shape=(DRIVE.n, DRIVE.n))
        rows = np.arange(len(ROOTS) + len(GATE))
        rows = rows[(rows % 2 == turn) & (rows // 2 % CPU == part)]
        for s in range(0, len(rows), 32):
            z = rows[s:s + 32]
            di, pred = dijkstra(M, indices=[ROOTS[i][0] if i < len(ROOTS) else gn[i - len(ROOTS)] for i in z], return_predecessors=True)
            for j, i in enumerate(z):
                if i < len(ROOTS):
                    _, g, sh_ = ROOTS[i]
                    sub = ENDS_AT @ (np.column_stack([C_[g], V_[g], rest_all[g], van_all[g], np.zeros(NB)]).astype(float) * sh_)
                else:
                    g = i - len(ROOTS)
                    sub = ENDS_AT @ np.column_stack([np.zeros((NB, 4)), gate_all[g]])
                    np.add.at(sub[:, 4], gn, gate_gate[g])
                climb(np.argsort(di[j]), pred[j], ptr, idx, eid, sub, out, SLOT)
    return out


KIND_OF_CAR = ("to_work_outside", "outings_outside", "other_trips", "vans", "other_regions")
# commutes and outings of people who live outside the area and stay outside it; those who enter it are simulated one by one
C_ = commutes(~BIN[OD[:, 0]] & ~BIN[np.maximum(OD[:, 1], 0)])
V_ = (GRAV * (OUTINGS * AWAY * CAR_OUT)[:, None]).astype(np.float32)
sat = float(POP.sum() * SET["outings_per_person"]["saturday"] / OUTINGS.sum())
with ProcessPoolExecutor(CPU, mp_context=multiprocessing.get_context("fork")) as ex:
    go = sum(ex.map(passing, [(i, False) for i in range(CPU)]))
    ret = sum(ex.map(passing, [(i, True) for i in range(CPU)]))
am = np.histogram(np.repeat((WHEN_EDGE[:-1] + WHEN_EDGE[1:]) / 2 + 10, whole(WHEN_ALL, 20000)) + rng.uniform(-25, 25, 20000), np.arange(0, 1441, 60))[0] / 20000
pm = np.roll(am, 9)
prof = {d: sum(np.array(HOURS[d][p]) / sum(HOURS[d][p]) * SET["outing_purpose_share"][p] for p in PUR) for d in DAYS}
day_of = {k_: np.array(v, float) / sum(v) for k_, v in CT_["hours"].items() if k_[0] != "_"}
hr = dict(weekday=[(am, pm, 1), (prof["weekday"], np.roll(prof["weekday"], 1), 1)] + [(day_of[k_], day_of[k_], 1) for k_ in KIND_OF_CAR[2:]],
          saturday=[(am, pm, .3), (prof["saturday"], np.roll(prof["saturday"], 1), sat), (prof["saturday"], np.roll(prof["saturday"], 1), 1), (day_of["vans"], day_of["vans"], CT_["vans_on_saturday"]), (day_of["other_regions"], day_of["other_regions"], 1)])
thru = {d: sum((go[:, j, None] * a_[None] + ret[:, j, None] * b_[None]) * f_ for j, (a_, b_, f_) in enumerate(hr[d])) for d in DAYS}
np.savez_compressed(MODEL / f"cars_by_kind_{AREA}.npz", piece=SHOW, simulated_people=FLOW["weekday"]["car"].sum((1, 2)), **{k_: (go[:, j] + ret[:, j]).astype(np.float32) for j, k_ in enumerate(KIND_OF_CAR)})
region_income = (INC3 * POP[:, None]).sum(0) / POP.sum()
for d in DAYS:
    log(d, "cars, by people simulated one by one", int((FLOW[d]["car"].sum((1, 2)) * ELEN[SHOW]).sum() / 1000), "km; all others", int((thru[d].sum(1) * ELEN[SHOW]).sum() / 1000), "km")
    FLOW[d]["car"] += (thru[d][:, :, None] * region_income).astype(np.float32)

# ---------------------------------------------------------------- simulated cars against the City's own counts
def car_places():
    """The City's counts since 2010, each with the simulated cars at the same spot. Whole neighborhoods are set aside for the test."""
    net = car_counts.Net(NXY, ENDS, CLS, ONE, NAMES, ATT[:, 5], GEO, GPTR, ELEN)
    got, tally, _ = car_counts.place_counts(net, lambda x, y: m([x], [y])[0], CT_["counts_from"])
    day = FLOW["weekday"]["car"].sum(2)
    out = []
    for p in got:
        v = car_counts.at_place(p, day, SLOT)
        if v is None:
            continue
        hood = min(HOODS, key=lambda n_: HOODS[n_].distance(shapely.Point(p["xy"])))
        out.append(dict(p, sim=np.asarray(v, float), hood=hood, core=hood in SET["area_core"] and HOODS[hood].distance(shapely.Point(p["xy"])) < 60, group=ROAD_GROUP[min(CLS[i] for i in p["pieces"])]))
    r = np.random.default_rng(CT_["test_seed"])
    for core in (True, False):  # neighborhoods in random order go to the test until it has 30% of the places
        mine = [p for p in out if p["core"] == core]
        n = 0
        for h in r.permutation(sorted({p["hood"] for p in mine})):
            here = [p for p in mine if p["hood"] == h]
            test = n < .3 * len(mine) and n + len(here) < .36 * len(mine)
            n += len(here) * test
            for p in here:
                p["test"] = bool(test)
    return out, tally


def score(P_, factor=None):
    """How close simulated daily cars come to counted ones."""
    if len(P_) < 5:
        return dict(places=len(P_))
    y = np.array([p["count"] for p in P_])
    x = np.maximum([p["sim"].sum() * (factor(p) if factor else 1) for p in P_], 1)
    rk = lambda v: np.argsort(np.argsort(v))
    f = np.maximum(x / y, y / x)
    return dict(places=len(P_), median_ratio=round(float(np.median(x / y)), 2), total_ratio=round(float(x.sum() / y.sum()), 2), rank_match=round(float(np.corrcoef(rk(x), rk(y))[0, 1]), 2),
                within_factor_2=round(float((f <= 2).mean()), 2), typical_error_times=round(float(np.median(f)), 2))


def fit_factors(P_):
    """One factor for each kind of road, in the core and in the rest of the city: the middle ratio of counted to simulated cars."""
    out = {}
    for g in ("main", "secondary", "connector", "local"):
        r_ = {c: [np.log(p["count"] / max(p["sim"].sum(), 1)) for p in P_ if p["group"] == g and p["core"] == c] for c in (True, False)}
        both = float(np.median(r_[True] + r_[False])) if r_[True] + r_[False] else 0.0
        for c, k_ in ((True, "core"), (False, "rest")):
            n = len(r_[c])
            own = float(np.median(r_[c])) if n else both
            out[g + " " + k_] = dict(factor=round(float(np.exp((n * own + 10 * both) / (n + 10))), 2), places=n)  # with few places, lean on the whole city
    return out


ROAD_GROUP = np.array(["freeway", "freeway", "main", "secondary", "connector", "local", "local", "local", "ramp"] + ["path"] * 4)
CARFILE = pathlib.Path("data/car_check.json")
if AREA == "city":
    PLACES, tally = car_places()
    FACT = fit_factors([p for p in PLACES if not p["test"]])
else:
    PLACES, FACT = [], json.loads(CARFILE.read_text())["factors"] if CARFILE.exists() else {}
in_core = shapely.contains_xy(shapely.union_all([HOODS[n_] for n_ in SET["area_core"]]).buffer(30), *NXY[ENDS[SHOW]].mean(1).T)
by_piece = np.array([FACT.get(ROAD_GROUP[c] + (" core" if k_ else " rest"), dict(factor=1.0))["factor"] for c, k_ in zip(CLS[SHOW], in_core)], np.float32)
for d in DAYS:  # cars only: walkers and the people shown as dots are finished before this point
    FLOW[d]["car"] *= by_piece[:, None, None]


# ---- then street by street: the error found at each counted spot is carried along the same street and to streets nearby (scripts/fit_cars.py)
def blend_cars():
    e, tot = SHOW, FLOW["weekday"]["car"].sum((1, 2)).astype(float)
    mid, h_ = NXY[ENDS[e]].mean(1), NXY[ENDS[e, 1]] - NXY[ENDS[e, 0]]
    head = h_ / np.maximum(np.hypot(*h_.T), 1e-9)[:, None]
    grp = fit_cars.GROUP[CLS[e]]
    keys = [str(car_counts.key(str(x))) if x else "" for x in NAMES]
    first = {}
    for i, k_ in enumerate(keys):
        if k_:
            first.setdefault(k_, i)
    same = np.array([first.get(k_, 0) for k_ in keys])
    name = same[ATT[e, 5]]
    both = fit_cars.both_ways(mid, head, name, ONE[e], tot)
    j, v = fit_cars.hpms_points(mid, head, ATT[e, 5], [str(x) for x in NAMES], grp, both, CT_["weekday_over_average_day"], lambda x, y: m(x, y))
    record = np.full(len(e), np.nan)
    record[j] = v
    log("street pieces with a highway record", len(j), "| records over simulated cars on freeways, middle", round(float(np.median(v[grp[j] == 0] / np.maximum(both[j[grp[j] == 0]], 1))), 2))
    factor = lambda p: FACT[p["group"] + (" core" if p["core"] else " rest")]["factor"]
    cx, cn = np.array([p["xy"] for p in PLACES]), np.array([first.get(str(car_counts.key(p["street"])), 0) for p in PLACES])
    cg = np.array([["freeway", "main", "secondary", "connector", "local", "ramp"].index(p["group"]) for p in PLACES])
    cc_, cs, y = np.array([p["core"] for p in PLACES], float), np.array([p["sim"].sum() * factor(p) for p in PLACES]), np.array([p["count"] for p in PLACES], float)
    noise = fit_cars.PAR["noise_city"] * np.where(cg < 4, 1, 1.3)
    by = collections.defaultdict(list)
    for q_ in j:
        by[name[q_]].append(q_)
    crec = np.full(len(y), np.nan)
    for i in range(len(y)):
        near = by.get(cn[i], [])
        if near:
            far = np.hypot(*(mid[near] - cx[i]).T)
            if far.min() < 120:
                crec[i] = record[near[int(far.argmin())]]

    def guess(learn, ask):
        return fit_cars.blend(*fit_cars.Fit(cx[learn], cn[learn], cg[learn], cc_[learn], cs[learn], y[learn], noise[learn])(cx[ask], cn[ask], cg[ask], cc_[ask], cs[ask]), crec[ask])

    kept = np.array([p["test"] for p in PLACES])
    hood = np.array([p["hood"] for p in PLACES])
    res = np.empty(len(y))
    res[kept] = guess(np.flatnonzero(~kept), np.flatnonzero(kept))  # the real test: these neighborhoods were never used for tuning
    names_ = np.unique(hood[~kept])
    for f_ in range(8):
        q_ = np.flatnonzero(~kept & np.isin(hood, names_[f_::8]))
        res[q_] = guess(np.flatnonzero(~kept & ~np.isin(hood, names_[f_::8])), q_)
    # the page uses every count, including the test ones
    out, sd = np.log(both + fit_cars.FLOOR), np.full(len(e), .4)
    city = (grp >= 1) & (grp <= 4)
    fit_ = fit_cars.Fit(cx, cn, cg, cc_, cs, y, noise)
    out[city], sd[city] = fit_(mid[city], name[city], grp[city], in_core[city].astype(float), both[city])
    want = fit_cars.blend(out, sd, record)
    want[grp >= 5] = both[grp >= 5]
    ratio = want / np.maximum(both, 1e-9)
    empty = both < 20
    for d_ in DAYS:
        F_ = FLOW[d_]["car"]
        for g_ in range(1, 5):  # streets the simulation left almost empty get the usual day of their kind of road
            q_ = empty & (grp == g_)
            usual = F_[(grp == g_) & ~empty].sum(0)
            part = .9 if d_ == "saturday" else 1
            F_[q_] = (want[q_] * np.where((ONE[e[q_]] != 0) & (both[q_] > tot[q_] + 1), .5, 1))[:, None, None] * usual[None] / usual.sum() * part
        F_[~empty] *= np.clip(ratio[~empty], .05, 20)[:, None, None]
    return res


def sharpen(P_):
    """One number that makes busy hours busier, so the busiest hour carries the share of the day the City counted."""
    x_ = [(v[i] / p["count"], p["sim"], int(v[i + 1]) % 24 + (12 if i and v[i + 1] < 12 else 0)) for p in P_ if p["sim"].sum() > 300 and p["count"] > 3000 for i in (0, 2)
          for w_, v in p["peaks"] if len(w_) == 2 and v[i] and v[i + 1] is not None and 50 < v[i] < p["count"] * .3 and v[i + 1] < 24]
    want = np.median([a for a, _, _ in x_])
    tries = np.arange(.8, 1.6, .02)
    got = [np.median([(s_ ** g_)[h_] / (s_ ** g_).sum() for _, s_, h_ in x_]) for g_ in tries]
    return float(tries[int(np.argmin(np.abs(np.array(got) - want)))])


if PLACES:
    fac = lambda p: FACT.get(p["group"] + (" core" if p["core"] else " rest"), dict(factor=1.0))["factor"]
    by_place = {id(p): v for p, v in zip(PLACES, blend_cars())}
    power = sharpen([p for p in PLACES if not p["test"]])
    F_ = FLOW["weekday"]["car"]
    was = F_.sum((1, 2), keepdims=True)
    hour_ = F_.sum(2, keepdims=True)
    F_ *= np.where(hour_ > 0, np.maximum(hour_, 1e-9) ** (power - 1), 0)
    F_ *= was / np.maximum(F_.sum((1, 2), keepdims=True), 1e-9)
    test, train = [p for p in PLACES if p["test"]], [p for p in PLACES if not p["test"]]
    new_ = lambda p: by_place[id(p)] / max(p["sim"].sum(), 1e-9)
    done = lambda P_: score([dict(p, sim=np.array([by_place[id(p)]])) for p in P_])
    cut_of = dict(all=lambda p: True, core=lambda p: p["core"], rest_of_city=lambda p: not p["core"], **{g: (lambda p, g=g: p["group"] == g) for g in ("main", "secondary", "connector", "local")})
    rep_ = {k_: dict(before=score([p for p in test if f(p)]), by_kind_of_road=score([p for p in test if f(p)], fac), after=done([p for p in test if f(p)])) for k_, f in cut_of.items()}
    hours_ = {}
    for i, k_ in ((0, "morning"), (2, "afternoon")):  # share of the day in the busiest hour at the test places: counted, and simulated for the same hour
        x_ = [(v[i] / p["count"], (p["sim"] ** power)[int(v[i + 1]) % 24 + (12 if i and v[i + 1] < 12 else 0)] / max((p["sim"] ** power).sum(), 1e-9)) for p in test if p["sim"].sum() > 300 and p["count"] > 3000
              for w_, v in p["peaks"] if len(w_) == 2 and v[i] and v[i + 1] is not None and 50 < v[i] < p["count"] * .3 and v[i + 1] < 24]
        hours_[k_] = dict(places=len(x_), counted=round(float(np.median([a for a, _ in x_])), 3), simulated=round(float(np.median([b for _, b in x_])), 3))
    ll = lonlat(np.array([p["xy"] for p in PLACES]))
    write_json(CARFILE, dict(about="Estimated weekday cars against the City of Sacramento's own counts, spot by spot. 'After' is worked out without any count from the same neighborhood. Whole neighborhoods (test = 1) were never used for tuning. Highway records (HPMS 2025) are used too, and may rest on some of the same counts.",
                             made=json.loads((IN / "sources.json").read_text())["read"], counts_from=CT_["counts_from"], rows=tally, factors=FACT, hour_power=round(power, 2), test=rep_, training=dict(before=score(train), after=done(train)), busiest_hour_share=hours_,
                             test_neighborhoods=sorted({p["hood"] for p in test}), columns=["longitude", "latitude", "street", "cross streets", "road", "core", "test", "counted a day", "days counted", "middle year", "simulated before the correction", "after"],
                             places=[[round(float(a_[0]), 5), round(float(a_[1]), 5), p["street"], p["cross"], p["group"], int(p["core"]), int(p["test"]), round(p["count"]), p["days"], round(p["year"]), round(float(p["sim"].sum())), round(float(by_place[id(p)]))] for a_, p in zip(ll, PLACES)]))
    for k_, v in rep_.items():
        log("cars at places kept for the test,", k_, "| before", v["before"], "| by kind of road", v["by_kind_of_road"], "| after", v["after"])
    log("busiest hour", hours_, "power", power)
    a_ = rep_["all"]["after"]
    checks["cars_against_city_counts"] = dict(streets=len({p["street"] for p in test}), rank_match=a_["rank_match"], share_of_counted_cars=a_["median_ratio"], places_tested=a_["places"], within_factor_2=a_["within_factor_2"], typical_error_times=a_["typical_error_times"],
                                              core_share_of_counted_cars=rep_["core"]["after"]["median_ratio"], core_places_tested=rep_["core"]["after"]["places"])


# ---------------------------------------------------------------- simulated walkers against the few real counts there are
def foot_check():
    doc = json.loads(pathlib.Path("data/counts/foot.json").read_text())
    F_, out = FLOW["weekday"]["foot"].sum(2), []
    nm_ = np.array([str(x) for x in NAMES])
    ends_of = lambda s_: set(ENDS[np.isin(ATT[:, 5], np.flatnonzero(nm_ == s_))].ravel().tolist())
    for a_, b_, am_, pm_, h1, h2, src in doc["places"]:
        n_ = list(ends_of(a_) & ends_of(b_))
        e = np.flatnonzero(np.isin(ENDS[:, 0], n_) ^ np.isin(ENDS[:, 1], n_))
        v = F_[SLOT[e[SLOT[e] >= 0]]].sum(0) / 2  # someone walking through uses two pieces and crosses about one crosswalk
        at = lambda h: float(v[int(h)] * (1 - h % 1) + v[int(h) + 1] * (h % 1))
        out.append(dict(place=f"{a_} and {b_}", counted=[am_, pm_], simulated=[round(at(h1)), round(at(h2))], source=src))
    x, y = (np.array([v for o in out for v in o[k_]], float) for k_ in ("simulated", "counted"))
    rk = lambda v: np.argsort(np.argsort(v))
    sx, sy = x.reshape(-1, 2).sum(1), y.reshape(-1, 2).sum(1)
    return dict(places=out, share_of_counted=round(float(np.median(x / y)), 2), typical_error_times=round(float(np.median(np.maximum(x / y, y / x))), 2), within_factor_2=round(float(np.mean((x / y >= .5) & (x / y <= 2))), 2), rank_match=round(float(np.corrcoef(rk(sx), rk(sy))[0, 1]), 2))


checks["foot_against_counts"] = foot_check()
log("walkers against counts", checks["foot_against_counts"])

np.savez_compressed(MODEL / f"streets_{AREA}.npz", piece=SHOW, **{f"{d}_{w}": np.round(FLOW[d][w], 1).astype(np.float16) for d in DAYS for w in ("foot", "car")})

# ================================================================ what the page loads
# ---- streets
g_xy = lambda e: GEO[GPTR[e]:GPTR[e + 1]]


def thin(p, tol):
    return shapely.get_coordinates(shapely.simplify(shapely.LineString(p), tol)) if len(p) > 2 else p


def shapes(rows, k=96, turns=25):
    """The day's shape for every street, as one of `k` typical shapes. Keeps the page small. Returns shapes, which one, average error."""
    tot = rows.sum(1)
    on = tot > 0
    x = rows[on] / tot[on, None]
    w_ = np.minimum(tot[on], np.quantile(tot[on], .98))
    r = np.random.default_rng(5)
    c = x[r.choice(len(x), min(k, len(x)), replace=False, p=w_ / w_.sum())]
    for _ in range(turns):
        near = cKDTree(c).query(x)[1]
        n = np.bincount(near, w_, len(c))
        c = np.where(n[:, None] > 0, np.column_stack([np.bincount(near, w_ * x[:, h], len(c)) for h in range(24)]) / np.maximum(n, 1e-9)[:, None], c)
    near = cKDTree(c).query(x)[1]
    which = np.zeros(len(rows), int)
    which[on] = near
    return c, which, float((np.abs(x - c[near]).sum(1) / 2 * w_).sum() / w_.sum())


keep = np.flatnonzero((ELEN[SHOW] >= 4) & ((CLS[SHOW] <= 8) | (sum(FLOW[d]["foot"].sum((1, 2)) for d in DAYS) >= SET["path_min_walkers"])))
FT = {d: FLOW[d]["foot"].sum(2) for d in DAYS}
CT = {d: FLOW[d]["car"].sum(2) for d in DAYS}
allf = np.concatenate([FT[d][keep][:, 6:22].ravel() for d in DAYS])
length = np.tile(np.repeat(ELEN[SHOW[keep]], 16), 2)
ordr = np.argsort(allf)
rank_c = np.cumsum(length[ordr]) / length.sum() * 100
marks = [0, 1, 2, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 80, 85, 90, 93, 95, 97, 98, 99, 99.5, 100]
scale = [[round(float(np.interp(q, rank_c, allf[ordr])), 2), q] for q in marks]  # walkers an hour -> 0 to 100
scale = [x for i, x in enumerate(scale) if i == len(scale) - 1 or scale[i + 1][0] > x[0]]
sh, wh, err = {}, {}, {}
for w_, tab in (("foot", FT), ("car", CT)):
    both = np.concatenate([tab[d][keep] for d in DAYS])
    sh[w_], which, err[w_] = shapes(both)
    wh[w_] = dict(zip(DAYS, np.split(which, 2)))
log("streets on the page", len(keep), "of", len(SHOW), "- share of a day's traffic put in the wrong hour by the short form:", {k_: round(v, 3) for k_, v in err.items()})
checks["hour_error_from_compact_form"] = {k_: round(v, 3) for k_, v in err.items()}
nm, streets = {}, []
sig = lambda v: int(round(v)) if v >= 100 else round(float(v), 1)
for i in keep:
    e = SHOW[i]
    p = np.round(lonlat(thin(g_xy(e), 3)) * 1e5).astype(int)
    f, c, cars_ok = [FT[d][i].sum() for d in DAYS], [CT[d][i].sum() for d in DAYS], CLS[e] <= 8
    inc_ = sum(FLOW[d]["foot"][i].sum(0) for d in DAYS)
    j = len(streets)
    streets.append([nm.setdefault(str(NAMES[ATT[e, 5]]), len(nm)), int(CLS[e]), p[0].tolist() + np.diff(p, axis=0).ravel().tolist(),
                    sig(f[0]), int(wh["foot"]["weekday"][j]), sig(f[1]), int(wh["foot"]["saturday"][j]),
                    sig(c[0]) if cars_ok else 0, int(wh["car"]["weekday"][j]), sig(c[1]) if cars_ok else 0, int(wh["car"]["saturday"][j]),
                    *(np.round(inc_[:2] / inc_.sum() * 100).astype(int).tolist() if inc_.sum() > 30 else (-1, -1))])
write_json(SITE / "streets.json", dict(columns=["name (place in names)", "class", "shape (first point, then steps, 1e-5 degrees)", "walkers weekday (estimated, barely tested)", "their hours (place in foot_shapes)", "walkers Saturday", "their hours",
                                                "cars weekday (estimated, blended with real counts)", "their hours (place in car_shapes)", "cars Saturday", "their hours", "% of walkers with low household income", "% middle (-1: too few to say)"],
                                       names=list(nm), foot_index=scale, foot_shapes=np.round(sh["foot"], 4).tolist(), car_shapes=np.round(sh["car"], 4).tolist(), streets=streets))

# ---- people
vb = shapely.box(x0 - 900, y0 - 900, x1 + 900, y1 + 900)
shapely.prepare(vb)
loc_ll = LXY + 0


def spot(z, person):
    """A steady spot for a person at a place, so that people do not stand on top of each other."""
    r = np.random.default_rng(int(person) * 100003 + int(z) + 17)
    s = 34 if z < o_pt else 9
    return loc_ll[z] + r.normal(0, s, 2).clip(-1.7 * s, 1.7 * s)


def path_xy(pieces, first, G):
    out_p, at = [], G.nodes[first]
    for e in pieces:
        p = g_xy(e)
        if ENDS[e, 0] == at:
            at = ENDS[e, 1]
        else:
            p, at = p[::-1], ENDS[e, 0]
        out_p.append(p if not out_p else p[1:])
    return np.concatenate(out_p)


def export(day):
    L, out_p = LEGS[day], []
    order = np.lexsort((L[:, 6], L[:, 0]))
    order = order[np.isin(L[order, 0].astype(int), PICK[day])]
    groups = np.split(order, np.flatnonzero(np.diff(L[order, 0])) + 1)
    for g in groups:
        person, kind, inc_ = int(L[g[0], 0]), int(L[g[0], 1]), int(L[g[0], 2])
        legs = []
        for r in g:
            mode, a, b, t0, mins, why_ = int(L[r, 3]), int(L[r, 4]), int(L[r, 5]), L[r, 6], L[r, 7], int(L[r, 8])
            if (day, r) in KEEP:
                pc, first, wk, tt = KEEP[day, r]
                p = path_xy(pc, first, WALK if wk else DRIVE)
                if mode == 0:
                    mins = tt
            else:
                if a < 0 or b < 0:
                    continue
                p = np.zeros((0, 2))
            if a >= 0 and (mode == 0 or person < len(R) and a < o_pt):
                p = np.concatenate([[spot(a, person)], p])
            if b >= 0 and (mode == 0 or person < len(R) and b < o_pt):
                p = np.concatenate([p, [spot(b, person)]])
            if len(p) < 2:
                continue
            if mode:  # only the part near the area is drawn; the clock is moved to match
                on = shapely.contains_xy(vb, *p.T)
                if not on.any():
                    continue
                s = np.r_[0, np.cumsum(np.hypot(*np.diff(p, axis=0).T))]
                i0, i1 = np.flatnonzero(on)[[0, -1]]
                i0, i1 = max(0, i0 - 1), min(len(p) - 1, i1 + 1)
                t0, mins = t0 + mins * s[i0] / max(s[-1], 1), mins * (s[i1] - s[i0]) / max(s[-1], 1)
                p = p[i0:i1 + 1]
                if len(p) < 2:
                    continue
            ll = np.round(lonlat(thin(p, 6 if mode == 0 else 12)) * 1e5).astype(int)
            legs.append([mode, round(float(t0), 1), round(float(t0 + max(mins, .3)), 1), why_, ll[0].tolist() + np.diff(ll, axis=0).ravel().tolist()])
        for i in range(1, len(legs)):  # estimates of walking time can overlap by a minute or two
            legs[i][1] = max(legs[i][1], legs[i - 1][2])
            legs[i][2] = max(legs[i][2], legs[i][1] + .3)
        if legs:
            out_p.append([kind, inc_, legs, int(person < len(R))])
    return out_p


for d in DAYS:
    ppl = export(d)
    # residents who stay home all day are people too
    write_json(SITE / f"people_{d}.json", dict(kinds=KINDS, modes=MODES, reasons=WHY, columns=["kind", "income group", "trips: mode, start, end (minutes after midnight), reason, path", "lives here"], stands_for=round(len(np.unique(LEGS[d][:, 0])) / max(len(ppl), 1)), people=ppl))
    log(d, "people shown", len(ppl), "legs", sum(len(p[2]) for p in ppl))

# ---- people in the area by hour
pres = {}
for d in DAYS:
    H, tab = HERE[d], np.zeros((4, 24))
    for kd, src, sign in ((0, 0, 1), (0, -1, -1), (1, 1, 1), (2, 2, 1), (2, -2, -1), (3, 3, 1)):
        x = H[H[:, 1] == src]
        for h in range(24):
            for shift in (0, 1440):
                tab[kd, h] += sign * (np.minimum(x[:, 3], h * 60 + 60 + shift) - np.maximum(x[:, 2], h * 60 + shift)).clip(0).sum() / 60
    pres[d] = {k_: np.round(tab[i], -2).astype(int).tolist() for i, k_ in enumerate(KINDS)}
    log(d, "people in the area at 3 am, 8 am, noon, 6 pm, 9 pm:", [int(tab[:, h].sum()) for h in (3, 8, 12, 18, 21)], {k_: int(tab[i, 12]) for i, k_ in enumerate(KINDS)})

def rings(g):
    gs = g.geoms if hasattr(g, "geoms") else [g]
    return [[[round(x, 5), round(y, 5)] for x, y in lonlat(shapely.get_coordinates(q.exterior.simplify(4)))] for q in gs if q.area > 2000]


names = SET["area_core"] if AREA == "core" else [n_ for n_ in HOODS if HOODS[n_].intersection(ZONE).area > .5 * HOODS[n_].area]
core = shapely.union_all([HOODS[n_] for n_ in SET["area_core"]]).bounds
walks = {d: LEGS[d][LEGS[d][:, 3] == 0] for d in DAYS}
top = {}
for d in DAYS:
    by = collections.defaultdict(list)
    for i, e in enumerate(SHOW):
        if NAMES[ATT[e, 5]] and ELEN[e] > 30:
            by[str(NAMES[ATT[e, 5]])].append(float(FLOW[d]["foot"][i].sum()))
    top[d] = [n_ for n_, _ in sorted(((n_, np.mean(sorted(v)[-6:])) for n_, v in by.items()), key=lambda x: -x[1])[:12]]
    log(d, "busiest streets on foot", top[d])
f_ = FLOW["weekday"]["foot"].sum((1, 2))
for i in np.argsort(-f_)[:400:25]:
    e = SHOW[i]
    x_, y_ = g_xy(e).mean(0)
    log("busy piece", int(f_[i]), str(NAMES[ATT[e, 5]]), "class", int(CLS[e]), next((n_ for n_, h_ in HOODS.items() if shapely.contains_xy(h_, x_, y_)), "?"), np.round(lonlat(np.array([[x_, y_]]))[0], 5).tolist())
SRC = json.loads((IN / "sources.json").read_text())
SRC["sources"] += [q_ for q_ in json.loads(pathlib.Path("data/counts/sources.json").read_text()) if q_["name"] not in {r_["name"] for r_ in SRC["sources"]}]
write_json(SITE / "meta.json", dict(area=AREA, area_name="Downtown and Midtown" if AREA == "core" else "City of Sacramento", built=SRC["read"], status="First draft, not tested", bounds=[round(float(v), 5) for v in lonlat(np.array([[x0, y0], [x1, y1]])).ravel()],
                                    core=[round(float(v), 5) for v in lonlat(np.array([core[:2], core[2:]])).ravel()], outline=rings(ZONE), hoods=[dict(name=n_.replace(" / Winn Park / Capital Avenue", ""), size=round(HOODS[n_].area / 1e6, 2), at=[round(float(v), 5) for v in lonlat(np.array([[HOODS[n_].representative_point().x, HOODS[n_].representative_point().y]]))[0]]) for n_ in names],
                                    present=pres, counts=count, checks=checks, busiest=top, transit_dates=T["dates"], income_groups=SET["income_groups"]))
write_json(SITE / "sources.json", SRC, indent=1)
for f in sorted(SITE.iterdir()):
    log(f.name, f"{f.stat().st_size / 1e6:.2f} MB")
