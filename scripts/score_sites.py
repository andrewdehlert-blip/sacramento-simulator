"""Step 3 (scoring). Likely customers and sales for all eleven business types at every storefront and lot.

python scripts/score_sites.py --fetch   downloads two public lists (needs GitHub Actions, see .github/workflows/sites.yml)
python scripts/score_sites.py           writes data/site/site_scores.json from files already in the project
python scripts/score_sites.py --vary    also moves each demand setting by 25% (writes data/model/score_vary.json for scripts/check_risk.mjs)

Customers come from simulated homes, jobs and passers-by, never from the 0 to 100 index. Race and ethnicity are never read.
Everything here is an estimate that has not been tested. The rules in plain words are in docs/SCORING.md.
"""
import collections
import copy
import csv
import datetime as dt
import hashlib
import io
import json
import math
import os
import pathlib
import re
import sys
import zipfile

from common import get, log, write_json

COMP = pathlib.Path("data/competitors_core.json")
CHHS = "https://data.chhs.ca.gov/dataset/46ffcbdf-4874-4cc1-92c2-fb715e3ad014/resource/7aed8063-cea7-4367-8651-c81643164ae0/download/tmpwya01y9s.csv"
CHHS_MAP = "https://gis.data.chhs.ca.gov/api/download/v1/items/db31b0884a074cff9260facb3f2ade45/csv?layers=0"
ECON = "https://www2.census.gov/programs-surveys/economic-census/data/2022/sector{s}/EC22{s}BASIC.zip"
NAICS = {"722515": ("72", "coffee and snack bars"), "713940": ("71", "fitness and recreation centers"), "445131": ("44", "convenience stores"),
         "812310": ("81", "coin laundries"), "811192": ("81", "car washes"), "812111": ("81", "barber shops"), "812112": ("81", "beauty salons"),
         "812199": ("81", "other personal care, massage and day spas included"), "624410": ("62", "child care services"), "611691": ("61", "exam preparation and tutoring")}
GEO = {"0500000US06067": "county", "1600000US0664000": "city"}


def fetch():
    """Licensed childcare centers with places and position, and 2022 sales by trade. No licensee, manager, phone or home provider is kept or logged."""
    out = json.loads(COMP.read_text()) if COMP.exists() else {}
    try:
        t = get(CHHS).content.decode("utf-8-sig", "replace")
        rows = [{k.strip().lower(): v for k, v in r.items() if k} for r in csv.DictReader(io.StringIO(t))]
        log("childcare columns", list(rows[0]), len(rows))
        keep = ("facility_number", "facility_name", "facility_zip", "facility_capacity", "facility_status", "file_date", "facility_type")
        rows = [{k: (r.get(k) or "").strip() for k in keep} for r in rows if "SACRAMENTO" in (r.get("county_name") or "").upper()]
        log("Sacramento County centers", len(rows), sorted({r["facility_status"] for r in rows}))
        where = {}
        try:
            g = csv.DictReader(io.StringIO(get(CHHS_MAP).content.decode("utf-8-sig", "replace")))
            log("map columns", g.fieldnames)
            low = {c.lower(): c for c in g.fieldnames}
            num = next(low[c] for c in low if re.search(r"fac.*(nbr|num|no)\b", c))
            lon = next(low[c] for c in low if c in ("x", "longitude", "fac_longitude", "lon", "long") or "longitude" in c)
            lat = next(low[c] for c in low if c in ("y", "latitude", "fac_latitude", "lat") or "latitude" in c)
            for r in g:
                where[r[num].lstrip("0").split(".")[0]] = (r[lon], r[lat])
            log("map rows", len(where))
        except Exception as e:
            log("childcare map file failed", type(e).__name__, str(e)[:200])
        cc, lost = [], 0
        for r in rows:
            if r["facility_status"].upper() not in ("LICENSED", "ON PROBATION"):
                continue
            p = where.get(r["facility_number"].lstrip("0"))
            try:
                x, y = float(p[0]), float(p[1])
                assert -122 < x < -121 and 38 < y < 39
            except Exception:
                x = y = None
                lost += 1
            person = re.match(r"^[A-Z'\- ]+, ", r["facility_name"])
            cc.append([None if person else r["facility_name"].title(), x and round(x, 5), y and round(y, 5), int(float(r["facility_capacity"] or 0)), r["facility_zip"][:5], r["facility_type"]])
        if lost > len(cc) / 2:  # a list without places is no use: keep the last good copy
            raise RuntimeError(f"{lost} of {len(cc)} centers have no position, so the last good list is kept")
        out["licensed_childcare"] = dict(source="California Community Care Licensing, Child Care Centers", url=CHHS, date=rows[0]["file_date"], columns=["name", "lon", "lat", "licensed places", "zip", "kind"], without_position=lost, rows=cc)
        log("licensed centers kept", len(cc), "without position", lost, "places", sum(c[3] for c in cc))
    except Exception as e:
        log("childcare list failed", type(e).__name__, str(e)[:300])
    found = {}
    for s in sorted({v[0] for v in NAICS.values()}):
        u = ECON.format(s=s)
        try:
            z = zipfile.ZipFile(io.BytesIO(get(u).content))
            n = max((i for i in z.infolist()), key=lambda i: i.file_size).filename
            head = None
            with z.open(n) as f:
                for line in io.TextIOWrapper(f, "latin-1"):
                    if head is None:
                        head = [c.strip('#" \n').upper() for c in line.split("|")]
                        log(s, n, head)
                        ci = next(i for i, c in enumerate(head) if c.startswith("NAICS") and not c.endswith(("_F", "LABEL", "_TTL")))
                        continue
                    if "US06067|" not in line and "US0664000|" not in line:
                        continue
                    v = [x.strip().strip('"') for x in line.split("|")]
                    g = next((GEO[x] for x in v[:12] if x in GEO), None)
                    if g and v[ci] in NAICS:
                        r = dict(zip(head, v))
                        found.setdefault(v[ci], []).append(dict(area=g, **{k: r[k] for k in r if re.match(r"(ESTAB|RCPTOT|EMP|PAYANN|TYPOP|TAXSTAT|FIRM)", k)}))
        except Exception as e:
            log("Economic Census failed", s, type(e).__name__, str(e)[:200])
    for k, r in sorted(found.items()):
        log(k, NAICS[k][1], json.dumps(r)[:900])
    out["economic_census_2022"] = dict(source="U.S. Census Bureau, 2022 Economic Census, places with staff", url=ECON, note="RCPTOT and PAYANN are in thousands of dollars", trades={k: dict(label=NAICS[k][1], rows=v) for k, v in found.items()})
    write_json(COMP, out, indent=0)


if __name__ == "__main__" and "--fetch" in sys.argv:
    fetch()
    sys.exit()

import numpy as np
from scipy.optimize import lsq_linear
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.spatial import cKDTree

IN, SITE, RES, MODEL = (pathlib.Path("data") / x for x in ("inputs", "site", "research", "model"))
J = lambda p: json.loads(pathlib.Path(p).read_text(encoding="utf-8"))
SET, SIM, COMPETE = J("data/score_settings.json"), J("data/settings.json"), J(COMP)
TYPES = list(SET["labels"])
COFFEE = TYPES[:3]
COST = {t: J(RES / f"costs_{t}.json") for t in TYPES}
LON0, LAT0 = -121.49, 38.575
KX, KY = 111320 * np.cos(np.radians(LAT0)), 110990.0
WALK_M_MIN = SIM["walk_km_per_hour"] * 1000 / 60
WEEKS = 52 / 12
m = lambda lon, lat: np.column_stack([(np.asarray(lon, float) - LON0) * KX, (np.asarray(lat, float) - LAT0) * KY])
BOX = (-121.65, 38.36, -121.13, 38.75)  # the area with mapped shops: the city plus at least 3 miles on every side

# ================================================================ sites


def sites():
    """Storefronts and lots with a position. Until the other helpers' files exist, rough stand-ins marked fixture."""
    if os.environ.get("SCORE_PLACES"):  # real shops to check the scores against, see scripts/score_openings.py
        return J(pathlib.Path(os.environ["SCORE_PLACES"]))["places"]
    out = []
    f = SITE / "storefronts.json"
    if f.exists():
        out += [s for s in J(f)["spaces"] if s.get("lat") is not None]
    f = SITE / "land.json"
    if f.exists():
        out += [s for s in J(f)["lots"] if s.get("lat") is not None and s.get("core")]
    if not out:
        f = pathlib.Path("tests/score_fixture_sites.json")
        out = J(f)["spaces"] + J(f)["lots"]
        log("no storefronts.json or land.json yet: using rough stand-ins from", f)
    return out


# ================================================================ streets
Z = np.load(IN / "net.npz")
NXY, ENDS, ATT, GPTR = m(*Z["xy"].T), Z["ends"], Z["attrs"], Z["gptr"]
_g = m(*Z["geo"].T)
_d = np.r_[0, np.hypot(*np.diff(_g, axis=0).T)]
_d[GPTR[:-1]] = 0
_c = np.cumsum(_d)
ELEN = np.maximum(_c[GPTR[1:] - 1] - _c[GPTR[:-1]], 1.0)
CLS, ONE, MPH, FOOT = ATT[:, 0], ATT[:, 1], ATT[:, 2], ATT[:, 4]
KMH = np.array([100, 80, 48, 42, 38, 32, 28, 15, 45] + [10] * 4)[CLS].astype(float)
KMH = np.where((MPH > 0) & (CLS < 9), MPH * 1.609 * np.where(CLS < 2, .95, np.where(CLS <= 3, .8, .62)), KMH)  # same speeds as scripts/simulate.py


class Graph:
    """Minutes along real streets. Rows are read towards the shop, so one-way streets count the way customers drive."""

    def __init__(self, use, t, oneway):
        e = np.flatnonzero(use)
        f, r = (e[ONE[e] >= 0], e[ONE[e] <= 0]) if oneway else (e, e)
        u, v, w = np.r_[ENDS[f, 0], ENDS[r, 1]], np.r_[ENDS[f, 1], ENDS[r, 0]], np.r_[t[f], t[r]]
        o = np.lexsort((w, v, u))
        u, v, w = u[o], v[o], w[o]
        k = (u != v) & np.r_[True, (np.diff(u) != 0) | (np.diff(v) != 0)]
        g = csr_matrix((w[k], (v[k], u[k])), shape=(len(NXY),) * 2)
        lab = connected_components(g, connection="strong")[1]
        self.nodes = np.flatnonzero(lab == np.bincount(lab).argmax())
        self.g = g[self.nodes][:, self.nodes].tocsr()
        self.tree = cKDTree(NXY[self.nodes])

    def minutes(self, shops, people, limit):
        s, ds = self.tree.query(shops)[1], self.tree.query(shops)[0]
        p, dp = self.tree.query(people)[1], self.tree.query(people)[0]
        out = np.empty((len(shops), len(people)), np.float32)
        for i in range(0, len(shops), 48):
            out[i:i + 48] = dijkstra(self.g, indices=s[i:i + 48], limit=limit)[:, p]
        return out + ((np.minimum(ds, 400)[:, None] + np.minimum(dp, 400)[None]) / WALK_M_MIN).astype(np.float32) * .5


# ================================================================ people, homes and jobs
C = np.load(IN / "census.npz")
BLK, BID = C["block"], C["block_id"]
BXY, BPOP = m(BLK[:, 0], BLK[:, 1]), BLK[:, 2]
bg_ids = np.array(sorted(i for i in C["b01001_id"] if len(i) == 12))
bgpos = {g: i for i, g in enumerate(bg_ids)}
BBG = np.array([bgpos.get(b[:12], -1) for b in BID])


def acs(t):
    """Table by block group; block groups with no figure take their tract's, shared equally (as in scripts/simulate.py)."""
    ids, v = C[t + "_id"], C[t]
    pos = {i: r for r, i in enumerate(ids)}
    per = collections.Counter(g[:11] for g in bg_ids)
    out = np.zeros((len(bg_ids), v.shape[1]))
    for i, g in enumerate(bg_ids):
        r = pos.get(g)
        if r is not None and np.isfinite(v[r]).all():
            out[i] = v[r]
        elif g[:11] in pos:
            out[i] = np.nan_to_num(v[pos[g[:11]]]) / per[g[:11]]
    return out


AGE, INC, CARS, EMP = (acs(t) for t in "b01001 b19001 b25044 b23025".split())
_ok = BBG >= 0
_w = np.where(_ok, np.maximum(BPOP, 0), 0)
_t = np.bincount(BBG[_ok], _w[_ok], len(bg_ids))
SHARE = np.where(_ok & (_t[BBG] > 0), _w / np.maximum(_t[BBG], 1e-9), 0)  # block's share of its block group
per_block = lambda v: v[BBG] * SHARE
HH = INC[:, 0]
INC_EDGE = np.array([0, 10, 15, 20, 25, 30, 35, 40, 45, 50, 60, 75, 100, 125, 150, 200, 300]) * 1000.0
_lim = np.array([0, *SET["income_fifth_limits"], 1e9])
_over = lambda a, b: np.maximum(0, np.minimum(INC_EDGE[1:], b) - np.maximum(INC_EDGE[:-1], a)) / np.diff(INC_EDGE)
FIFTH = np.column_stack([(INC[:, 1:17] * _over(_lim[i], _lim[i + 1])).sum(1) for i in range(5)])  # households by national income fifth
FIFTH = np.where(FIFTH.sum(1, keepdims=True) > 0, FIFTH / np.maximum(FIFTH.sum(1, keepdims=True), 1e-9), .2)
RENTERS, WITH_CAR = CARS[:, 8], CARS[:, 1] + CARS[:, 8] - CARS[:, 2] - CARS[:, 9]
UNDER5, SCHOOL = AGE[:, 2] + AGE[:, 26], AGE[:, 3:6].sum(1) + AGE[:, 27:30].sum(1)
EMPLOYED = (EMP[:, 3] + EMP[:, 5]) / np.maximum(EMP[:, 0], 1)
CARSHARE = np.where(HH > 0, WITH_CAR / np.maximum(CARS[:, 0], 1), .9).clip(0, 1)

_j = np.load(IN / "jobs.npz")
OD = _j["od"]
SECTOR_KIND = ["goods"] * 6 + ["retail_food_fun"] + ["goods"] + ["office"] * 5 + ["other"] + ["health_education"] * 2 + ["retail_food_fun"] * 2 + ["other"] + ["public_admin"]
_on = np.array([SIM["on_site_share_weekday"][k] for k in SECTOR_KIND])
SEC = np.zeros((len(BLK), 20))
SEC[_j["wac_block"]] = _j["wac"][:, 4:]
JOBS = SEC.sum(1)
ONSITE = np.where(JOBS > 0, (SEC * _on).sum(1) / np.maximum(JOBS, 1), .65)
inbox = lambda lon, lat: (lon > BOX[0]) & (lon < BOX[2]) & (lat > BOX[1]) & (lat < BOX[3])
INBOX = inbox(BLK[:, 0], BLK[:, 1])
WORKERS = np.bincount(OD[:, 0], OD[:, 2], len(BLK))
A = J(IN / "area.json")


def in_rings(p, rings):
    """Even-odd test, so holes stay holes."""
    x, y = p[:, 0], p[:, 1]
    c = np.zeros(len(p), bool)
    for r in rings:
        q = m(*np.array(r).T)
        for (x1, y1), (x2, y2) in zip(q, np.roll(q, -1, 0)):
            if y1 != y2:
                c ^= ((y1 > y) != (y2 > y)) & (x < (x2 - x1) * (y - y1) / (y2 - y1) + x1)
    return c


in_city = lambda p: np.logical_or.reduce([in_rings(p, r) for r in A["city"]])
CITYBLK = in_city(BXY)
_act = lambda k: BPOP[k].sum() + (JOBS * ONSITE)[k].sum()
CITY_SHARE = _act(CITYBLK) / _act(INBOX)  # share of the area's daily activity that is inside the city

# ================================================================ shops
P = J(IN / "places.json")


def brand(name, table, other=1.0):
    n = (name or "").lower()
    return next((v for k, v in table.items() if not k.startswith("_") and k in n), other)


NOT_COFFEE = re.compile(r"boba|tea\b|teas\b|t4|tea |yogurt|juice|kombucha|donut|frozen|ice|deli\b|pizza|cream|taco|takos|85|teaspoon|lounge|hui lau|cane corner|koala|tastea|wushiland|bambu|t%|ding |happy lemon|lazi|chewy|cerealism|creamery|cookies$|beach hut", re.I)
FANCY = re.compile(r"roast|temple|chocolate fish|old soul|philz|peet|naked|insight|pachamama|milka|mast |camellia|tiferet|identity|scorpio|tupelo|qamaria|sana.a|qisa|the mill|goodside|offbeat|burnside|haute|fourscore|shift coffee|cora |weatherstone|coffee works|xocolatl|c. ph|blueprint", re.I)
DRIVE_UP = re.compile(r"dutch bros|human bean|black rock|7 brew|scooter|bottoms up|java the hut|java detour", re.I)


def classify():
    """Every mapped rival: [name, lon, lat, group, {type: pull}, size, how sure, source]."""
    out, S = [], SET["shop_size"]
    x = SET["other_coffee_kind"]

    def put(q, group, kinds, size, sure, src="OpenStreetMap"):
        out.append(dict(name=q.get("name"), lon=q["lon"], lat=q["lat"], group=group, kinds=kinds, size=size, sure=sure, src=src))

    def coffee(q, src="OpenStreetMap"):
        n, full = q.get("name") or "", (q.get("name") or "") + " " + (q.get("brand") or "")
        size = brand(full, S["coffee"])
        if DRIVE_UP.search(full):
            return put(q, "coffee", dict(luxury_coffee=x, budget_coffee=x, drive_up_coffee=1), size, "sure", src)
        lane = q.get("drive_through") == "yes"
        if re.search("starbucks|dunkin", full, re.I):
            maybe = SET["untagged_chain_lane"] if not q.get("drive_through") and not (-121.516 < q["lon"] < -121.462 and 38.558 < q["lat"] < 38.589) else x
            return put(q, "coffee", dict(luxury_coffee=x, budget_coffee=1, drive_up_coffee=1 if lane else maybe), size, "likely", src)
        if NOT_COFFEE.search(n) and not re.search("coffee|roast|espresso", n, re.I):
            return None
        if FANCY.search(n):
            return put(q, "coffee", dict(luxury_coffee=1, budget_coffee=x, drive_up_coffee=1 if lane else x), size, "likely", src)
        put(q, "coffee", dict(luxury_coffee=.6, budget_coffee=.6, drive_up_coffee=1 if lane else x), size, "guess", src)

    def beauty(q, src="OpenStreetMap", kind=None):
        n, b = (q.get("name") or "").lower(), q.get("beauty") or ""
        hair = kind == "hair" or re.search(r"hair|barber|salon|cuts?\b|scissor|stylist|blowout", n) or "hair" in b.split(";")
        body = kind == "massage" or re.search(r"massage|day spa|facial|skin|wax|body|\bspa\b|healing", n) or re.search("spa|skin_care|massage|waxing|facial", b)
        if re.search(r"nail|brow|lash|tattoo|supply|sally|ulta|bath & body|tanning|sun\b|removery|jeweler", n) or b in ("nails", "tanning", "eyelash", "eyebrow"):
            return
        if hair and kind != "massage":
            put(q, "salon_barber", dict(salon_barber=1), 2 if "sola" in n else 1 if n else SET["unnamed_salon_size"], "guess" if not n else "sure" if kind else "likely", src)
        elif body:
            put(q, "spa", dict(spa=1), brand(n, S["spa"]), "sure" if kind else "likely", src)

    for q in P:
        a, s, l, n = q.get("amenity"), q.get("shop"), q.get("leisure"), (q.get("name") or "").lower()
        if a == "cafe" or s == "coffee" or a == "fast_food" and re.search("dunkin|coffee", n):
            coffee(q)
        elif l == "fitness_centre" or l == "sports_centre" and re.search("fitness|weight|crossfit|yoga|boxing|climbing", (q.get("sport") or "") + n):
            if not re.search("esports|gymnast|hoops|my gym|apartment|aka gym|chesapeake", n):
                put(q, "gym", dict(gym=1), brand(n, S["gym"]), "likely" if n else "guess")
        elif s == "convenience":
            put(q, "convenience_store", dict(convenience_store=1), brand(n, S["convenience_store"]), "sure")
        elif s == "alcohol":
            put(q, "convenience_store", dict(convenience_store=1), S["convenience_store"]["liquor"], "likely")
        elif s == "laundry" and not re.search("cleaner|company", n) and q.get("self_service") != "no":
            put(q, "laundromat", dict(laundromat=1), 1, "sure" if q.get("self_service") or re.search("laund|wash", n) else "likely")
        elif a == "car_wash" and "truck" not in n:
            t = S["car_wash"]
            put(q, "car_wash", dict(car_wash=1), t["_self_service"] if q.get("self_service") in ("yes", "only") else brand(n, t, t["_other"]), "sure")
        elif s == "hairdresser":
            beauty(q, kind="hair")
        elif s == "massage" or l == "spa":
            beauty(q, kind="massage")
        elif s == "beauty":
            beauty(q)
        elif a == "prep_school" or re.search("kumon|mathnasium|sylvan learning|huntington learning|tutor", n) and a != "school":
            put(q, "tutoring", dict(tutoring=1), brand(n, S["tutoring"]), "sure")
    # the City register's Downtown and Midtown shops that OpenStreetMap does not show
    have = collections.defaultdict(list)
    for o in out:
        have[o["group"]].append(m(o["lon"], o["lat"])[0])
    reg = 0
    for name, kind, lon, lat in COMPETE["register_core"]["rows"]:
        q, before = dict(name=name, lon=lon, lat=lat), len(out)
        dict(cafe=lambda: coffee(q, "City register"), hair_beauty=lambda: beauty(q, "City register", None if re.search("nail|spa|skin|wax|lash|brow", name or "", re.I) else "hair"),
             convenience=lambda: put(q, "convenience_store", dict(convenience_store=1), brand(name, S["convenience_store"]), "likely", "City register"),
             laundry=lambda: put(q, "laundromat", dict(laundromat=1), 1, "guess", "City register")).get(kind, lambda: None)()
        if len(out) > before:
            o = out[-1]
            near = have[o["group"]]
            twin = near and np.hypot(*(np.array(near) - m(lon, lat)[0]).T).min() < 25 and any(np.hypot(*(m(p["lon"], p["lat"])[0] - m(lon, lat)[0])) < 25 and _same(p["name"], name) for p in out[:-1] if p["group"] == o["group"])
            if twin:
                out.pop()
            else:
                reg += 1
    # childcare: the state's licensed centers only. Homes and infant-only licenses are left out
    lost = 0
    for name, lon, lat, cap, _, kind in COMPETE["licensed_childcare"]["rows"]:
        if kind not in ("DAY CARE CENTER", "SINGLE LICENSED CHILD CARE CENTER") or cap < 10:
            continue
        if lon is None or not inbox(lon, lat):
            lost += lon is None
            continue
        out.append(dict(name=name, lon=lon, lat=lat, group="childcare", kinds=dict(childcare=1), size=cap / 45, sure="sure", src="State license list"))
    return out, reg, lost


def _same(a, b):
    w = lambda t: set(re.findall(r"[a-z]{3,}", (t or "").lower())) - {"the", "and", "llc", "inc", "salon", "market", "coffee", "cafe", "barber", "shop", "hair"}
    return not a or not b or bool(w(a) & w(b)) or (a.lower() == b.lower())


SHOPS, FROM_REGISTER, CHILDCARE_LOST = classify()
SXY = m([s["lon"] for s in SHOPS], [s["lat"] for s in SHOPS])
SCITY = in_city(SXY)
SIZE = np.array([s["size"] for s in SHOPS], float)
PULL = np.array([[s["kinds"].get(t, 0) for t in TYPES] for s in SHOPS], float)  # shops x types
GROUP = np.array([s["group"] for s in SHOPS])
OWN = {t: (PULL[:, i] >= .5) for i, t in enumerate(TYPES)}
log("mapped rivals", len(SHOPS), dict(collections.Counter(GROUP)), "from the register", FROM_REGISTER)

SITES = sites()
QXY = m([s["lon"] for s in SITES], [s["lat"] for s in SITES])

# ================================================================ travel times
OCC = np.flatnonzero(INBOX & ((BPOP > 0) | (JOBS > 0)))


def times():
    key = hashlib.sha1(np.round(np.r_[SXY, QXY]).tobytes() + np.round(BXY[OCC]).tobytes()).hexdigest()[:12]
    f = MODEL / f"score_times_{key}.npz"
    if f.exists():
        z = np.load(f)
        return z["w"].astype(np.float32), z["d"].astype(np.float32), z["qw"], z["qd"]
    walk = Graph(FOOT == 1, ELEN / WALK_M_MIN, False)
    drive = Graph(CLS <= 8, ELEN / (KMH * 1000 / 60) + np.array([0, 0, .05, .06, .11, .15, .17, .2, .05] + [.2] * 4)[CLS], True)
    pts = np.concatenate([BXY[OCC], SXY])
    W = walk.minutes(np.r_[SXY, QXY], pts, 45)
    D = drive.minutes(np.r_[SXY, QXY], pts, 22)
    log("travel times along streets", W.shape)
    n, s = len(OCC), len(SHOPS)
    MODEL.mkdir(exist_ok=True)
    r = W[:, :n].astype(np.float16), D[:, :n].astype(np.float16), W[s:, n:], D[s:, n:]
    np.savez(f, w=r[0], d=r[1], qw=r[2], qd=r[3])
    return r[0].astype(np.float32), r[1].astype(np.float32), r[2], r[3]


TW, TD, QW, QD = times()
HOOD_CORE = np.logical_or.reduce([in_rings(np.r_[SXY, QXY], h["rings"]) for h in A["hoods"] if h["name"] in SIM["area_core"]])

# ================================================================ who passes on each street
ST = J(SITE / "streets.json")
_seg = [s for s in ST["streets"]]
_geo = []
for s in _seg:
    a = np.array(s[2], float).reshape(-1, 2)
    _geo.append(m(*(np.cumsum(a, 0) / 1e5).T))
SLEN = np.array([np.hypot(*np.diff(g, axis=0).T).sum() for g in _geo])
_n = np.maximum(1, np.ceil(SLEN / 60)).astype(int)  # a point at least every 60 m
PT_SEG = np.repeat(np.arange(len(_seg)), _n)


def along(g, n):
    d = np.r_[0, np.cumsum(np.hypot(*np.diff(g, axis=0).T))]
    t = (np.arange(n) + .5) / n * d[-1]
    return np.column_stack([np.interp(t, d, g[:, 0]), np.interp(t, d, g[:, 1])])


PT = np.concatenate([along(g, n) for g, n in zip(_geo, _n)])
PT_LEN = SLEN[PT_SEG] / _n[PT_SEG]
SCLS = np.array([s[1] for s in _seg])
FLOW = np.array([[s[3], s[5], s[7], s[9]] for s in _seg], float)
SHP = np.array([[s[4], s[6], s[8], s[10]] for s in _seg], int)
FSH, CSH = np.array(ST["foot_shapes"]), np.array(ST["car_shapes"])
LOW, MID = (np.array([s[i] for s in _seg], float) for i in (11, 12))
CAN_STOP = ~np.isin(SCLS, (0, 1, 8))  # nobody stops at a shop from a freeway or a ramp
PTREE = cKDTree(PT)
BLS = J("data/source_tests/bls_series.json")


def line(name, years):
    """Dollars a year per household in each income fifth. US figures."""
    return np.array([np.mean([float(BLS[f"CXU{name}LB01{q}M"][y]) for y in years]) for q in ("02", "03", "04", "05", "06")])


# ================================================================ the model
def budgets(t, S):
    """Dollars a year by home block for one type, before any correction."""
    c = S["spending"][t]
    by_fifth = line(c["line"], c["years"]) * np.array(c["share"])
    if t == "childcare":
        lean = np.sqrt(by_fifth / by_fifth.mean())
        kids = UNDER5 * .6 * EMPLOYED * S["childcare_center_share"]
        return per_block(kids * (FIFTH @ lean) * COST[t]["ticket"]["mid"] * 12), by_fifth
    each = FIFTH @ by_fifth
    who = dict(renters=RENTERS, with_car=WITH_CAR, school_children=SCHOOL).get(c.get("weight"))
    if who is None:
        return per_block(HH * each), by_fifth
    v = who * each
    return per_block(v * (HH * each).sum() / v.sum()), by_fifth  # same total, given to the households that use it


def pools(t, S):
    """One yearly budget split between home, work and the way. Nothing is counted twice."""
    b, by_fifth = budgets(t, S)
    b = np.where(INBOX, b, 0)
    ph, pw, pp = S["parts"][t]
    busy = np.minimum(1, WORKERS / np.maximum(per_block(HH), 1e-9)) * (per_block(HH) > 0)
    send = np.where(WORKERS > 0, b * pw * busy / np.maximum(WORKERS, 1), 0)  # dollars per worker
    w = OD[:, 1]
    ok = w >= 0
    dollars = send[OD[:, 0]] * OD[:, 2]
    on = np.where(ok, ONSITE[np.maximum(w, 0)], .65)
    work = np.bincount(w[ok], (dollars * on)[ok], len(BLK))
    back = np.bincount(OD[:, 0], dollars * (1 - on), len(BLK))  # working from home: spent near home
    home = b * ph + b * pw - send * WORKERS + back
    away = (dollars * on)[~ok].sum() + work[~INBOX].sum()
    return dict(total=b.sum(), home=home[OCC], work=work[OCC], passing=b.sum() * pp * CITY_SHARE, away=away + b.sum() * pp * (1 - CITY_SHARE), by_fifth=by_fifth)


def pull_of(rows, t, S):
    """How much each shop or site (rows of the travel tables) attracts each block, for pool t."""
    core = HOOD_CORE[rows]
    park = np.where(core, S["park_minutes"]["core"], S["park_minutes"]["elsewhere"])[:, None]
    w, d = TW[rows], TD[rows] + park
    b = S["travel_minutes"][t]
    if t in S["car_only"]:
        return np.exp(-(TD[rows] + 1) / b) * CARSHARE[BBG[OCC]][None]
    bus = S["no_car_extra"]
    c = CARSHARE[BBG[OCC]][None]
    return c * np.exp(-np.minimum(w, d) / b) + (1 - c) * np.exp(-np.minimum(w, bus["minutes"] + bus["times"] * TD[rows]) / b)


def passers(t, S, by_fifth):
    """Buying power passing each street point: people x meters x hours open x income."""
    h = S["open_hours"].get(t)
    foot = S["on_foot"].get(t)
    if h is None or S["parts"][t][2] == 0:
        return None
    h = np.array(h, float)
    day = np.array([5 / 7, 2 / 7])
    f = (FLOW[:, 0] * (FSH[SHP[:, 0]] @ h) * day[0] + FLOW[:, 1] * (FSH[SHP[:, 1]] @ h) * day[1])
    c = (FLOW[:, 2] * (CSH[SHP[:, 2]] @ h) * day[0] + FLOW[:, 3] * (CSH[SHP[:, 3]] @ h) * day[1]) * CAN_STOP
    g = np.array([by_fifth[:2].mean(), by_fifth[2:4].mean(), by_fifth[4]])
    lo, mi = np.where(LOW < 0, 40, LOW) / 100, np.where(MID < 0, 35, MID) / 100
    f = f * (np.column_stack([lo, mi, 1 - lo - mi]) @ (g / g.mean()))
    return (f[PT_SEG] * PT_LEN, foot), (c[PT_SEG] * PT_LEN, 1 - foot)


def near_points(xy, sigma):
    n = PTREE.query_ball_point(xy, sigma * 4)
    r = np.repeat(np.arange(len(xy)), [len(i) for i in n])
    c = np.concatenate([np.array(i, int) for i in n]) if len(r) else np.zeros(0, int)
    return csr_matrix((np.exp(-np.hypot(*(PT[c] - xy[r]).T) / sigma), (r, c)), shape=(len(xy), len(PT)))


_near = {}


def near(what, sigma):
    if (what, sigma) not in _near:
        _near[what, sigma] = near_points(SXY if what == "shops" else QXY, sigma)
    return _near[what, sigma]


def leak_constant(M, D, want):
    """The pull of 'no shop at all' that makes the wanted share of the money leak."""
    lo, hi = 1e-9, 1e4
    for _ in range(60):
        k = math.sqrt(lo * hi)
        lo, hi = (k, hi) if (M * k / (k + D)).sum() < want * M.sum() else (lo, k)
    return k


BUILD = J(RES / "building_costs.json") if (RES / "building_costs.json").exists() else {}


def small_build(site, t):
    """A new building on bare land, next to the usual size. A hut serves as many cars as a bigger one; a car wash goes by its bays.
    Where the zone requires a bigger building (min_building_sqft), the shop uses it, up to the biggest size its type runs at."""
    if t in SET["small_build_size"]:
        return SET["small_build_size"][t]
    b, q = BUILD.get(t, {}).get("small_build"), COST[t]["size_sqft"]
    return min(max(b["building_sqft"]["mid"], site.get("min_building_sqft") or 0), q["high"]) / q["mid"] if b else 1.0


def size_of(site, t):
    q = COST[t]["size_sqft"]
    if site["kind"] == "land":
        return small_build(site, t)
    if not site.get("sqft"):
        return 1.0
    return float(np.clip(site["sqft"], q["low"], q["high"])) / q["mid"]


def _typical(t):
    """Yearly sales of a usual shop. For a salon, what clients spend there with its chairs four fifths full."""
    c = COST[t]
    if t != "salon_barber":
        return c["typical_annual_sales_per_shop"]["mid"]
    d = c["client_demand"]
    return c["capacity"]["mid"] * .8 * d["client_visits_per_chair_per_week"]["mid"] * 52 * d["ticket"]["mid"]


def run(S):
    """Sales of every mapped shop today, and of a new shop at every site. Dollars a year."""
    ns, nq = len(SHOPS), len(SITES)
    qrows = np.arange(ns, ns + nq)
    res = {}
    kernel = {}
    today = {p: np.zeros(ns) for p in TYPES}  # by the pool the money comes from
    keep = {}
    for p in TYPES:
        i = TYPES.index(p)
        idx = np.flatnonzero(PULL[:, i] > 0)
        pull = PULL[idx, i] * SIZE[idx]
        pl = pools(p, S)
        L = S["leaks"][p]
        K = (pull_of(idx, p, S) * pull[:, None]).astype(np.float32)
        D = K.sum(0, dtype=np.float64)
        chan, leak = [], 0
        for name in ("home", "work"):
            M = pl[name]
            if M.sum() <= 0:
                continue
            k0 = leak_constant(M, D, L)
            today[p][idx] += K @ (M / (k0 + D))
            leak += (M * k0 / (k0 + D)).sum()
            chan.append((name, M, k0))
        way = passers(p, S, pl["by_fifth"])
        ways = []
        if way:
            for (power, part), sig in zip(way, (S["detour_meters"]["foot"], S["detour_meters"]["car"])):
                if part <= 0:
                    continue
                money = pl["passing"] * part
                N = near("shops", sig)[idx].multiply(pull[:, None]).tocsr()
                DP = np.asarray(N.sum(0)).ravel()
                e = N @ (power / (1 + DP))
                E0 = e.sum() * L / (1 - L)
                today[p][idx] += money * e / (e.sum() + E0)
                leak += money * E0 / (e.sum() + E0)
                ways.append((money, power, N, DP, e, E0, sig))
        gap_ = pl["total"] - today[p].sum() - leak - pl["away"]
        assert abs(gap_) < 1e-6 * pl["total"], (p, "money lost or counted twice", gap_)
        keep[p] = (idx, K, D, chan, ways)
        res[p] = dict(budget=pl["total"], leak=leak, away=pl["away"], sold=today[p].sum())
    # What a usual-size independent sells in the model, against the cost file. Where they differ by more than a quarter, the
    # budget itself is corrected, so the money still adds up. The three kinds of coffee share customers: solved together.
    # A chain can be two kinds at once (a Starbucks with a lane), so each shop's place is judged as if one usual independent stood there.
    def _usual(t, p, base):
        return float((today[p][base] / (SIZE[base] * PULL[base, TYPES.index(p)])).mean()) * (1.0 if p == t else S["other_coffee_kind"])

    raw, goal, times_, after = {}, {}, {}, {}
    for t in TYPES:
        typical = _typical(t)
        base = OWN[t] & SCITY
        raw[t] = float(sum(_usual(t, p, base) for p in (COFFEE if t in COFFEE else [t])))
        goal[t] = typical if abs(raw[t] / typical - 1) > S["correct_when_off_by"] else raw[t]
    for group in [COFFEE] + [[t] for t in TYPES[3:]]:
        a = np.array([[_usual(t, p, OWN[t] & SCITY) for p in group] for t in group])
        g = np.array([goal[t] for t in group])
        assert np.isfinite(a).all(), (group, "no shops of this kind have a position, check data/competitors_core.json")
        f = lsq_linear(a / g[:, None], np.ones(len(g)), bounds=S["budget_correction_limits"] if len(g) > 1 else (0, np.inf)).x  # the closest match that keeps every budget sensible
        times_.update(zip(group, f))
        after.update(zip(group, a @ f))
    for p in TYPES:
        today[p] *= times_[p]
        res[p] = {k: v * times_[p] for k, v in res[p].items()}
    sold = sum(today.values())
    out = {}
    for t in TYPES:
        own, base = OWN[t], OWN[t] & SCITY
        group = COFFEE if t in COFFEE else [t]
        new = np.zeros((nq, 3))  # home, work, passing
        new1 = np.zeros(nq)
        lose = np.zeros((nq, ns))
        for power1 in (False, True):  # the real size, then the usual size (for the gap)
            sz = np.array([1.0 if power1 else size_of(s, t) ** S["size_power"] for s in SITES])
            for p in group:
                x = 1.0 if p == t else S["other_coffee_kind"]
                idx, K, D, chan, ways = keep[p]
                if (p,) not in kernel:
                    kernel[p,] = pull_of(qrows, p, S).astype(np.float32)
                if t in S["car_only"] or p not in S["car_only"]:
                    a = kernel[p,] * (sz * x)[:, None]
                for name, M, k0 in chan:
                    q = M * times_[p] * a / (k0 + D + a)
                    if power1:
                        new1 += q.sum(1)
                    else:
                        new[:, 0 if name == "home" else 1] += q.sum(1)
                        lose[:, idx] += (q / (k0 + D)) @ K.T
                for money, power, N, DP, e, E0, sig in ways:
                    money = money * times_[p]
                    B = near("sites", sig).multiply((sz * x)[:, None]).tocsr()
                    for r in range(nq):
                        j, v = B.indices[B.indptr[r]:B.indptr[r + 1]], B.data[B.indptr[r]:B.indptr[r + 1]]
                        mine = (power[j] * v / (1 + DP[j] + v)).sum()
                        cut = N[:, j] @ (power[j] * (1 / (1 + DP[j]) - 1 / (1 + DP[j] + v)))
                        tot = e.sum() - cut.sum() + mine + E0
                        if power1:
                            new1[r] += money * mine / tot
                        else:
                            new[r, 2] += money * mine / tot
                            lose[r, idx] += money * (e / (e.sum() + E0) - (e - cut) / tot)
        usual = float(np.median(sold[base])) if base.sum() >= S["gap_needs_shops"] else None
        out[t] = dict(new=new, gap=None if usual is None else (new1 / usual - 1) * 100, lose=lose, factor=float(after[t] / raw[t]), after=float(after[t]), budget_factor=float(times_[t]), raw=raw[t], typical=_typical(t), shops=int(own.sum()), shops_city=int(base.sum()))
    return out, res, sold


# ================================================================ from demand to customers and sales
def cap(site, t):
    """Most customers a month that a space of this size can serve."""
    c, z = COST[t], min(1.6, small_build(site, t)) if site["kind"] == "land" else 1.0 if not site.get("sqft") else min(1.6, site["sqft"] / COST[t]["size_sqft"]["mid"])
    k = c["capacity"]["mid"]
    if t in COFFEE + ["convenience_store"]:
        return k * c["staffing"]["open_hours_per_week"]["mid"] * WEEKS
    if t == "car_wash":
        return k * 112 * WEEKS * (z if site["kind"] == "land" else 1)
    return k * z * dict(childcare=.92, salon_barber=.95).get(t, 1)


def customers_and_sales(site, t, demand, typical, S):
    """Low, middle and high per month. `demand` is dollars a year."""
    c = COST[t]
    y = c["typical_annual_sales_per_shop"]
    lo = float(np.clip(y["low"] / y["mid"], *S["sales_range"]["low"]))
    hi = float(np.clip(y["high"] / y["mid"], *S["sales_range"]["high"]))
    tick, top = c["ticket"]["mid"], cap(site, t)
    if t == "salon_barber":
        b = S["renters_bring_clients"]
        mid = c["capacity"]["mid"] * .8 * min(1.6, size_of(site, t)) * (b + (1 - b) * demand / typical)
    else:
        mid = demand / 12 / tick
    most = tick * math.sqrt(c["ticket"]["high"] / tick)
    n = [min(top, mid * f) for f in (lo, 1, hi)]
    s = [n[0] * tick, n[1] * tick, min(mid * hi * tick, top * most)]
    return n, s, top * most


def street_of(site, q):
    """The street the address names, if it is close; else the nearest busy one."""
    d, i = PTREE.query(q, k=60)
    seg = PT_SEG[i]
    want = re.sub(r"^\W*[\d\-]+\s+|,.*$", "", site.get("address") or "").strip().lower()
    names = [ST["names"][_seg[s][0]].lower() for s in seg]
    k = [j for j in range(len(seg)) if want and d[j] < 130 and names[j] and (names[j].startswith(want[:9]) or want.startswith(names[j][:9]))]
    if not k:
        k = [j for j in range(len(seg)) if d[j] < max(45, d[0] + 10) and SCLS[seg[j]] <= 7] or [0]
    return seg[k[0]]


HELP = {
    "office": (lambda q: q.get("office"), "offices|coworking|employers"), "gym": (lambda q: q.get("leisure") in ("fitness_centre", "dance"), "gyms|gym|dance|yoga"),
    "books": (lambda q: q.get("shop") == "books", "bookshops"), "clothes": (lambda q: q.get("shop") in ("clothes", "boutique", "shoes", "jewelry", "gift"), "boutique|clothing"),
    "park": (lambda q: q.get("leisure") == "park", "parks"), "college": (lambda q: q.get("amenity") in ("college", "university"), "colleges"), "hospital": (lambda q: q.get("amenity") == "hospital", "hospitals"),
    "government": (lambda q: q.get("amenity") in ("townhall", "courthouse") or q.get("office") == "government", "government"), "school": (lambda q: q.get("amenity") == "school", "school"),
    "fuel": (lambda q: q.get("amenity") == "fuel", "gas station"), "grocery": (lambda q: q.get("shop") == "supermarket", "grocery"), "discount": (lambda q: q.get("shop") == "variety_store", "discount"),
    "food": (lambda q: q.get("amenity") in ("fast_food", "restaurant"), "fast food|restaurants"), "cafe": (lambda q: q.get("amenity") == "cafe", "coffee shop|cafe|coffee shops"),
    "bar": (lambda q: q.get("amenity") in ("bar", "pub"), "bars"), "hotel": (lambda q: q.get("tourism") == "hotel", "hotel"), "clinic": (lambda q: q.get("amenity") in ("clinic", "doctors", "dentist"), "medical|dentist|therapy"),
    "salon": (lambda q: q.get("shop") in ("hairdresser", "beauty"), "hair salon|nail salon"), "convenience": (lambda q: q.get("shop") == "convenience", "convenience"),
    "auto": (lambda q: q.get("shop") in ("car_parts", "tyres", "car_repair"), "auto parts|repair"), "laundry": (lambda q: q.get("shop") == "laundry", "laundromats"),
}


def tri(x):
    return None if not isinstance(x, dict) or x.get("mid") is None else [x["low"], x["mid"], x["high"], x["status"]]


def together(lines):
    """Add cost lines that only partly move together (assumed half), so the ends are not all lows or all highs."""
    lines = [x for x in lines if x]
    mid = sum(x[1] for x in lines)
    s = [math.sqrt(.5 * sum(v) ** 2 + .5 * sum(a * a for a in v)) for v in ([x[1] - x[0] for x in lines], [x[2] - x[1] for x in lines])]
    st = "assumed" if any(x[3] == "assumed" for x in lines) else "estimated"
    return [round(mid - s[0]), round(mid), round(mid + s[1]), st]


def type_file(t, S, r, res):
    """Everything js/risk.js needs about one type, each figure as [low, middle, high, status]."""
    c, W = COST[t], J(RES / "wages.json")
    pay = {o["soc"]: o["hourly_median"]["mid"] for o in W["occupations"] if o["hourly_median"]["mid"]}
    least = W["minimum_wage"]["california_2027"]["mid"]
    roles = []
    for q in c["staffing"]["roles"]:
        w = pay.get(q["bls_soc"])
        open_ = t in S["unlicensed_roles"] and q["title"] in S["unlicensed_roles"][t] or t not in S["unlicensed_roles"]
        roles.append(dict(title=q["title"], hours=tri(q["hours_per_week"]), wage=round(max(least, w or S["wages"]["missing_hourly"][q["bls_soc"]]), 2), wage_status="measured" if w else "assumed", license=not open_))
    tax, comp = W["employer_payroll_taxes"]["combined_estimate"], W["workers_compensation"]["planning_default_all_types"]
    s = c["startup"]
    lines = {k: tri(v) for k, v in s.items() if tri(v)}
    b = None
    if BUILD.get(t, {}).get("small_build"):
        b = {k: (tri(v) if isinstance(v, dict) else v) for k, v in {**BUILD[t]["small_build"], **BUILD.get("_land", {})}.items()}
        b["equipment_times"] = "by size" if t not in list(S["small_build_size"]) + COFFEE + ["convenience_store"] else S["small_build_size"].get(t, 1)
    rents = J(RES / "market_rents.json")
    ours = rents["our_listings_sample"]
    f = lambda k: [ours[k]["low"], ours[k]["mid"], ours[k]["high"], "assumed"]
    y = c["typical_annual_sales_per_shop"]
    econ = {"luxury_coffee": ["722515"], "budget_coffee": ["722515"], "drive_up_coffee": ["722515"], "gym": ["713940"], "convenience_store": ["445131"], "laundromat": ["812310"], "car_wash": ["811192"],
            "salon_barber": ["812111", "812112"], "spa": ["812199"], "childcare": ["624410"], "tutoring": ["611691"]}[t]
    n = d = 0
    for k in econ:
        for q in COMPETE["economic_census_2022"]["trades"].get(k, {}).get("rows", []):
            if q["area"] == "county" and q.get("TAXSTAT", "00") == "00":
                n, d = n + int(q["ESTAB"]), d + int(q["RCPTOT"]) * 1000
    reg = register(t)
    if t == "drive_up_coffee":
        reg["note"] = "OpenStreetMap does not say whether most Starbucks have a car lane, so outside Downtown and Midtown an unmarked one counts as half a rival"
    if r["budget_factor"] < .5:
        reg["note"] = "The money people spend is more than twice what the mapped shops would need, so shops are probably missing from the map"
    return {
        "label": S["labels"][t], "customer_word": S["customer_word"][t], "by_car": t in S["minutes_by_car_for_rivals"], "may_miss_shops": reg["share_not_mapped"] is None or reg["share_not_mapped"] > .15 or t == "drive_up_coffee" or bool(r["budget_factor"] < .5), "mapping": reg,
        "building": b, "definition": c["definition"], "size_sqft": tri(c["size_sqft"]), "needs_pad": t in S["car_only"], "yard_sqft": 3375 if t == "childcare" else None,
        "startup": {k: v for k, v in lines.items() if not k.startswith("tenant_improvements") and v[2] > 0}, "fit_out_ready": lines["tenant_improvements_second_gen"], "fit_out_shell": lines["tenant_improvements_plain_shell"],
        "months_to_open": tri(c["months_signing_to_open"]), "months_to_mature": tri(c["months_to_mature_sales"]), "variable_share": tri(c["variable_cost_share_of_sales"]), "other_fixed": tri(c["monthly_other_fixed"]),
        "roles": roles, "payroll_load": [round(tax["low"] + comp["low"] / 100, 4), round(tax["mid"] + comp["mid"] / 100, 4), round(tax["high"] + comp["high"] / 100, 4), "assumed"], "wage_growth": [*S["wages"]["growth_since_2025"], "assumed"], "minimum_wage": least,
        "ticket": tri(c["ticket"]), "typical_monthly_sales": [round(y["low"] / 12), round(y["mid"] / 12), round(y["high"] / 12), y["status"]], "suits": S["suits"][t],
        "market": {"core": f("downtown_midtown_nnn"), "elsewhere": f("rest_of_city_nnn"), "extra": [*(rents["nnn_charges"]["typical"][k] for k in ("low", "mid", "high")), "estimated"]},
        "risk": S["risk"], "biggest_risks": c["biggest_risks"], "lease_notes": c["lease_notes"],
        "check": {"model_sales_per_shop_before": round(r["raw"]), "typical_sales_per_shop": round(r["typical"]), "model_sales_per_shop_after": round(r["after"]), "still_off_by": round(r["after"] / r["typical"] - 1, 2), "correction": round(r["factor"], 3), "budget_correction": round(r["budget_factor"], 3), "county_average_2022": round(d / n) if n and d else None, "county_places_2022": n or None,
                  "note": "Clients' spending, not chair rent" if t == "salon_barber" else "The county average covers all sizes and chains, so it is higher than a small independent shop"},
        "shops_mapped": r["shops"], "shops_mapped_city": r["shops_city"], "budget": {k: round(v) for k, v in res[t].items()}}


_reg = J("data/checks/businesses-2026-12-31.json")["records"]


def register(t):
    """How many active City register records of this kind have no match on the map. An upper limit: many are homes, trainers or single chairs."""
    g = "coffee" if t in COFFEE else t
    if t == "childcare":
        n = sum(1 for r in COMPETE["licensed_childcare"]["rows"] if r[5] in ("DAY CARE CENTER", "SINGLE LICENSED CHILD CARE CENTER") and r[3] >= 10)
        return dict(list="State license list, Sacramento County", listed=n, not_mapped=CHILDCARE_LOST, share_not_mapped=round(CHILDCARE_LOST / n, 3))
    k = [r for r in _reg if g in r["types"] and r["status"] == "Active"]
    here = int(((GROUP == g) & SCITY).sum())
    if not k:
        return dict(list="The City register has no such category", listed=None, not_mapped=None, share_not_mapped=None, mapped_in_city=here)
    lost = max(0, len(k) - here)
    return dict(list="City register, active on 2026-12-31", listed=len(k), not_mapped=lost, share_not_mapped=round(lost / len(k), 3), mapped_in_city=here)


def write(S):
    """Score every site and save data/site/site_scores.json."""
    out, res, sold = run(S)
    used, table = {}, []

    def shop(i):
        if i not in used:
            s = SHOPS[i]
            used[i] = len(table)
            table.append([s["name"] or f"Unnamed {S['labels'][s['group']].lower() if s['group'] in S['labels'] else 'coffee shop'}", s["group"], round(s["lon"], 5), round(s["lat"], 5)])
        return used[i]

    hp = [(k, q) for q in P for k, (f, _) in HELP.items() if q.get("name") and f(q)]
    hxy, hk = m([q["lon"] for _, q in hp], [q["lat"] for _, q in hp]), np.array([k for k, _ in hp])
    want = {t: [k for k, (_, w) in HELP.items() if any(re.search(rf"\b({w})\b", h) for h in COST[t]["helpful_neighbors"])] for t in TYPES}
    htree = cKDTree(hxy)

    def helper(i):
        k = ("h", hp[i][1]["id"])
        if k not in used:
            q = hp[i][1]
            used[k] = len(table)
            table.append([q["name"], hp[i][0], round(q["lon"], 5), round(q["lat"], 5)])
        return used[k]

    def a_day(t, n, parts, seg):
        """People on a typical weekday and Saturday. 21.7 weekdays, 4.35 Saturdays and 4.35 Sundays add back to the month."""
        d = S["daily"][t]
        k = 2 if t in ("drive_up_coffee", "car_wash") else 0
        street = float(np.clip(FLOW[seg, k + 1] / max(FLOW[seg, k], 1), .3, 2))
        sat = 0 if d["home"] == 0 else parts[0] * d["home"] + parts[1] * S["daily"]["work_saturday"] + parts[2] * street
        wk = np.array(n) * d.get("visits_a_month", 1) / (21.7 + 4.35 * sat * (1 + d["sunday"]))
        return dict(weekday=[round(float(x)) for x in wk], saturday=[round(float(x * sat)) for x in wk])

    rows = {}
    for r, s in enumerate(SITES):
        seg = street_of(s, QXY[r])
        d, i = htree.query(QXY[r], k=250)
        close = i[d * 1.27 / WALK_M_MIN <= 5]
        rows[s["id"]] = o = {}
        for t in TYPES:
            u = out[t]
            tot = u["new"][r].sum()
            n, sales, top = customers_and_sales(s, t, tot, u["typical"], S)
            w = (QD if t in S["minutes_by_car_for_rivals"] else QW)[r].copy()
            w[~OWN[t]] = np.inf
            k = np.argsort(w, kind="stable")[:60]
            five, ten = [int(j) for j in k if w[j] <= 5], [int(j) for j in k if 5 < w[j] <= 10]
            lost = u["lose"][r]
            top5 = [int(j) for j in np.argsort(-lost, kind="stable")[:5] if lost[j] > .005 * tot]
            o[t] = dict(customers=[round(x, 1) if x < 100 else round(x) for x in n], daily=a_day(t, n, u["new"][r] / tot, seg), sales=[round(x) for x in sales], most_sales=round(top), demand=round(tot / 12), parts=dict(zip(("home", "work", "passing"), [round(float(x), 3) for x in u["new"][r] / tot])),
                        gap=None if u["gap"] is None else round(float(u["gap"][r])), walkers=round(float(FLOW[seg, 0])), cars=round(float(FLOW[seg, 2]) * S["cars_correction"]),
                        compete5=[shop(j) for j in five[:25]], compete10=[shop(j) for j in ten[:25]], more10=max(0, int((w <= 10).sum()) - len(five[:25]) - len(ten[:25])),
                        helpers=[helper(j) for j in [j for j in close if hk[j] in want[t]][:8]], takes_from=[[shop(j), round(float(lost[j] / tot), 3)] for j in top5])
    fixture = any("fixture" in str(s.get("note", "")) for s in SITES)
    doc = dict(made=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), status="not tested", fixture=fixture,
               about="Estimates, not financial advice. Not tested yet. walkers and cars are simulated, weekday, untested; cars run low. compete5 and compete10 do not overlap: within 5 minutes, then 5 to 10. gap is percent, under 20 is not a gap. sales are dollars a month once the shop is known.",
               columns=dict(shops=["name", "kind", "lon", "lat"], figures=["low", "middle", "high", "status"]), sources=["OpenStreetMap contributors (ODbL)", "City of Sacramento business register", "California Community Care Licensing", "US Census", "US Bureau of Labor Statistics"],
               types={t: type_file(t, S, out[t], res) for t in TYPES}, shops=table, sites=rows)
    write_json(SITE / "site_scores.json", doc)
    log("wrote", SITE / "site_scores.json", f"{(SITE / 'site_scores.json').stat().st_size / 1e6:.2f} MB", len(rows), "sites", "FIXTURE sites" if fixture else "")
    for t in TYPES:
        c, u = doc["types"][t]["check"], out[t]
        g = u["gap"]
        log(f"{t:18s} shops {u['shops']:4d} city {u['shops_city']:4d}  model/shop {c['model_sales_per_shop_before']:>9,}  typical {c['typical_sales_per_shop']:>9,}  after {c['model_sales_per_shop_after']:>9,} x{c['correction']:<6} budget x{c['budget_correction']:<6} county avg {c['county_average_2022'] or 0:>9,}"
            f"  new shop {np.median(u['new'].sum(1)):>9,.0f}  gap {'none' if g is None else f'{np.percentile(g, 10):.0f} {np.median(g):.0f} {np.percentile(g, 90):.0f}'}  budget {res[t]['budget'] / 1e6:.0f}M")
    return doc


def demand_variants(S):
    """Move each demand setting down and up by 25%. The three parts keep adding to 1."""
    for name, change in {
        "spending shares": lambda s, f, t: s["spending"][t].update(share=[x * f for x in s["spending"][t]["share"]]),
        "home, work and passing split (home)": lambda s, f, t: s["parts"].update({t: (lambda p: [p[0] * f, *(x * (1 - min(1, p[0] * f)) / max(1e-9, 1 - p[0]) for x in p[1:])] if 0 < p[0] < 1 and p[0] * f < 1 else p)(s["parts"][t])}),
        "money that leaks away": lambda s, f, t: s["leaks"].update({t: s["leaks"][t] * f}),
        "how far people travel": lambda s, f, t: s["travel_minutes"].update({t: s["travel_minutes"][t] * f}),
        "how far people go off their way": None, "pull of big brands": None, "pull of other coffee kinds": None, "parking minutes": None,
    }.items():
        for f in (.75, 1.25):
            s = copy.deepcopy(S)
            if change:
                for t in TYPES:
                    change(s, f, t)
            elif name.startswith("how far people go"):
                s["detour_meters"] = {k: v * f if isinstance(v, (int, float)) else v for k, v in s["detour_meters"].items()}
            elif name.startswith("pull of other"):
                s["other_coffee_kind"] *= f
            elif name.startswith("parking"):
                s["park_minutes"] = {k: v * f for k, v in s["park_minutes"].items()}
            yield name, f, s


if __name__ == "__main__":
    doc = write(SET)
    if "--vary" in sys.argv:
        global_size, base_pull = SIZE.copy(), PULL.copy()
        out = []
        for name, f, s in demand_variants(SET):
            if name == "pull of big brands":
                SIZE = np.where((global_size > 1) & (GROUP != "childcare"), 1 + (global_size - 1) * f, global_size)
            if name == "pull of other coffee kinds":
                PULL = np.where(base_pull == SET["other_coffee_kind"], s["other_coffee_kind"], base_pull)
            o = run(s)[0]
            SIZE, PULL = global_size, base_pull
            out.append(dict(name=name, times=f, sites={q["id"]: {t: (lambda r: dict(customers=r[0], sales=r[1], most_sales=r[2]))(customers_and_sales(q, t, o[t]["new"][i].sum(), o[t]["typical"], s)) for t in TYPES} for i, q in enumerate(SITES)}))
            log("varied", name, f)
        write_json(MODEL / "score_vary.json", out)
