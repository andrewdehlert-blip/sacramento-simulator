"""Place the City's own car counts on real street pieces, and compare simulated cars with them.

`place_counts` reads data/inputs/traffic_counts.json and finds, for each row, the block of the counted street between its two
cross streets (or the approach to one cross street). A block counts as one place. For each place it returns the average daily cars
in both directions, and the street pieces that a line drawn across the street would cut: one piece on an ordinary street, two on a
divided road, which OpenStreetMap draws as two one-way pieces. Counted and simulated cars are then for the same spot.

Run alone for a report on the placing: python scripts/car_counts.py
"""
import collections
import json
import pathlib
import re

import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra
from scipy.spatial import cKDTree

IN = pathlib.Path("data/inputs")
SUFFIX = dict(STREET="ST", AVENUE="AV", AVE="AV", BOULEVARD="BL", BLVD="BL", BLV="BL", DRIVE="DR", ROAD="RD", WAY="WY", AY="WY", LANE="LN", COURT="CT", CIRCLE="CR", CIR="CR", PARKWAY="PKWY", PK="PKWY", PKY="PKWY", PW="PKWY",
              PLACE="PL", HIGHWAY="HY", HWY="HY", EXPRESSWAY="EX", EXPY="EX", EXPWY="EX", TERRACE="TR", TER="TR", ALLEY="ALY", AL="ALY", MALL="ML", PLAZA="PZ", SQUARE="SQ")
WORDS = dict(BRDWAY="BROADWAY", BDWY="BROADWAY", SAINT="ST", MOUNT="MT", NO="NORTH", N="NORTH", S="SOUTH", E="EAST", W="WEST", MLK="MARTIN LUTHER KING", JUNIOR="JR", FT="FORT")
FREEWAY = re.compile(r"^(FROM )?(RT|SR|US|I|INTERSTATE)[ -]?(5|50|51|80|99)\b|^(CAPITAL CITY|WEST SIDE) F(REE)?WA?Y")
ENDINGS = set(SUFFIX.values()) | {"RAMPS", "RAMP"}
OPEN = re.compile(r"\b(BTWN|BTW|BET|BETWEEN|(NORTH|SOUTH|EAST|WEST)?(BOUND)? ?APPR(OACH)?( TO)?|EXITING|ENTERING|(N|S|E|W)/O|(NORTH|SOUTH|EAST|WEST|N|S|E|W) OF|AT)\b\.?")
SPLIT = re.compile(r"\s+(?:&|AND|TO)\s+")


def key(name):
    """One spelling for a street name: '24th Street' and '24TH ST' both become ('24TH', 'ST')."""
    s = re.sub(r"\([^)]*\)", " ", (name or "").replace("\xa0", " ").upper())
    s = re.sub(r"[.,'’]", "", s).replace("-", " ").replace("/", " ")
    s = re.sub(r"\bMC (?=[A-Z])", "MC", s)
    s = re.sub(r"([A-Z]{4,})WY$", r"\1 WY", s.strip())  # HITHERWY
    t = s.split()
    if not t:
        return None
    end = SUFFIX.get(t[-1], t[-1]) if len(t) > 1 else ""
    t, end = (t[:-1], end) if end in ENDINGS else (t, "")
    # a single letter is a street (N Street), unless a name follows it (N 7th Street)
    t = [WORDS.get(w, w) if len(w) > 1 or i < len(t) - 1 else w for i, w in enumerate(t)]
    t = [re.sub(r"^0+(\d)", r"\1", w) for w in t]
    t = [w + {"1": "ST", "2": "ND", "3": "RD"}.get(w[-1] if w[-2:-1] != "1" else "", "TH") if w.isdigit() else w for w in t]
    return " ".join(t), end


def cross(row):
    """The one or two cross streets of a row, whichever way they were written."""
    b, c = ((row.get(k) or "").replace("\xa0", " ").upper().strip() for k in ("STREETB", "STREETC"))
    approach = bool(re.search(r"APPR|/O\b", b)) or (row.get("TYPE") or "").upper().startswith(("APP", "TMC", "TURN")) and not c
    b = OPEN.sub(" ", b).strip()
    p = [b] + ([c] if c else [])
    if not c and len(SPLIT.split(b)) == 2:
        p = SPLIT.split(b)
    return [x for x in p if x], approach


def sides(d):
    """Compass directions in a row: 'NB/SB' -> {'N', 'S'}."""
    return set(re.findall(r"[NSEW]", (d or "").upper().replace("TOTAL", "").replace("B", "")))


class Net:
    """The drivable streets, by name."""

    def __init__(self, xy, ends, cls, one, names, name_id, geo, gptr, length):
        self.xy, self.ends, self.cls, self.one, self.geo, self.gptr, self.len = xy, ends, cls, one, geo, gptr, length
        ok = np.flatnonzero((cls >= 1) & (cls <= 7) & (name_id > 0))  # freeways and ramps were not counted
        k = {i: key(str(names[i])) for i in np.unique(name_id[ok])}
        self.by, self.base = collections.defaultdict(list), collections.defaultdict(set)
        for e in ok:
            if k[name_id[e]]:
                self.by[k[name_id[e]]].append(e)
                self.base[k[name_id[e]][0]].add(k[name_id[e]])
        self.by = {a: np.array(v) for a, v in self.by.items()}
        self.mid = xy[ends].mean(1)
        d = xy[ends[:, 1]] - xy[ends[:, 0]]
        self.dir = d / np.maximum(np.hypot(*d.T), 1e-9)[:, None]
        self.ramps = np.unique(ends[cls == 8])
        self.graph = {}

    def find(self, name, loose=True):
        """All spellings on the map that a written name may mean. Without an exact match: the same name with another ending."""
        if FREEWAY.match((name or "").strip().upper()):
            return ["freeway"]
        k = key(name)
        if not k:
            return []
        if k in self.by:
            return [k]
        got = self.base.get(k[0], set())
        if k[1] == "" or loose and len(got) == 1:
            return sorted(got)
        for a, b in ((" JR", ""), ("NORTH ", ""), ("SOUTH ", ""), ("EAST ", ""), ("WEST ", "")):  # often left out or added
            if a in k[0] and (k[0].replace(a, b), k[1]) in self.by:
                return [(k[0].replace(a, b), k[1])]
        return []

    def street(self, a):
        """Junctions of one street, and distances along it."""
        if a not in self.graph:
            e = self.by[a]
            n, i = np.unique(self.ends[e], return_inverse=True)
            i = i.reshape(-1, 2)
            g = csr_matrix((self.len[e], (i[:, 0], i[:, 1])), shape=(len(n), len(n)))
            self.graph[a] = (e, n, i, g, cKDTree(self.xy[n]))
        return self.graph[a]

    def meets(self, a, names):
        """Junctions of street `a` where it meets any of the streets in `names` (within 30 m, for wide or offset crossings)."""
        _, n, _, _, tree = self.street(a)
        out = np.zeros(len(n), bool)
        for b in names:
            if b == "freeway":  # the crossing with a freeway is where its ramps begin
                out |= np.isin(n, self.ramps)
            elif b != a:
                m = np.unique(self.ends[self.by[b]])
                same = np.isin(n, m)
                if not same.any():
                    d = cKDTree(self.xy[m]).query(self.xy[n], distance_upper_bound=30)[0]
                    same = np.isfinite(d)
                out |= same
        return np.flatnonzero(out)

    def cut(self, a, at, way):
        """Pieces of street `a` that a line across the street at `at` meets: one, or two or more on a divided road."""
        e = self.by[a]
        near = e[np.hypot(*(self.mid[e] - at).T) < 60 + self.len[e]]
        got = {}
        for i in near:
            g = self.geo[self.gptr[i]:self.gptr[i + 1]] - at
            s, t = g @ way, g @ np.array([-way[1], way[0]])
            for j in np.flatnonzero((s[:-1] <= 0) != (s[1:] <= 0)):
                f = s[j] / (s[j] - s[j + 1])
                off = t[j] + f * (t[j + 1] - t[j])
                if abs(off) < 45 and abs(self.dir[i] @ way) > .5:
                    got[i] = abs(off)
        if not got:
            return []
        first = min(got, key=got.get)
        if self.one[first] == 0:  # an ordinary two-way street: one piece carries it all
            return [int(first)]
        return sorted(int(i) for i in got if self.one[i] != 0)

    def block(self, a, b, c):
        """The street pieces of `a` between cross streets `b` and `c`: the closest pair of crossings along the street."""
        e, n, i, g, _ = self.street(a)
        nb, nc = self.meets(a, b), self.meets(a, c)
        if not len(nb) or not len(nc):
            return None
        d, pred, src = dijkstra(g, directed=False, indices=nb, return_predecessors=True, min_only=True)
        d[nb] = np.inf if set(nb) == set(nc) else d[nb]
        t = nc[np.argmin(d[nc])]
        if not np.isfinite(d[t]) or d[t] < 8 or d[t] > 2500:
            return None
        path = [t]
        while pred[path[-1]] >= 0:
            path.append(pred[path[-1]])
        return n[np.array(path)], d[t]


def at_place(p, cars, slot):
    """Simulated cars at a counted place: the sum over a divided road, the average of the two legs of a crossing. None if off the map."""
    v = [sum(cars[slot[i]] for i in leg) for leg in p["legs"] if all(slot[i] >= 0 for i in leg)]
    return sum(v) / len(v) if v else None


def year(row):
    y = re.search(r"(19|20)\d\d$", (row.get("DATE_OF_CT") or "").strip())
    return int(y[0]) if y else 0


def coord(row):
    """Longitude and latitude if they are usable. Many are swapped, lack the minus sign or are in degrees and minutes (skipped)."""
    v = []
    for k in ("Longitude", "Latitude"):
        try:
            v.append(abs(float(row.get(k))))
        except (TypeError, ValueError):
            return None
    v = sorted(v)
    return (-v[1], v[0]) if 38.3 < v[0] < 38.8 and 121.2 < v[1] < 121.7 else None


def hour_of(text):
    """Start hour of a busiest hour, from '4:45-5:44', '1645/1745', '4:45:00 PM' or a share of a day."""
    s = str(text or "").strip().upper()
    if re.fullmatch(r"0?\.\d+", s):
        return float(s) * 24
    q = re.match(r"(\d{1,2}):?(\d\d)?", s)
    if not q:
        return None
    h = int(q[1]) + (int(q[2]) if q[2] else 0) / 60
    return h


def place_counts(net, to_m, first=2010, last=2100):
    """Returns places [{pieces, count, year, rows, kind, street, xy, ...}] and a tally of the rows."""
    T, tally = json.loads((IN / "traffic_counts.json").read_text()), collections.Counter()
    used, seen, spots, months, hours = [], set(), {}, collections.Counter(), {}
    for r in T:
        y = year(r)
        if not first <= y <= last:
            tally["other years" if y else "no date"] += 1
            continue
        tally["rows in these years"] += 1
        adt = r.get("ADT")
        if not adt or adt < 20:
            tally["no daily total (busiest hour only)"] += 1
            continue
        a = net.find(r.get("STREETA"), loose=False) or net.find(r.get("STREETA"))
        a = [x for x in a if x != "freeway"]
        if re.search(r"RAMP|CONNECTOR|\b(DRWY|DWY|ENTRANCE|LANES)\b", (r.get("STREETA") or "").upper()) or not a:
            tally["ramps, driveways and alleys" if re.search(r"RAMP|CONNECTOR|DRWY|DWY|ALY|ALLEY|ENTRANCE|LANES|LEG", (r.get("STREETA") or "").upper()) else "street name not on the map"] += 1
            continue
        cr, approach = cross(r)
        d = sides(r.get("DIRECTION"))
        if not d or len(d) > 2 or len(d) == 2 and d not in ({"N", "S"}, {"E", "W"}):
            tally["direction unclear"] += 1
            continue
        k = (tuple(a), tuple(cr), approach)
        if k not in spots:
            spots[k] = locate(net, a, cr, approach)
        s = spots[k]
        if isinstance(s, str):
            tally[s] += 1
            continue
        # the written direction must fit the street
        way, axis = s["way"], np.array([0, 1]) if d & {"N", "S"} else np.array([1, 0])
        if abs(way @ axis) < .30:
            tally["direction does not fit the street"] += 1
            continue
        q = coord(r)
        if q is not None and np.hypot(*(to_m(*q) - s["xy"])) > 700:
            tally["coordinates more than 700 m from the named block"] += 1
            continue
        tally["placed"] += 1
        used.append((s, k, d, float(adt), r, approach))
    # put together the directions of one place and day
    day = collections.defaultdict(dict)
    for s, k, d, adt, r, approach in used:
        id_ = (tuple(s["pieces"]) if s["pieces"] else k, (r.get("DATE_OF_CT") or "").strip())
        day[id_].setdefault("".join(sorted(d)), []).append((adt, r))
        day[id_]["spot"] = s
    place, split = collections.defaultdict(list), []
    for (pc, date), g in day.items():
        s = g.pop("spot")
        v = {d: float(np.mean(sorted({x[0] for x in q}))) for d, q in g.items()}
        rows = [x[1] for q in g.values() for x in q]
        both, how = [v[x] for x in ("NS", "EW") if x in v], None
        pairs = [v[x] + v[z] for x, z in (("N", "S"), ("E", "W")) if x in v and z in v]
        split += [v[x] / (v[x] + v[z]) for x, z in (("N", "S"), ("E", "W")) if x in v and z in v and v[x] + v[z] > 200]
        if s["oneway"]:  # one direction is the whole street
            n, how = max(v.values()), "one-way street"
        elif both:
            n, how = float(np.mean(both)), "both directions counted"
        elif pairs:
            n, how = float(np.mean(pairs)), "two directions added"
        else:
            n, how = 2 * float(np.mean(list(v.values()))), "one direction, doubled (estimated)"
        am = {tuple(sorted(sides(x.get("DIRECTION")))): (x.get("AM_PEAKVOL"), hour_of(x.get("AM_PEAK_HR")), x.get("PM_PEAKVOL"), hour_of(x.get("PM_PEAK_HR"))) for x in rows}
        place[pc].append((n, how, date, len(rows), s, am))
    out = []
    for pc, v in place.items():
        n = np.array([x[0] for x in v])
        good = np.abs(np.log(n / np.median(n))) < np.log(3)  # a repeat three times off the middle one is taken as an error
        if not good.any():
            tally["places dropped: repeats disagree"] += 1
            continue
        s = v[0][4]
        bp = [h for x in v for h in x[5].items()]
        out.append(dict(pieces=s["pieces"], legs=s["legs"], street=s["street"], cross=s["cross"], xy=s["xy"], count=float(n[good].mean()), days=int(good.sum()), rows=int(sum(x[3] for x in v)), how=collections.Counter(x[1] for x in v).most_common(1)[0][0],
                        year=float(np.mean([int(x[2][-4:]) for x in v])), peaks=bp, spread=float(np.abs(np.log(n / np.median(n))).max())))
    tally["places"] = len(out)
    return out, dict(tally), split


def locate(net, a, cr, approach):
    """The spot for a row: which pieces to compare, where, and the way the street runs there. A text means it could not be placed."""
    if not cr:
        return "no cross street given"
    found = [net.find(x) for x in cr]
    if not any(found):
        return "cross street name not on the map"
    best = None
    for s in a:
        if len(cr) >= 2 and found[0] and found[1]:
            got = net.block(s, found[0], found[1])
            if got is None:
                continue
            path, length = got
            p = net.xy[path]
            c = np.r_[0, np.cumsum(np.hypot(*np.diff(p, axis=0).T))]
            h = c[-1] / 2
            j = min(np.searchsorted(c, h, side="right") - 1, len(p) - 2)
            at = p[j] + (p[j + 1] - p[j]) * (h - c[j]) / max(c[j + 1] - c[j], 1e-9)
            way = p[j + 1] - p[j]
            if best is None or length < best[0]:
                best = (length, s, at, way / max(np.hypot(*way), 1e-9))
        elif len(cr) == 1 and found[0]:
            x = net.meets(s, found[0])
            if not len(x):
                continue
            n = net.xy[net.street(s)[1][x]]
            if np.hypot(*(n - n.mean(0)).T).max() > 120:
                return "meets the cross street in several places"
            e = net.by[s]
            i = e[np.argmin(np.hypot(*(net.mid[e] - n.mean(0)).T))]
            best = (0, s, n.mean(0), net.dir[i])
    if best is None:
        return "one of the cross streets not on the map" if not all(found) else "cross streets do not meet this street on the map"
    _, s, at, way = best
    if len(cr) == 1:  # near one crossing: both legs of the street, 45 m either side, averaged
        legs = [p for p in (net.cut(s, at + way * d, way) for d in (45, -45)) if p]
    else:
        legs = [p for p in [net.cut(s, at, way)] if p]
    pieces = sorted({i for p in legs for i in p})
    if not pieces:
        return "no street piece at the spot"
    o = net.one[pieces] * np.sign(net.dir[pieces] @ way)
    return dict(pieces=pieces, legs=legs, oneway=bool((o != 0).all() and (np.sign(o) == np.sign(o[0])).all()), xy=at, way=way, street=" ".join(s).strip(), cross=" & ".join(cr))


def load_net():
    """The streets as scripts/simulate.py reads them."""
    Z = np.load(IN / "net.npz")
    lon0, lat0 = -121.49, 38.575
    to_m = lambda lon, lat: np.column_stack([(np.asarray(lon, float) - lon0) * 111320 * np.cos(np.radians(lat0)), (np.asarray(lat, float) - lat0) * 110990.0])
    xy, geo, gptr, att = to_m(*Z["xy"].T), to_m(*Z["geo"].T), Z["gptr"], Z["attrs"]
    d = np.r_[0, np.hypot(*np.diff(geo, axis=0).T)]
    d[gptr[:-1]] = 0
    c = np.cumsum(d)
    return Net(xy, Z["ends"], att[:, 0], att[:, 1], Z["names"], att[:, 5], geo, gptr, np.maximum(c[gptr[1:] - 1] - c[gptr[:-1]], 1.0)), lambda x, y: to_m([x], [y])[0]


if __name__ == "__main__":
    N, M = load_net()
    for lo, hi in ((2010, 2100), (1988, 2009)):
        P, tally, split = place_counts(N, M, lo, hi)
        print(lo, hi, len(P), "places")
        for k, v in sorted(tally.items(), key=lambda x: -x[1]):
            print(f"  {v:6d}  {k}")
        print("  ", collections.Counter(p["how"] for p in P))
        if split:
            print("   share of a day in one direction, 10%, middle, 90%:", np.round(np.quantile(split, [.1, .5, .9]), 2))
