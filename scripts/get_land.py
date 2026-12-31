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
addr = cached("addresses", by_lot("All_Addresses", "FULLADDRESS,ADDRESSTYPE,APN_NODASH", apns, False, lid=2)) if False else None
boxes = [p.buffer(5) for p in (poly(r["_g"]) for r in prog["rows"] + inv["rows"] + view["rows"]) if p is not None]
osm = cached("osm", osm_shapes(boxes))
permits = {s: cached(s, layer(s, "Sub_Type,Category,Current_Status,Status_Date,Parcel_No", False, "Sub_Type LIKE '%New%' OR Sub_Type LIKE '%emol%' OR Sub_Type LIKE '%Wreck%'")) for s in ("BldgPermitIssued_Archive", "BldgPermitIssued_CurrentYear", "BldgPermitApplied_Archive", "BldgPermitApplied_CurrentYear")}
for s, d in permits.items():
    log(s, collections.Counter((r["Sub_Type"], r["Category"]) for r in d["rows"]).most_common(12), collections.Counter(r["Current_Status"] for r in d["rows"]).most_common(20), d["rows"][:2])
licences = cached("licences", layer("account_data_with_header_NEW", "Business_Description,Business_Start_Date,Current_Expire_Date,Current_License_Status,Location_Street_Number,Location_Direction,Location_Street_Name,Location_Street_Type,Location_City", False, "Current_License_Status='Active' AND Business_Close_Date IS NULL"))
log(collections.Counter(r["Business_Description"] for r in licences["rows"]).most_common(10))
districts = cached("districts", layer("SPDs", "SPD_NAME"))
streetcar = cached("streetcar", layer("Streetcar_Line", "OBJECTID"))
rail_rules = cached("railrules", layer("TOD_Regulations_2024", "APN,LRT_DIST,CATEGORY,FREEWAY", False)) if False else None
