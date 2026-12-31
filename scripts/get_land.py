"""Bare land: join the city's lists of empty lots, drop those built on or in use, and add today's zoning.

Part 1 (GitHub Actions) downloads the lists to data/raw/land_*.json.gz. Part 2 joins them and writes data/site/land.json.
Only named fields are asked for. Owners, comments and staff names are never requested.
"""
import collections
import datetime as dt
import gzip
import json
import pathlib
import re
import sys

import numpy as np
from shapely import STRtree, make_valid
from shapely.geometry import LineString, Point, Polygon, shape
from shapely.ops import unary_union

from common import CITY_ORG, RAW, S, arc, download, get, log, write_json

TODAY = dt.date.today()
MX, MY = 111320 * np.cos(np.radians(38.57)), 110990  # meters in a degree here


def apn(s):
    """Lot numbers as 14 digits, whatever dashes or spaces the list uses."""
    s = re.sub(r"\D", "", str(s or ""))
    return s.ljust(14, "0") if 10 <= len(s) <= 14 else None


def cached(name, make):
    p = RAW / f"land_{name}.json.gz"
    if not p.exists():
        d = make()
        with gzip.open(p, "wt") as f:
            json.dump(d, f)
    with gzip.open(p, "rt") as f:
        return json.load(f)


def layer(service, fields, geometry=True, where="1=1"):
    """One city layer as {rows, url, date}, coordinates cut to 7 decimals."""
    def go():
        r, u, d = arc(service, fields, geometry, where)
        out = []
        for f in r:
            g = f.get("geometry") or {}
            k = "rings" if "rings" in g else "paths"
            out.append(dict(f["attributes"], _g=[[[round(x, 7), round(y, 7)] for x, y, *_ in ring] for ring in g.get(k, [])]) if geometry else f["attributes"])
        return dict(rows=out, url=u, date=d)
    return go


def by_lot(service, fields, apns, geometry, lid=0, size=400):
    """Rows of a very large layer, for our lots only."""
    def go():
        u, out = f"{CITY_ORG}/{service}/FeatureServer/{lid}", []
        ed = (get(u, params={"f": "json"}).json().get("editingInfo") or {}).get("dataLastEditDate")
        for i in range(0, len(apns), size):
            w = "APN IN (" + ",".join(f"'{a}'" for a in apns[i:i + size]) + ")"
            r = S.post(u + "/query", data={"where": w, "outFields": fields, "returnGeometry": str(geometry).lower(), "outSR": 4326, "f": "json"}, timeout=300)  # a long list of lots does not fit in an address
            r.raise_for_status()
            j = r.json()
            if "error" in j or j.get("exceededTransferLimit"):
                raise RuntimeError(f"{service}: {str(j.get('error', 'cut short'))[:200]}")
            for f in j["features"]:
                out.append(dict(f["attributes"], _g=[[[round(x, 7), round(y, 7)] for x, y, *_ in r] for r in (f.get("geometry") or {}).get("rings", [])]) if geometry else f["attributes"])
        log(service, len(out), "rows for", len(apns), "lots")
        return dict(rows=out, url=u, date=dt.datetime.fromtimestamp(ed / 1000, dt.timezone.utc).date().isoformat() if ed else None)
    return go


def poly(rings):
    """City outlines (rings) to one shape in meters."""
    ps = [Polygon(np.array(r) * (MX, MY)) for r in rings if len(r) > 3]
    ps = [p if p.is_valid else make_valid(p) for p in ps]
    if not ps:
        return None
    out = ps[0]
    for p in ps[1:]:  # a ring inside another is a hole
        out = out.symmetric_difference(p)
    return out if out.area > 0 else None


def osm_shapes(boxes):
    """Buildings, parking lots, parks and roads near our lots, from OpenStreetMap."""
    def go():
        import osmium
        for u in ("https://download.bbbike.org/osm/bbbike/Sacramento/Sacramento.osm.pbf", "https://download.geofabrik.de/north-america/us/california/norcal-latest.osm.pbf"):
            try:
                pbf, day = download(u, "land.osm.pbf")
                break
            except Exception as e:
                log("could not get", u, type(e).__name__)
        tree = STRtree(boxes)
        near = lambda g: len(tree.query(g)) > 0
        out = []
        KEEP = ("building", "amenity", "leisure", "landuse", "shop", "office", "tourism", "highway", "construction", "name", "surface", "parking", "start_date", "man_made", "railway", "craft", "area", "healthcare", "service", "natural", "building:levels")
        seen = collections.Counter()
        for o in osmium.FileProcessor(str(pbf)).with_areas():
            t = {k: o.tags[k] for k in KEEP if k in o.tags}
            if not t:
                continue
            if o.is_node():
                if not any(k in t for k in ("amenity", "shop", "office", "tourism", "craft", "healthcare", "leisure")):
                    continue
                g, kind, xy = Point(o.lon * MX, o.lat * MY), "point", [round(o.lon, 7), round(o.lat, 7)]
            elif o.is_area():
                if not any(k in t for k in ("building", "amenity", "leisure", "landuse", "shop", "office", "tourism", "man_made", "construction", "natural")):
                    continue
                xy = [[[round(n.lon, 7), round(n.lat, 7)] for n in r] for r in o.outer_rings()]
                if not xy:
                    continue
                seen["building" if "building" in t else "other area"] += 1
                g, kind = poly(xy), "area"
            elif o.is_way() and "highway" in t and t.get("area") != "yes":
                xy = [[round(n.lon, 7), round(n.lat, 7)] for n in o.nodes if n.location.valid()]
                if len(xy) < 2:
                    continue
                g, kind = LineString(np.array(xy) * (MX, MY)), "line"
            else:
                continue
            if g is not None and near(g):
                out.append(dict(t, k=kind, xy=xy, seen=o.timestamp.date().isoformat() if o.timestamp.year > 1980 else None))
        log("OpenStreetMap", dict(seen), "kept", len(out))
        return dict(rows=out, url=u, date=day)
    return go


# ---------------------------------------------------------------- lists
prog = cached("program", layer("Vacant_Lot_Program", "CASE_NUMBER,APN,ADDRESS,CASE_STATUS"))
inv = cached("inventory", layer("LeapVParcel", "APN,STREET_NBR,STREET_NAM,CALC_ACRES,EXISTING_U,BASE_ZONE,PERMIT_NUM"))
zoning = cached("zoning", layer("Zoning", "BASE_ZONE,ZONE,OVERLAY,SPDNAME,PUDNAME,ORDINANCE,ORD_DATE"))
for n, l in (("program", prog), ("inventory", inv)):
    log(n, "rows", len(l["rows"]), "without a usable lot number", sum(apn(r["APN"]) is None for r in l["rows"]), "different lots", len({apn(r["APN"]) for r in l["rows"]}), "without a shape", sum(not r["_g"] for r in l["rows"]))
apns = sorted({apn(r["APN"]) for r in prog["rows"] + inv["rows"]} - {None})
view = cached("viewer", by_lot("Public_Facing_Zoning_Viewer", "APN,PLNG_ACTION,BASEZN_NEW,ZONE_NEW,BASEZN_OLD,ZONE_OLD,OVERLAYS_OLD,SPD_OLD,PUD_OLD", apns, True))
t17 = cached("title17", by_lot("Title_17_Amendments_to_Zoning_and_General_Plan", "APN,Address,Zone_Amendment,Existing_Base_Zone,Existing_Zone,New_Base_Zone,New_Zone", apns, False))
gone = [r for r in prog["rows"] + inv["rows"] if apn(r["APN"]) in set(apns) - {apn(r["APN"]) for r in view["rows"]}]


def parcels_at():
    """Current lots standing where an old lot number was: the number changes when a lot is split or merged."""
    pts = [[round(q.x / MX, 7), round(q.y / MY, 7)] for q in (poly(r["_g"]).representative_point() for r in gone)]
    r = S.post(f"{CITY_ORG}/Public_Facing_Zoning_Viewer/FeatureServer/0/query", timeout=300, data=dict(f="json", geometry=json.dumps(dict(points=pts, spatialReference=dict(wkid=4326))), geometryType="esriGeometryMultipoint", inSR=4326, outSR=4326,
               spatialRel="esriSpatialRelIntersects", returnGeometry="true", outFields="APN,BASEZN_OLD,ZONE_OLD"))
    r.raise_for_status()
    j = r.json()
    if "error" in j:
        raise RuntimeError(str(j["error"])[:200])
    log("old lot numbers", len(pts), "current lots there", len(j["features"]))
    return [dict(f["attributes"], _g=f["geometry"]["rings"]) for f in j["features"]]


now_at = cached("successors", parcels_at)
def city_addresses():
    """Street addresses the city has given to each lot. Apartment numbers on an empty lot mean something is planned or built."""
    out = collections.defaultdict(lambda: [None, 0])
    for i in range(0, len(apns), 100):
        r = S.post(f"{CITY_ORG}/All_Addresses/FeatureServer/2/query", timeout=300, data=dict(f="json", where="APN_NODASH IN (" + ",".join(f"'{a}'" for a in apns[i:i + 100]) + ")", outFields="FULLADDRESS,APN_NODASH", returnGeometry="false"))
        r.raise_for_status()
        j = r.json()
        if "error" in j:
            raise RuntimeError(str(j["error"])[:200])
        if j.get("exceededTransferLimit"):
            log("address list cut short for lots", i, "to", i + 100)
        for f in j["features"]:
            f, o = f["attributes"], out[f["attributes"]["APN_NODASH"]]
            street = re.sub(r"\s*(#|\b(APT|STE|UNIT|BLDG|SUITE)\b).*", "", (f["FULLADDRESS"] or "").upper()).strip()
            if re.match(r"\d+[A-Z]? +\w", street) and (o[0] is None or len(street) < len(o[0])):
                o[0] = street
            o[1] += street != (f["FULLADDRESS"] or "").upper().strip()
    log("lots with a city address", len(out), "with apartment or unit numbers", sum(o[1] > 0 for o in out.values()))
    return out


given = cached("given", city_addresses)
boxes = [p.buffer(5) for p in (poly(r["_g"]) for r in prog["rows"] + inv["rows"] + view["rows"]) if p is not None]
osm = cached("osm", osm_shapes(boxes))
permits = {s: cached(s, layer(s, "Sub_Type,Category,Current_Status,Status_Date,Parcel_No", False, "Sub_Type LIKE '%New%' OR Sub_Type LIKE '%emol%' OR Sub_Type LIKE '%Wreck%'")) for s in ("BldgPermitIssued_Archive", "BldgPermitIssued_CurrentYear", "BldgPermitApplied_Archive", "BldgPermitApplied_CurrentYear")}
licences = cached("licences", layer("account_data_with_header_NEW", "Business_Description,Business_Start_Date,Current_Expire_Date,Location_Street_Number,Location_Direction,Location_Street_Name,Location_Street_Type,Location_City", False, "Current_License_Status='Active' AND Business_Close_Date IS NULL"))
districts = cached("districts", layer("SPDs", "SPD_NAME"))
streetcar = cached("streetcar", layer("Streetcar_Line", "OBJECTID"))
rail_rules = cached("railrules", lambda: {str(i): by_lot("TOD_Regulations_2024", "APN,LRT_DIST,CATEGORY,FREEWAY,SIX_LANES", apns, False, lid=i)() for i in (4, 5)})

# ---------------------------------------------------------------- what stands on each lot
BASE = lambda z: {"M-1S": "M-1(S)", "M-2S": "M-2(S)"}.get(z, z)
rules = json.loads(pathlib.Path("data/research/zoning_rules.json").read_text())["zones"]
TYPES = list(json.loads(pathlib.Path("data/research/permits.json").read_text()))[:11]
core_names = set(json.loads(pathlib.Path("data/settings.json").read_text())["area_core"])
area = json.loads(pathlib.Path("data/inputs/area.json").read_text())
hoods = [(h["name"], poly(h["rings"])) for h in area["hoods"]]


def zone_group(b):
    """Shops: commercial zones. Mixed: mixed-use, office and employment zones where a shop can go in. Other: homes, industry, hospitals, unknown."""
    z = rules.get("EC" if (b or "").startswith("EC-") else b)
    if not z:
        return "other"
    name, ok = z["_zone"]["name"], sum(z[t]["status"] in ("permitted", "limited") for t in ("luxury_coffee", "convenience_store", "salon_barber", "gym"))
    if ok < 2:
        return "other"
    return "shops" if any(w in name for w in ("Commercial", "Business District", "Shopping")) else "mixed" if any(w in name for w in ("Mixed Use", "Office", "Employment")) else "other"


# Projects reported on Downtown and Midtown lots, found by a web search on 2026-12-31. The city's permit list does not show a project until a building permit is asked for. No owners' names.
N = lambda text, date, url: dict(text=text, date=date, url=url)
BLOCK800 = N("Part of a planned block of about 200 homes with shops; approvals were reported expired in 2022. Ask the city.", "2024-05", "https://turtoncre.com/news_item/redefining-the-core-downtown-sacramento/")
SOUTH = N("A 227-home building with shops was reported approved for 905 to 925 S St.", "2024-05", "https://turtoncre.com/news_item/r-street-corridor-construction-projects/")
NEWS = {
    "00201660130000": N("A five-story building with 60 homes and a small shop was proposed here.", "2026-05", "https://sfyimby.com/2026/05/renderings-revealed-for-1401-h-street-in-mansion-flats-sacramento.html"),
    "00901540230000": N("A building with 41 homes and shops was proposed here.", "2025-10", "https://sfyimby.com/2025/10/plans-increase-for-2131-16th-street-richmond-grove-sacramento.html"),
    "00900710220000": SOUTH, "00900710180000": SOUTH, "00600980290000": BLOCK800, "00600980280000": BLOCK800,
    "00602940230000": N("A building with 104 homes and a shop went to the city council, with a change of zone from OB to C-2.", "2021-06", "https://sacramento.granicus.com/MetaViewer.php?clip_id=4965&meta_id=632188&view_id=22"),
    "00601410430000": N("The empty block at 301 Capitol Mall was sold in April 2024, with no plans announced then.", "2024-04", "https://www.sacbee.com/news/local/article287326580.html"),
    "00301540250000": N("Once a gas station. It was offered for sale as a shop site and is reported sold in 2025, so it may not be on the market.", "2025", "https://property.compstak.com/2827-F-Street-Sacramento/p/3482435"),
    "00200750160000": N("A building with 24 homes is listed as proposed here.", "2026-01", "https://sacramentobacon.com/wp-content/uploads/2026/01/Downtown-Sacramento-MultiFamily-Submarket-Q4-2025.pdf"),
}
ABBR = {"STREET": "ST", "AVENUE": "AVE", "AV": "AVE", "BOULEVARD": "BLVD", "DRIVE": "DR", "ROAD": "RD", "LANE": "LN", "COURT": "CT", "PLACE": "PL", "PARKWAY": "PKWY", "HIGHWAY": "HWY", "CIRCLE": "CIR", "ALLEY": "ALY",
        "NORTH": "N", "SOUTH": "S", "EAST": "E", "WEST": "W"}
FIX = {"St", "Ave", "Blvd", "Dr", "Rd", "Ln", "Ct", "Pl", "Pkwy", "Hwy", "Cir", "Aly", "Way"}


def addr_key(a):
    a = re.sub(r"[^A-Z0-9 ]", " ", str(a or "").upper()).split()
    return (int(a[0]), " ".join(ABBR.get(w, w) for w in a[1:])) if len(a) > 1 and a[0].isdigit() and int(a[0]) else None


def nice(a):
    a = re.sub(r"\s+", " ", str(a or "")).strip(" ,")
    a = re.sub(r",? *(SACRAMENTO|CA|\d{5}).*$", "", a, flags=re.I)
    a = re.sub(r"^0+ *", "", a)
    return " ".join(w if re.fullmatch(r"[A-Z]|[NSEW]{2}", w) else w.capitalize() if not re.match(r"\d", w) else w.lower() for w in a.upper().split()) or None


def by_apn(rows, key="APN"):
    d = collections.defaultdict(list)
    for r in rows:
        if apn(r[key]):
            d[apn(r[key])].append(r)
    return d


P, I, V, T = by_apn(prog["rows"]), by_apn(inv["rows"]), by_apn(view["rows"]), by_apn(t17["rows"])
zshape = [(r, poly(r["_g"])) for r in zoning["rows"]]
zshape = [(r, g) for r, g in zshape if g is not None]
ztree = STRtree([g for _, g in zshape])

things = []
for r in osm["rows"]:
    g = Point(np.array(r["xy"]) * (MX, MY)) if r["k"] == "point" else LineString(np.array(r["xy"]) * (MX, MY)) if r["k"] == "line" else poly(r["xy"])
    if g is not None:
        things.append((r, g))
otree = STRtree([g for _, g in things])
STREETS = {"motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "residential", "living_street", "motorway_link", "trunk_link", "primary_link", "secondary_link", "tertiary_link"}
GREEN = {"park", "garden", "playground", "pitch", "dog_park", "sports_centre", "stadium", "nature_reserve", "golf_course", "track"}
LIVE_AMENITY = {"restaurant", "cafe", "fast_food", "bar", "pub", "fuel", "car_wash", "school", "kindergarten", "childcare", "place_of_worship", "bank", "pharmacy", "clinic", "dentist", "doctors", "library", "community_centre", "theatre", "cinema", "car_rental", "veterinary", "marketplace", "social_facility", "nightclub", "college", "fire_station", "police", "post_office"}
WEAK_USE = re.compile(r"rental|parking|billboard|mobile|sidewalk|vending|seasonal|contractor|non-?profit|real estate|property|online|delivery|trucking|consultant|cottage|house cleaning|other|service - general", re.I)
now_ms = dt.datetime.now().timestamp() * 1000
lic = collections.defaultdict(list)
for r in licences["rows"]:
    r = {k: v.strip() if isinstance(v, str) else v for k, v in r.items()}
    if (r["Current_Expire_Date"] or 0) < now_ms or (r["Location_City"] or "").upper() != "SACRAMENTO" or WEAK_USE.search(r["Business_Description"] or "other"):
        continue
    d = "" if r["Location_Direction"] in (None, "ON FILE") else r["Location_Direction"]
    k = addr_key(f"{r['Location_Street_Number']} {d} {r['Location_Street_Name'] or ''} {r['Location_Street_Type'] or ''}")
    if k:
        lic[k].append(r["Business_Description"])
built = collections.defaultdict(list)
for s, d in permits.items():
    for r in d["rows"]:
        m = re.fullmatch(r"(\d\d)/(\d\d)/(\d{4})", r["Status_Date"] or "")
        if m and apn(r["Parcel_No"]) and r["Category"] != "Private Garage" and r["Sub_Type"] in ("New Building", "Demolition"):
            built[apn(r["Parcel_No"])].append((f"{m[3]}-{m[1]}-{m[2]}", r["Sub_Type"], r["Current_Status"], "issued" if "Issued" in s else "applied"))
DONE = ("Finaled", "Certificate of Occupancy", "Certificate of Compliance", "Temporary C of O")
PENDING = ("Verify Wait", "Plan Check Wait", "Applied", "Process Wait", "Verify", "Plan Check Target", "Ready-to-Issue", "Processing")

nshape = [(apn(r["APN"]), poly(r["_g"])) for r in now_at]
ntree = STRtree([g for _, g in nshape])
lots, out, mism, kept = [], [], collections.Counter(), []
drop = lambda a, why, core, z, ad: out.append(dict(apn=a, why=why, core=core, zone=z, address=ad))
apn_at = collections.defaultdict(set)
for a in apns:
    for ad in [r["ADDRESS"] for r in P[a]] + [r["Address"] for r in T[a]]:
        if addr_key(ad):
            apn_at[addr_key(ad)].add(a)
seen_shape = {}
for a in sorted(apns, key=lambda a: (not V[a], a)):
    p, iv, v, t = (max(d[a], key=lambda r: r.get("CASE_NUMBER") or "") if d[a] else None for d in (P, I, V, T))
    ivac = iv is not None and iv["EXISTING_U"] == "Vacant"
    src = v or p or iv
    g = poly(src["_g"]) or poly((p or iv)["_g"])
    pt = g.representative_point()
    lon, lat = pt.x / MX, pt.y / MY
    hood = next((n for n, h in hoods if h is not None and h.contains(pt)), None)
    core = hood in core_names
    ads = [nice(x) for x in ((p or {}).get("ADDRESS"), (t or {}).get("Address"), f"{iv['STREET_NBR'] or ''} {iv['STREET_NAM'] or ''}" if iv else None, given.get(a, [None])[0])]
    address = next((x for x in ads if x and re.match(r"\d+[a-z]? +\w", x)), next((x for x in ads if x and re.search("[A-Za-z]", x)), None))
    # today's zone: the viewer's "old" field, checked against the city's zoning map
    hits = [(zshape[i][1].intersection(g).area, zshape[i][0]) for i in ztree.query(g, predicate="intersects")]
    hits.sort(key=lambda h: -h[0])
    zmap = hits[0][1] if hits else {}
    vb = BASE((v or {}).get("BASEZN_OLD"))
    zb = BASE((zmap.get("BASE_ZONE") or "").strip() or None)
    if vb and re.match(re.escape((v or {}).get("BASEZN_OLD") or "-") + r"(?![A-Z0-9])|" + re.escape(vb), zmap.get("ZONE") or ""):
        zb = vb  # the map's short zone field drops suffixes such as (S)
    note, doubt = [], False
    if vb == "MIXED" or not vb:
        base, zone = zb, zmap.get("ZONE")
        if vb and len({BASE(h[1]["BASE_ZONE"]) for h in hits if h[0] > .05 * g.area}) > 1:
            note.append(f"The lot lies in more than one zone ({v['ZONE_OLD']}); the largest part is used here")
    else:
        base, zone = vb, v["ZONE_OLD"]
        same = zb == vb or (zb or "")[:2] == "EC" == vb[:2] or (zb == "RE" and vb[:2] == "RE")
        mism["same" if same else f"viewer {vb}, zoning map {zb}"] += 1
        if not same:
            tb = BASE((t or {}).get("Existing_Base_Zone"))
            if tb == zb and zb:
                base, zone = zb, zmap.get("ZONE")
            note.append(f"Two city maps give different zones here ({vb} and {zb}); ask the city")
    z = base
    sqft = round(g.area * 10.76391)
    say = lambda why: drop(a, why, core, z, address)
    if not p and not ivac:
        say("only on the 2024 list, marked not vacant")
        continue
    if sqft < 1000 or g.buffer(-2.3).is_empty:
        say("too small or narrow to build on (under 1,000 sq ft or 15 ft wide)")
        continue
    k = (round(g.centroid.x), round(g.centroid.y), sqft)
    if k in seen_shape:
        say("same outline as another lot on the list")
        continue
    # dates: the case number starts with the year the city opened the case
    m = re.match(r"(\d\d)-", (p or {}).get("CASE_NUMBER") or "")
    opened = 2000 + int(m[1]) if m and 5 <= int(m[1]) <= TODAY.year - 2000 else None
    since = max([f"{opened}-07-01" if opened else ""] + [inv["date"] if ivac else ""])  # last time a person at the city is known to have called it empty
    # the same ground under its current lot number, if the number has changed
    heir = next((nshape[i] for i in ntree.query(pt, predicate="intersects")), None) if not v else None
    history = built[a] + (built[heir[0]] if heir and heir[0] != a else [])
    demo = max((x[0] for x in history if x[1] == "Demolition" and x[2] in DONE), default="")
    new = [x for x in history if x[1] == "New Building"]
    done = max((x[0] for x in new if x[2] in DONE), default="")
    if done > max(demo, f"{opened}-12-31" if opened else "", inv["date"] if ivac else ""):
        say("new building finished since it was listed (city permit)")
        continue
    inner, b_on, cover, stale, small = g.buffer(-1), 0, 0, 0, False
    park = green = road = water = site = 0
    live = []
    for i in otree.query(g, predicate="intersects"):
        r, h = things[i]
        if r["k"] == "point":
            if (r.get("shop") not in (None, "vacant") or r.get("office") not in (None, "vacant") or "craft" in r or "healthcare" in r or r.get("amenity") in LIVE_AMENITY or r.get("tourism") in ("hotel", "motel", "museum")) and inner.contains(h):
                live.append(r.get("shop") or r.get("amenity") or r.get("office") or r.get("craft") or r.get("healthcare") or r.get("tourism"))
            continue
        if r["k"] == "line":
            if r["highway"] in STREETS:
                road += h.intersection(g).length * 9
            continue
        over = h.intersection(inner).area
        if over <= 0:
            continue
        if "building" in r and r["building"] not in ("no", "roof", "carport", "construction"):
            on = over / h.area >= .5
            if on and h.area < 20:
                small = True
            elif on or over / g.area >= .2:
                b_on += 1
                cover += over
                if max(demo, since) > (r["seen"] or "9"):
                    stale += 1
        elif r.get("building") == "construction" or r.get("landuse") == "construction" or "construction" in r:
            site += over
        elif r.get("amenity") == "parking":
            park += over
        elif r.get("leisure") in GREEN or r.get("landuse") in ("cemetery", "recreation_ground", "allotments"):
            green += over
        elif r.get("natural") == "water" or r.get("landuse") in ("basin", "reservoir"):
            water += over
        elif r.get("amenity") in LIVE_AMENITY and over / g.area >= .5:
            live.append(r["amenity"])
    share = lambda x: x / g.area
    if b_on and b_on > stale:
        say("a building is mapped on it (OpenStreetMap)")
        continue
    if live and not b_on:
        say("a business or public place is mapped on it: " + live[0])
        continue
    if share(green) > .4:
        say("mapped as a park, garden or sports ground")
        continue
    if share(road) > .35:
        say("a street runs over it")
        continue
    if share(water) > .4:
        say("mapped as water or a drainage basin")
        continue
    if b_on:
        doubt = True
        note.append(f"An older map entry shows a building here, but {'the city closed a demolition permit in ' + demo[:4] if demo >= since else 'the city listed the lot as empty later'}; check in person")
    if share(park) > .4:
        note.append("Mapped as a parking lot; check in person")
    if share(site) > .3:
        doubt = True
        note.append("Mapped as a building site; work may be under way")
    if small:
        note.append("A shed or other very small structure is mapped on it")
    if done:
        doubt = True
        note.append(f"A new-building permit was finished in {done[:4]}, before or about when the lot was listed; check in person")
    iss = max((x[0] for x in new if x[2] == "Issued"), default="")
    pend = max((x[0] for x in new if x[2] in PENDING), default="")
    if iss > str(TODAY.year - 4):
        doubt = True
        note.append(f"The city issued a new-building permit (last update {iss[:4]}), so building may be under way")
    elif pend > str(TODAY.year - 4):
        doubt = True
        note.append(f"Someone has asked the city to build here ({pend[:4]}); it may not be for sale or rent")
    if given.get(a, [None, 0])[1] >= 3:
        doubt = True
        note.append(f"The city has given this lot {given[a][1]} apartment or unit numbers, so a building is planned or already up; check in person")
    known = NEWS.get(a)
    if a == "00601410430000" and not (address or "").startswith("301 "):
        address = "301 Capitol Mall"  # the city's list has only the number; the street is from the news story
    if known:
        doubt = True
    keys = {addr_key(x) for x in ads} - {None}
    uses = [u for q in keys for u in lic.get(q, []) if len(apn_at[q]) <= 1]
    if uses:
        doubt = True
        note.append("An active business licence uses this address (" + ", ".join(sorted(set(uses))[:2]) + "); it may be in use")
    if not v and not (heir and heir[1].intersection(g).area / heir[1].union(g).area > .9):
        note.append("The city has since redrawn this lot" + (f"; it is now part of a lot of {round(heir[1].area * 10.76391):,} sq ft" if heir and heir[1].area > g.area * 1.1 else "") + ". Check the current outline")
        doubt = True
    if p and not ivac and iv is not None:
        note.append("The city's 2024 inventory marked it as not vacant")
    nb, eb = BASE((t or {}).get("New_Base_Zone")), BASE((t or {}).get("Existing_Base_Zone"))
    twin = next((l for l, h in kept if h.intersects(g) and h.intersection(g).area > .6 * min(h.area, g.area)), None)
    if twin:
        twin["note"] = ((twin["note"] or "") + " An older lot number covers the same ground.").strip()
        say("same ground as another lot on the list")
        continue
    seen_shape[k] = a
    s = g.simplify(1.0 if core else 2.0)
    rings = [q.exterior for q in (s.geoms if hasattr(s, "geoms") else [s]) if hasattr(q, "exterior") and q.area > 20]
    lots.append(dict(id="L" + a, kind="land", core=core, lon=round(lon, 6), lat=round(lat, 6), shape=[[[round(x / MX, 6), round(y / MY, 6)] for x, y in r.coords] for r in rings],
                     address=address, neighborhood=hood, sqft=sqft, zone=zone, base=base, group=zone_group(base), overlays=zmap.get("OVERLAY"), spd=(zmap.get("SPDNAME") or "").strip() or None,
                     may_change=nb if nb and eb and nb != eb else None, listed_in=(["Vacant Lot Program"] if p else []) + (["2024 vacant parcel inventory"] if ivac else []),
                     dates=([prog["date"]] if p else []) + ([inv["date"]] if ivac else []), case_opened=opened, parking=bool(share(park) > .4), doubtful=doubt, news=known, note=". ".join(note) + "." if note else None, allowed={}))
    kept.append((lots[-1], g))

# ---------------------------------------------------------------- save
log("zone check", mism.most_common(25))
log("no longer on the zoning map", sum(not V[a] for a in apns))
log("Title 17 'existing' equals the viewer's 'old':", sum(BASE(V[a][0]["BASEZN_OLD"]) == BASE(T[a][0]["Existing_Base_Zone"]) for a in apns if V[a] and T[a]), "of", sum(bool(V[a] and T[a]) for a in apns),
    "; 'new' equals 'new':", sum(BASE(V[a][0]["BASEZN_NEW"]) == BASE(T[a][0]["New_Base_Zone"]) for a in apns if V[a] and T[a]))
for c in (True, False):
    log("CORE" if c else "REST", "kept", sum(l["core"] == c for l in lots), collections.Counter((l["group"]) for l in lots if l["core"] == c), collections.Counter(l["base"] for l in lots if l["core"] == c).most_common(20))
    log("   dropped", collections.Counter(o["why"] for o in out if o["core"] == c).most_common())
log("core by neighborhood", collections.Counter(l["neighborhood"] for l in lots if l["core"]))
log("notes", collections.Counter(re.sub(r"\d+|\(.*?\)", "", n) for l in lots for n in (l["note"] or "").split(". ")).most_common(30))
write_json("data/source_tests/land_dropped.json", dict(made=TODAY.isoformat(), about="Lots on the city's lists that were left out, and why", counts=collections.Counter(o["why"] for o in out), core=[o for o in out if o["core"]]))
try:
    osm_day = dt.datetime.strptime(osm["date"].strip(), "%d %b %Y").date().isoformat()
except ValueError:
    osm_day = osm["date"]
GROUPS = {b: dict(group=zone_group(b), name=(rules.get("EC" if b.startswith("EC-") else b) or {}).get("_zone", {}).get("name", b), lots=n) for b, n in collections.Counter(l["base"] for l in lots if l["base"]).most_common()}
keep = [l for l in lots if l["core"] or l["group"] != "other"]
write_json("data/site/land.json", dict(made=TODAY.isoformat(), about="Bare land on the city's own lists, less lots that show a building or a use. Being on a list does not mean a lot is for sale or for rent.",
    sources=[dict(name="City Vacant Lot Program (open cases, updated nightly)", date=prog["date"], url=prog["url"], rows=len(prog["rows"])),
             dict(name="City vacant parcel inventory", date=inv["date"], url=inv["url"], rows=len(inv["rows"])),
             dict(name="City zoning by lot (today's zones are the fields marked OLD)", date=view["date"], url=view["url"], rows=len(view["rows"])),
             dict(name="City zoning map, second check", date=zoning["date"], url=zoning["url"], rows=len(zoning["rows"])),
             dict(name="Proposed new zones, not law; council hearing planned for 2027-03-16", date=t17["date"], url=t17["url"], rows=len(t17["rows"])),
             dict(name="City building permits since 2016", date=permits["BldgPermitIssued_CurrentYear"]["date"], url=permits["BldgPermitIssued_CurrentYear"]["url"], rows=sum(len(d["rows"]) for d in permits.values())),
             dict(name="OpenStreetMap buildings, parking and parks (c) OpenStreetMap contributors, ODbL", date=osm_day, url=osm["url"], rows=len(osm["rows"]))],
    groups=GROUPS, group_note="shops = commercial zones. mixed = mixed-use, office and employment zones where a shop can go in. other = homes, industry, hospitals and zones whose rules were not read. Some industrial zones also allow shops, but are meant for industry, and R-4 and R-5 allow small shops but are meant for homes.",
    left_out=collections.Counter(o["why"] for o in out), left_out_core=collections.Counter(o["why"] for o in out if o["core"]), other_lots_outside_core=len(lots) - len(keep), lots=sorted(keep, key=lambda l: (not l["core"], l["id"]))))
log("land.json", len(keep), "lots", round(pathlib.Path("data/site/land.json").stat().st_size / 1e6, 2), "MB")
rr = {i: collections.Counter((r["LRT_DIST"], r["CATEGORY"], r["FREEWAY"]) for r in d["rows"]).most_common(12) for i, d in rail_rules.items()}
log("rail rules", rr)
write_json("data/source_tests/land_districts.json", dict(source=districts["url"], date=districts["date"], streetcar_date=streetcar["date"],
    districts=[dict(name=r["SPD_NAME"], rings=[[[round(x, 5), round(y, 5)] for x, y in np.array(q.exterior.coords) / (MX, MY)] for q in (lambda s: s.geoms if hasattr(s, "geoms") else [s])(poly(r["_g"]).simplify(3)) if hasattr(q, "exterior")]) for r in districts["rows"]],
    streetcar=[[[round(x, 5), round(y, 5)] for x, y in l] for r in streetcar["rows"] for l in r["_g"]]))
write_json("data/source_tests/land_rail_check.json", {i: [[apn(r["APN"]), r["LRT_DIST"], r["CATEGORY"], r["FREEWAY"], r["SIX_LANES"]] for r in d["rows"]] for i, d in rail_rules.items()})
text = pathlib.Path("data/site/land.json").read_text()
bad = [w for w in ("owner", "@", "phone", "COMMENTS", "CREATED_US", "LAST_EDITE", "PUBLICLY_O") if w.lower() in text.lower()]
log("personal fields in the file:", bad or "none")
assert not bad
