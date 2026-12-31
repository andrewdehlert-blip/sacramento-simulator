"""Empty storefronts for the map: data/research/spaces.csv plus data/spaces-manual.csv -> data/site/storefronts.json.

Each listed address is looked up in the City's own address points, checked against the city line, and given the zone at that point.
A place that can't be found stays in the file as "unknown" and off the map; nothing is guessed. Runs on GitHub Actions
(.github/workflows/storefronts.yml), because the city's servers can't be reached from everywhere.
"""
import collections
import csv
import json
import pathlib
import re
import time

import numpy as np
from shapely import STRtree
from shapely.geometry import Point, Polygon, shape
from shapely.ops import unary_union

from common import arc, log, write_json

ROOT = pathlib.Path(__file__).resolve().parent.parent
D = ROOT / "data"
ABBR = {"STREET": "ST", "AVENUE": "AVE", "AV": "AVE", "BOULEVARD": "BLVD", "DRIVE": "DR", "ROAD": "RD", "LANE": "LN", "COURT": "CT", "PLACE": "PL",
        "PARKWAY": "PKWY", "HIGHWAY": "HWY", "CIRCLE": "CIR", "NORTH": "N", "SOUTH": "S", "EAST": "E", "WEST": "W", "JUNIOR": "JR"}
KINDS = {"ST", "AVE", "BLVD", "DR", "RD", "LN", "CT", "PL", "PKWY", "HWY", "CIR", "WAY"}
CONDITIONS = {"second generation", "vanilla shell", "cold shell", "as is", "needs full build-out"}
NEAR_M = 60  # two address points this close count as the same place


def street(s):
    return " ".join(ABBR.get(w, w) for w in re.sub(r"[^A-Z0-9 ]", " ", (s or "").upper()).split())


def parse(address):
    """What a listing says: ("number", [(lowest, highest, street), ...]) or ("corner", street, street) or None."""
    a = re.sub(r",?\s*(Sacramento\b.*)$", "", address or "", flags=re.I).strip().strip(",")
    corner = re.sub(r"^(NW|NE|SW|SE)\s+corner(\s+of)?\s+", "", a, flags=re.I)
    if not re.match(r"\d", corner):
        two = re.split(r"\s+(?:and|&|at)\s+", corner, flags=re.I)
        return ("corner", street(two[0]), street(two[1])) if len(two) == 2 else None
    out = []
    for part in re.split(r"\s+(?:and|&)\s+(?=\d)", a):
        m = re.match(r"(\d+)(?:\s*-\s*(\d+))?\s+(.+)$", part)
        if m:
            lo, hi = int(m[1]), int(m[2] or m[1])
            out.append((min(lo, hi), max(lo, hi), street(re.sub(r"\s*(#|\bSTE\b|\bSUITE\b|\bUNIT\b).*", "", m[3], flags=re.I))))
    return ("number", out) if out else None


def num(v):
    v = re.sub(r"[$,\s]", "", str(v or ""))
    try:
        return float(v) if "." in v else int(v)
    except ValueError:
        return None  # "unknown", blank or wording: stays unknown


def rows():
    """The research list, then the owner's own list. The owner's list has fewer columns, so every column is optional."""
    for name, by_hand in (("research/spaces.csv", False), ("spaces-manual.csv", True)):
        p = D / name
        if p.exists():
            for i, r in enumerate(csv.DictReader(p.open(encoding="utf-8-sig"))):
                r = {(k or "").strip(): (v or "").strip() if isinstance(v, str) else "" for k, v in r.items()}
                if r.get("address"):
                    r["id"] = r.get("id") or f"M{i + 1:03d}"
                    yield r, by_hand


def short_note(r):
    """Facts worth showing, without the working notes or anybody's contact details."""
    keep = []
    for n in (r.get("notes") or "").split(";"):
        n = n.strip()
        if not n or re.search(r"city line|broker|geocod|@|\d{3}[-. )]+\d{3}[-. ]\d{4}|page (last )?changed|page unchanged|old page|page undated|copy read|page shows date|page gives zip", n, re.I):
            continue
        keep.append(re.sub(r"^(NNN )?period (not stated on page, )?read as monthly(: confirm)?$", "rent read as monthly, confirm", n))
    return "; ".join(keep) or None


def xy(g):
    if not g:
        return None
    if "x" in g:
        return (g["x"], g["y"]) if g["x"] is not None and np.isfinite(float(g["x"])) else None
    if g.get("rings"):
        p = unary_union([Polygon(r).buffer(0) for r in g["rings"] if len(r) > 3]).representative_point()
        return p.x, p.y
    return tuple(g["points"][0]) if g.get("points") else None


def metres(a, b):
    return float(np.hypot((a[0] - b[0]) * 111320 * np.cos(np.radians(38.57)), (a[1] - b[1]) * 110950))


def address_points(asks):
    """City address points on the streets asked about, only for the numbers asked about. {(number, street): [(lon, lat), ...]}"""
    where = set()
    for lo, hi, st in asks:
        first = st.split()
        name = " ".join(first[:-1] if len(first) > 1 and first[-1] in KINDS else first)
        name = name + " " if len(name) == 1 else "%" + name  # J Street must not match every street with a J in it
        if lo == hi:
            where.add(f"FULLADDRESS LIKE '{lo} {name}%'")
        else:  # a range: every number that long on that street, narrowed below
            where.add(f"FULLADDRESS LIKE '{'_' * len(str(lo))} {name}%'")
        where.add(f"FULLADDRESS LIKE '{str(lo)[:-1]}_ {name}%'")  # the neighbors, so the log can show what the City does have
    where, found, day, url = sorted(where), collections.defaultdict(list), None, None
    for i in range(0, len(where), 12):
        got, url, day = arc("All_Addresses", "FULLADDRESS", lid=2, where=" OR ".join(where[i:i + 12]))
        for f in got:
            m = re.match(r"\s*(\d+)\s+(.+)$", re.sub(r"\s*(#|\bSTE\b|\bUNIT\b|\bAPT\b|\bBLDG\b).*", "", (f["attributes"]["FULLADDRESS"] or "").upper()))
            p = xy(f.get("geometry"))
            if m and p:
                found[int(m[1]), street(m[2])].append(p)
    return found, day, url


def middle(ps):
    """The real point nearest the middle of several, so the pin is always on an address the City has."""
    c = np.median(np.array(ps), axis=0)
    return min(ps, key=lambda p: metres(p, c))


def find(asks, suite, pts):
    """(point, what was matched, how far the matching points spread in metres), or None."""
    def at(n, st):
        return [p for (k, s), v in pts.items() if k == n and s.replace(" ", "") == st.replace(" ", "") for p in v]

    for lo, hi, st in asks:
        n = num(suite)
        if hi > lo and isinstance(n, int) and lo <= n <= hi and at(n, st):  # a shop with its own street number inside the listed range
            ps = at(n, st)
            return middle(ps), f"{n} {st}", spread(ps)
        for k in (lo, hi):
            if at(k, st):
                ps = at(k, st)
                return middle(ps), f"{k} {st}", spread(ps)
        if hi > lo:
            ps = [p for (k, s), v in pts.items() if lo < k < hi and k % 2 == lo % 2 and s == st for p in v]
            if ps:
                return middle(ps), f"middle of {lo}-{hi} {st}", spread(ps)
    return None


def spread(ps):
    return max(metres(a, b) for a in ps for b in ps)


def corners(want):
    """Where two named streets meet, from OpenStreetMap. {(street, street): (lon, lat)}"""
    z = np.load(D / "inputs/net.npz")
    names = [street(n) for n in z["names"]]
    hits, name_of = {}, z["attrs"][:, 5]  # column 5 is the street name
    for pair in want:
        nodes = []
        for st in pair:
            idx = [i for i, n in enumerate(names) if n == st]
            nodes.append(set(z["ends"][np.isin(name_of, idx)].ravel().tolist()) if idx else set())
        both = sorted(nodes[0] & nodes[1])
        if both:
            ps = z["xy"][both]
            c = ps.mean(axis=0)
            if max(metres(p, c) for p in ps) < NEAR_M:  # one crossing, not two places a block or more apart
                hits[pair] = (float(c[0]), float(c[1]))
            else:
                log("more than one crossing for", pair, len(both))
    return hits


def main():
    spaces, seen = [], set()
    for r, by_hand in rows():
        if r["id"] in seen:
            raise SystemExit(f"two spaces share the id {r['id']}")
        seen.add(r["id"])
        spaces.append((r, by_hand, parse(r["address"])))
    log(len(spaces), "spaces listed")
    pts, adate, aurl = address_points({x for *_, p in spaces if p and p[0] == "number" for x in p[1]})
    cross = corners({p[1:] for *_, p in spaces if p and p[0] == "corner"})

    area = json.loads((D / "inputs/area.json").read_text())
    city = unary_union([Polygon(r).buffer(0) for r in area["city"]]) if not isinstance(area["city"][0][0][0], list) else unary_union([Polygon(p[0], p[1:]).buffer(0) for p in area["city"]])
    hoods = [(h["name"], unary_union([Polygon(r).buffer(0) for r in h["rings"]])) for h in area["hoods"]]
    core = set(json.loads((D / "settings.json").read_text())["area_core"])

    zones, zurl, zdate = arc("Zoning", "BASE_ZONE,ZONE,OVERLAY,SPDNAME")
    zshape = [shape({"type": "MultiPolygon", "coordinates": [[r] for r in f["geometry"]["rings"]]}) if (f.get("geometry") or {}).get("rings") else Point() for f in zones]
    tree = STRtree(zshape)

    def zone_at(p):
        """Zone at a point. Rings are counted, so a hole in a zone is not that zone."""
        p, hits = Point(p), []
        for i in tree.query(p.buffer(1e-7)):
            if sum(Polygon(r).contains(p) for r in zones[i]["geometry"]["rings"]) % 2:
                hits.append({k: (zones[i]["attributes"].get(k) or "").strip() or None for k in ("BASE_ZONE", "ZONE", "OVERLAY", "SPDNAME")})
        same = {json.dumps(h, sort_keys=True): h for h in hits}
        if len(same) > 1:
            log("two zones at one point", list(same))
        return next(iter(same.values())) if len(same) == 1 else {}

    out, spots, tally = [], {}, collections.Counter()
    for r, by_hand, p in spaces:
        lon = lat = matched = None
        how, z = "unknown", {}
        if p and p[0] == "number":
            hit = find(p[1], r.get("suite"), pts)
            if hit:
                (lon, lat), matched, wide = hit
                how = "city address point"
                if wide > NEAR_M:
                    log(r["id"], "address points for", matched, f"spread over {wide:.0f} m")
            else:
                log(r["id"], "NOT FOUND", p[1], "nearest numbers on file:", sorted(k for k, s in pts if any(s.split()[:1] == a[2].split()[:1] and abs(k - a[0]) < 60 for a in p[1]))[:12])
        elif p and p[1:] in cross:
            (lon, lat), how, matched = cross[p[1:]], "street match", " and ".join(p[1:])
        elif p:
            log(r["id"], "NO CROSSING FOUND", p[1:])
        hood, inside = None, None
        if lon is not None:
            q = Point(lon, lat)
            if not city.contains(q):
                log(r["id"], "OUTSIDE THE CITY, left out:", r["address"])
                tally["left out, outside the city line"] += 1
                continue
            if how == "city address point":  # a street corner is in the road, so the zone and neighborhood there say nothing about the lot
                hood, z = next((n for n, g in hoods if g.contains(q)), None), zone_at((lon, lat))
            inside = (hood or r.get("neighborhood")) in core
            lon, lat = round(lon, 6), round(lat, 6)
        else:  # not on the map: say only what the listing says
            inside = (r.get("neighborhood") or "") in core
        gone = r.get("weekly_status") == "gone"
        lead = by_hand and not r.get("listing_url") or "lead" in (r.get("status") or "").lower()
        cond, plumb = r.get("condition", "").lower(), (r.get("has_plumbing") or "").lower()
        if gone:
            log(r["id"], "listing gone at the weekly check, left out")
            tally["left out, listing gone"] += 1
            continue
        key = (lon, lat) if lon is not None else r["id"]
        spot, note = spots.setdefault(key, f"P{len(spots) + 1:02d}"), short_note(r)
        if re.match(r"R[-E]", z.get("BASE_ZONE") or ""):  # shops can predate a housing zone, so this is a question to ask, not a no
            note = "; ".join(filter(None, [note, f"the City map shows a housing zone ({z['BASE_ZONE']}) here, confirm the use with the City"]))
            tally["in a housing zone on the City map"] += 1
        rent = num(r.get("rent_usd_per_sqft_month"))
        out.append({
            "id": r["id"], "kind": "storefront", "core": bool(inside), "lon": lon, "lat": lat, "located": how, "matched": matched, "spot": spot,
            "address": re.sub(r",?\s*Sacramento\b.*$", "", r["address"]).strip(), "suite": r.get("suite") or None, "neighborhood": hood or r.get("neighborhood") or None,
            "sqft": num(r.get("size_sqft")), "rent": rent, "extra": num(r.get("extra_charges_usd_per_sqft_month")), "lease_type": r.get("lease_type") or "unknown",
            "sale_price": num(r.get("sale_price")), "condition": cond if cond in CONDITIONS else "unknown", "former_use": r.get("former_use") or "unknown",
            "plumbing": plumb if plumb in ("yes", "no") else "unknown", "listing": "lead" if lead else "confirmed", "seen": r.get("date_seen") or r.get("date_added") or None,
            "url": r.get("listing_url") if re.match(r"https?://", r.get("listing_url") or "") else None, "note": note,
            "zone": z.get("ZONE"), "base": z.get("BASE_ZONE"), "overlays": z.get("OVERLAY"), "spd": z.get("SPDNAME"), "allowed": {}})
        said, got = r.get("zoning_stated") or "", z.get("BASE_ZONE") or ""
        if got and re.match(r"[A-Z]+-?\d|RMX", said) and not said.startswith(got):
            log(r["id"], "listing says zone", said, "but the City map says", z.get("ZONE"))
            tally["zone differs from the listing"] += 1
        log(r["id"], how, "|", r["address"], "|", matched, "|", hood, "|", z.get("ZONE"), z.get("SPDNAME"))
    for o in out:
        tally[f"located: {o['located']}"] += 1
        tally[f"listing: {o['listing']}"] += 1
        tally["in Downtown and Midtown"] += o["core"]
        tally["on the map with no zone"] += o["lon"] is not None and not o["base"]
    log(dict(tally))
    if sum(o["lon"] is not None for o in out) < .6 * len(out):
        raise SystemExit("fewer than 6 in 10 spaces could be placed; the address lookup has probably changed, so nothing was saved")
    write_json(D / "site/storefronts.json", {
        "made": time.strftime("%Y-%m-%d"),
        "source": [{"name": "Listing pages opened by hand, checked weekly", "date": max((o["seen"] or "" for o in out), default=None), "url": None, "rows": len(spaces), "status": "measured"},
                   {"name": "City of Sacramento address points", "date": adate, "url": aurl, "rows": sum(map(len, pts.values())), "status": "measured"},
                   {"name": "City of Sacramento zoning map", "date": zdate, "url": zurl, "rows": len(zones), "status": "measured"},
                   {"name": "OpenStreetMap street crossings, for listings that give only a corner", "date": None, "url": "https://www.openstreetmap.org/copyright", "rows": len(cross), "status": "measured"}],
        "counts": dict(tally), "spaces": out}, indent=1, separators=None)


if __name__ == "__main__":
    main()
