"""Which of the eleven business types may open on a site, by the city's zoning rules and distances.

`python scripts/site_rules.py` fills "allowed" in data/site/storefronts.json and data/site/land.json, whichever exist.
Rules come from data/research/zoning_rules.json and permits.json, plus EXTRA below (read on the city code's own host).
Distances are measured here, not guessed. What is not known stays "unknown". Not legal advice: the city decides.
"""
import collections
import functools
import json
import math
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
CODE = "https://codelibrary.amlegal.com/codes/sacramentoca/latest/sacramento_ca/"
TYPES = "luxury_coffee budget_coffee drive_up_coffee gym convenience_store laundromat car_wash salon_barber spa childcare tutoring".split()
KX, KY = 111320 * math.cos(math.radians(38.57)), 110990  # meters in a degree here
FT = .3048
QUARTER, HALF = 1320 * FT, 2640 * FT
SLACK = 40  # meters: stop points and lot middles are not surveyed, so a closer call than this goes to the city
INSIDE = "Up to 6,400 sq ft, or 25% of a larger building, shared with similar uses."

# Zones left "unknown" in zoning_rules.json, read on the code's host on 2026-12-31. A type not named here is not in that zone's list, and unlisted uses are prohibited.
EXTRA = {
    "RO": (CODE + "0-0-0-34808", dict(childcare=("yes", "Allowed by right. Needs a state license and a fenced yard."))),  # 17.212.210
    "R-1B": (CODE + "0-0-0-34199", dict(childcare=("permit", "Needs a zoning administrator permit."))),  # 17.204.410
    "R-4": (CODE + "0-0-0-34562", {t: ("limited", INSIDE) for t in TYPES if t not in ("drive_up_coffee", "car_wash")}),  # 17.208.510
}
# Central City district (17.444.070 to .140): the same drive-through ban was read for each of these zones.
CENTRAL = {"OB": "0-0-0-38041", "C-1": "0-0-0-38041", "C-2": "0-0-0-38041", "C-3": "0-0-0-38041", "C-4": "0-0-0-38089", "RMX": "0-0-0-38109", "M-1": "0-0-0-38136", "M-2": "0-0-0-38136"}
MIN_FAR = {"OB", "C-2", "C-3", "C-4", "RMX"}  # new shops there need floor area of at least 0.4 times the lot
MIN_FAR_NOTE = dict(ratio=.4, zones=sorted(MIN_FAR), where="Central City district", url=CODE + "0-0-0-38041", read="2026-12-31",
                    text="A new building for a business must have floor area of at least 0.4 times the lot, unless the use has no building, normally works mostly outdoors, or is temporary. Ask the city whether a small hut counts.")
FAMILY = {"M-1S": "M-1(S)", "M-2S": "M-2(S)"}
HOODS_IN = {"Southern Pacific / Richards", "Dos Rios Triangle"}  # with the core area, the rest of the Central City south of the American River


@functools.lru_cache(None)
def research(name):
    return json.loads((ROOT / f"data/research/{name}.json").read_text(encoding="utf-8"))


@functools.lru_cache(None)
def ground():
    """Rail platforms, freeways, Broadway, Alhambra Boulevard and neighborhoods, in meters."""
    import numpy as np
    at = lambda p: np.asarray(p, float)[..., :2] * (KX, KY)
    g = dict.fromkeys(("rail", "freeway", "broadway", "alhambra", "hoods", "streetcar"))
    try:
        stops = json.loads((ROOT / "data/inputs/transit.json").read_text())["stops"]
        g["rail"] = at([(s["lon"], s["lat"]) for s in stops if s["rail"]]), [s["name"] for s in stops if s["rail"]]
        with np.load(ROOT / "data/inputs/net.npz") as z:
            cls, name, geo, ptr, names = z["attrs"][:, 0], z["attrs"][:, 5], at(z["geo"]), z["gptr"], list(z["names"])

        def lines(pick):
            a, b = [], []
            for i in np.flatnonzero(pick):
                s = geo[ptr[i]:ptr[i + 1]]
                a.append(s[:-1])
                b.append(s[1:])
            return np.vstack(a), np.vstack(b)
        g["freeway"] = lines(cls == 0)
        g["alhambra"] = lines(name == names.index("Alhambra Boulevard"))
        east = max(g["alhambra"][0][:, 0].max(), g["alhambra"][1][:, 0].max())
        a, b = lines(name == names.index("Broadway"))
        ok = (a[:, 0] < east + 30) & (a[:, 0] > east - 6000)
        g["broadway"] = a[ok], b[ok]
        core = set(json.loads((ROOT / "data/settings.json").read_text())["area_core"]) | HOODS_IN
        g["hoods"] = [[at(r) for r in h["rings"]] for h in json.loads((ROOT / "data/inputs/area.json").read_text())["hoods"] if h["name"] in core]
    except FileNotFoundError as e:
        print("No map inputs here, distances stay unknown:", e.filename, file=sys.stderr)
    try:
        d = json.loads((ROOT / "data/source_tests/land_districts.json").read_text())
        s = [(at(l[:-1]), at(l[1:])) for l in d["streetcar"] if len(l) > 1]
        g["streetcar"] = np.vstack([x for x, _ in s]), np.vstack([y for _, y in s])
        g["districts"] = [(x["name"], [at(r) for r in x["rings"]]) for x in d["districts"]]
    except FileNotFoundError:
        g["districts"] = []
    return g


def off_line(seg, lon, lat):
    """Meters from a point to the nearest of many line pieces; None if they are not at hand."""
    if seg is None or lon is None:
        return None
    import numpy as np
    a, b = seg
    p = np.array([lon * KX, lat * KY])
    d = b - a
    t = np.clip(((p - a) * d).sum(1) / np.maximum((d * d).sum(1), 1e-9), 0, 1)
    return float(np.hypot(*(a + d * t[:, None] - p).T).min())


def to_rail(lon, lat):
    """Meters to the middle of the nearest light rail platform, and its name."""
    g = ground()["rail"]
    if g is None or lon is None:
        return None, None
    import numpy as np
    d = np.hypot(*(g[0] - (lon * KX, lat * KY)).T)
    return float(d.min()), g[1][int(d.argmin())].split(" Station")[0]


def within(rings, lon, lat):
    x, y, n = lon * KX, lat * KY, False
    for r in rings:
        for (x1, y1), (x2, y2) in zip(r[:-1], r[1:]):
            if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
                n = not n
    return n


@functools.lru_cache(None)
def central_city(lon, lat):
    """The code's Central City: the two rivers, Broadway and Alhambra Boulevard, with the far side of both streets (17.108.040)."""
    g = ground()
    if g["hoods"] is None or lon is None:
        return None
    if any(within(r, lon, lat) for r in g["hoods"]):
        return True
    return min(off_line(g["broadway"], lon, lat), off_line(g["alhambra"], lon, lat)) < 60  # a lot deep


def district(spd, lon, lat):
    """The special district's name. A bare "SPD" is looked up on the map."""
    s = (spd or "").strip()
    if (not s or s == "SPD") and lon is not None:
        s = next((n for n, r in ground()["districts"] if within(r, lon, lat)), "") if s else ""
    return s or None


def lane_fits(shape, sqft):
    """Is there room for a 180 ft queue in an 11 ft lane round a small hut? Estimated from the lot's outline; turns and driveways are not checked."""
    if not shape:
        return None if sqft is None or sqft >= 5000 else False
    try:
        from shapely.geometry import Polygon
    except ImportError:
        return None
    p = max((Polygon([(x * KX, y * KY) for x, y in r]).buffer(0) for r in shape if len(r) > 3), key=lambda q: q.area, default=None)
    if p is None or p.is_empty:
        return None
    middle, left = p.buffer(-5.5 * FT), p.buffer(-11 * FT)
    hut = left.buffer(-4 * FT)  # at least 8 ft wide
    return middle.length * .75 >= 180 * FT and left.area >= 200 * FT ** 2 and not hut.is_empty  # the lane can use about three of four sides


def near(d, limit):
    """True, False, or None when too close to call."""
    return None if d is None or abs(d - limit) < SLACK else d < limit


def allowed(base, zone, overlays, spd, lon, lat, sqft, kind, shape=None):
    """{type: {s: yes | permit | limited | no | unknown, why, url}} for one site."""
    R = research("zoning_rules")
    base = FAMILY.get(base, base)
    z = R["zones"].get("EC" if (base or "").startswith("EC") else base)
    spd = district(spd or ("SPD" if "SPD" in f"{zone} {overlays}" else None), lon, lat)
    low, over = (spd or "").lower(), f"{overlays or ''}"
    cc = central_city(lon, lat) or "central city" in low
    cc = cc if ground()["hoods"] is not None or cc else None
    rail, stop = to_rail(lon, lat)
    fwy, car = off_line(ground()["freeway"], lon, lat), off_line(ground()["streetcar"], lon, lat)
    away = f"{rail / 1609.344:.2f} mile from {stop} light rail" if rail is not None else "light rail distance not measured"
    unread = None  # districts whose own rules nobody has read yet
    if spd and not any(w in low for w in ("central city", "northgate", "broadway", "freeport", "del paso boulevard", "del paso/arden", "del paso blvd")):
        unread = spd if low.endswith("district") else f"{spd} district"
    elif "PUD" in over or "PUD" in (zone or ""):
        unread = "planned development"
    elif "TO" in over.replace(",", " ").replace("-", " ").split():
        unread = "transit overlay"
    out = {}
    for t in TYPES:
        def put(s, why, url=None):
            out[t] = dict(s=s, why=why, url=url or link)
        r = (z or {}).get(t)
        link = (r or {}).get("url") or (EXTRA[base][0] if base in EXTRA else CODE + "0-0-0-32996")
        if not base:
            put("unknown", "Zone not known; ask the city.")
            continue
        if base in EXTRA and (not r or r["status"] == "unknown"):
            put(*EXTRA[base][1].get(t, ("no", f"Not in the {base} zone's list of uses.")), EXTRA[base][0])
            continue
        if not r or r["status"] == "unknown":
            put("unknown", ((r or {}).get("note") or "").split(". ")[0][:90].rstrip(".") + ". Ask the city." if (r or {}).get("note") else f"Rules for the {base} zone not read; ask the city.")
            continue
        st = r["status"]
        if st == "not allowed":
            put("no", f"Not allowed in the {base} zone.")
            continue

        if t == "drive_up_coffee":
            if base.startswith("EC"):
                put(*(("no", "Drive-throughs are not allowed in this employment zone.") if base in ("EC-50", "EC-65", "EC-80") else ("permit", "Only as part of another use, with a commission permit.")))
            elif "northgate" in low and base in ("C-2", "RMX") or "freeport" in low:
                put("no", f"Drive-throughs are banned in the {spd} district.", next(o["url"] for o in R["overlays"] if o["name"].split()[0].lower() in low))
            elif base in ("HC", "TC"):
                put("yes" if base == "HC" else "permit", "Allowed by right; lane rules apply." if base == "HC" else "Not listed; can be asked for with a permit.")
            elif rail is None or cc is None:
                put("unknown", "Distance to light rail not measured; ask the city.")
            elif near(rail, QUARTER) or rail < QUARTER - SLACK:
                put("no", f"Too close to light rail: {away}, the limit is 1/4 mile.")
            elif cc and "central city" in low and base in CENTRAL and (near(rail, HALF) or near(car, HALF)):
                put("no", "Drive-throughs are banned here within 1/2 mile of light rail" + (f" ({away})." if near(rail, HALF) else " or the planned streetcar line."), CODE + CENTRAL[base])
            elif cc and fwy > 500 * FT + 80:
                put("no", "Drive-throughs are banned in the Central City unless within 500 ft of a freeway.")
            elif near(rail, QUARTER) is None or cc and ("central city" in low and near(rail, HALF) is None or fwy > 500 * FT):
                put("unknown", f"Too close to a limit to call ({away}" + (f", about {round(fwy / FT, -1):.0f} ft from the freeway lanes" if cc else "") + "); ask the city.")
            elif cc and "central city" not in low:
                put("unknown", f"Near a freeway in the Central City; {unread or 'district'} rules not read. Ask the city.")
            else:
                put("permit", "Needs a commission permit" + (f", with extra design rules: {away}." if rail < HALF else f"; {away}."))
            if out[t]["s"] in ("yes", "permit"):
                if unread and base != "TC":
                    put("unknown", f"Allowed by the zone with conditions; {unread} rules not read. Ask the city.")
                elif kind == "land" and lane_fits(shape, sqft) is False:
                    put("no", "The zone may allow it, but the lot looks too small for a 180 ft queue in an 11 ft lane (estimated).", R["drive_through"]["site_standards"][0]["url"])
                elif kind == "land" and cc and base in MIN_FAR:
                    out[t]["why"] += " Ask if the minimum building size applies to a hut."
                elif kind == "storefront":
                    out[t]["why"] += " The site must have room for a 180 ft queue; not checked."
            continue

        if t == "car_wash":
            if "northgate" in low and base in ("C-2", "RMX") or "broadway" in low or "freeport" in low:
                put("no", f"Auto service, which includes car washes, is banned in the {spd} district.", next(o["url"] for o in R["overlays"] if o["name"].split()[0].split("-")[0].lower() in low and "car_wash" in o["blocks_types"]))
            elif unread and base != "TC":
                put("unknown", f"Allowed by the zone with conditions; {unread} rules not read. Ask the city.")
            elif base == "HC":
                put("yes", "Allowed by right.")
            elif base == "TC":
                put("permit", "Not listed; can be asked for with a permit.")
            elif near(rail, QUARTER) is None:
                put("unknown", f"Too close to the 1/4 mile light rail limit to call ({away}); ask the city." if rail is not None else "Distance to light rail not measured; ask the city.")
            elif near(rail, QUARTER):
                put("no", f"Too close to light rail: {away}, the limit is 1/4 mile.")
            elif st == "limited" and rail > HALF + SLACK:
                put("yes", f"Allowed by right; {away}.")
            else:
                put("permit", f"Needs a commission permit; {away}." + (" Must be fully inside a building." if base in ("C-2", "C-3") else ""))
            continue

        s, why = {"permitted": ("yes", "Allowed by right."), "limited": ("limited", "Allowed with limits."), "conditional use permit": ("permit", "Needs a city use permit.")}[st]
        note, n = r.get("note") or "", sqft if kind == "storefront" and sqft else 0
        if base.startswith("OB"):
            if st == "limited":
                why = "Only in a building that is at least half offices or homes." if "50%" in note else (note.split(". ")[0].rstrip(".") + ".")[:140] or why
        elif st == "limited" and "25%" in note:
            why = INSIDE
        elif base.startswith("EC") and st == "limited":
            why = "Only as a small supporting shop in a planned employment center."
        elif base == "HC" and t == "convenience_store":
            s, why = ("no", "Shops here may not be over 5,000 sq ft.") if n > 5000 else ("limited", "Up to 5,000 sq ft. Alcohol to go is not listed.")
        elif t in ("luxury_coffee", "budget_coffee") and base == "RMX":
            s, why = ("permit", "Over 6,400 sq ft needs a commission permit.") if n > 6400 else ("yes", "Allowed by right up to 6,400 sq ft.")
        elif t == "convenience_store" and st == "permitted":
            why = "Allowed by right. Beer, wine or tobacco need their own permits."
            if n > (125000 if base == "C-3" else 40000):
                s, why = "permit", "A shop this large needs a use permit."
        elif t == "childcare" and st == "permitted":
            why = "Allowed by right. Needs a state license and a fenced yard."
        elif t == "spa" and st == "permitted":
            why = "Allowed by right, by our reading. Massage needs a city permit."
        elif t in ("tutoring", "salon_barber") and st == "permitted":
            why = "Allowed by right, by our reading; confirm."
        if base == "C-3" and t in ("childcare", "laundromat") and s == "yes":
            s, why, link = "limited", "Allowed, but on some blocks most of the street front must be shops. Ask which.", CODE + "0-0-0-35313"
        if "broadway" in low and t == "convenience_store" and s == "yes":
            why = "Allowed by right, but a small store here may not sell alcohol to go."
        if s == "yes" and unread:
            s, why = "limited", f"The zone allows it; {unread} rules not read. Ask the city."
        elif s == "yes" and t == "childcare" and "EA-" in over:
            s, why = "limited", "The zone allows it; airport overlay rules not read. Ask the city."
        put(s, why)
    return out


def fill(path):
    """Write "allowed" into one site file and count the answers."""
    if not path.exists():
        print("not here yet:", path.relative_to(ROOT))
        return
    d = json.loads(path.read_text(encoding="utf-8"))
    rows = d.get("lots") or d.get("spaces")
    urls = {}
    for x in rows:
        x["allowed"] = allowed(x["base"], x["zone"], x["overlays"], x["spd"], x["lon"], x["lat"], x["sqft"], x["kind"], x.get("shape"))
        if x["kind"] == "land":
            x["min_building_sqft"] = math.ceil(.4 * x["sqft"] / 10) * 10 if "Central City" in (x["spd"] or "") and x["base"] in MIN_FAR else None
            if not x["core"]:  # keep the file small: the code's address is kept once per zone, in zone_urls
                urls[x["base"]] = collections.Counter(v["url"] for v in x["allowed"].values()).most_common(1)[0][0]
                x["allowed"] = {t: dict(s=v["s"], why=v["why"]) for t, v in x["allowed"].items()}
                x["shape"] = [[[round(a, 5), round(b, 5)] for a, b in r] for r in x["shape"]]
                for k in ("min_building_sqft", "case_opened", "parking", "doubtful", "news"):
                    if not x.get(k):
                        x.pop(k, None)
    if "lots" in d:
        d["min_building_rule"], d["zone_urls"] = MIN_FAR_NOTE, urls
    d["rules_checked"] = research("zoning_rules")["meta"]["checked"]
    path.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(path.relative_to(ROOT), len(rows), "rows,", round(path.stat().st_size / 1e6, 2), "MB")
    for label, pick in (("core, zoned for shops or mixed use", lambda x: x["core"] and x.get("group") != "other"), ("core, other zones", lambda x: x["core"] and x.get("group") == "other"), ("rest of the city", lambda x: not x["core"])):
        r = [x for x in rows if pick(x)]
        if r:
            print(" ", label, len(r))
            for t in TYPES:
                print(f"    {t:18}", dict(collections.Counter(x["allowed"][t]["s"] for x in r).most_common()))


if __name__ == "__main__":
    for f in ("storefronts", "land"):
        fill(ROOT / f"data/site/{f}.json")
