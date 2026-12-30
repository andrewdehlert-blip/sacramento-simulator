"""Download public data and write data/clean/ as described in docs/DATA_FORMAT.md.

Runs on GitHub Actions. SIM_AREA=core (Downtown + Midtown) or city.
New files replace data/clean/ only when every check passes.
"""
import collections
import csv
import datetime as dt
import gzip
import io
import json
import math
import os
import pathlib
import re
import shutil
import sys
import time
import warnings
import zipfile

import h3
import requests
import shapefile
import urllib3.util.connection
from pyproj import Transformer
from shapely import STRtree, make_valid
from shapely.geometry import Point, Polygon, mapping, shape
from shapely.ops import transform, unary_union

warnings.filterwarnings("ignore", category=DeprecationWarning)
AREA = os.environ.get("SIM_AREA") or "city"
if AREA not in ("core", "city"):
    sys.exit(f"SIM_AREA must be core or city, not {AREA!r}")
RAW, CLEAN = pathlib.Path("data/raw"), pathlib.Path("data/clean")
NEW = RAW / "new"
shutil.rmtree(NEW, ignore_errors=True)
NEW.mkdir(parents=True)
RES, BUFFER_M = 9, 1500
TODAY = dt.date.today()
COUNTIES = ("06067", "06113", "06061", "06101")  # Sacramento, plus neighbours the buffer can reach
CITY_PLACE = "1600000US0664000"
CORE = {"Downtown", "Old Sacramento", "Midtown / Winn Park / Capital Avenue", "Mansion Flats", "Alkali Flat",
        "Boulevard Park", "New Era Park", "Marshall School", "Newton Booth", "Richmond Grove", "Southside Park"}
# Zones meant for shops, offices or mixed use. Our reading of the City's zone names, so "assumed".
COMMERCIAL = {"C-1", "C-2", "C-3", "C-4", "SC", "HC", "RMX", "OB", "EC"}
MIN_LOT_SQFT = 1000
CITY = "https://services5.arcgis.com/54falWtcpty3V47Z/arcgis/rest/services"
CENSUS = "https://www2.census.gov"
OSM_LICENCE = "Open Database License, (c) OpenStreetMap contributors"
PUBLIC = "Public domain (US government)"
CITY_LICENCE = "City of Sacramento open data"

TYPES = [
    ("grocery", {"shop": "supermarket grocery greengrocer"}), ("convenience", {"shop": "convenience"}),
    ("pharmacy", {"amenity": "pharmacy", "shop": "chemist", "healthcare": "pharmacy"}), ("restaurant", {"amenity": "restaurant"}),
    ("fast_food", {"amenity": "fast_food"}), ("cafe", {"amenity": "cafe", "shop": "coffee"}),
    ("bar", {"amenity": "bar pub"}), ("bakery", {"shop": "bakery pastry"}), ("gym", {"leisure": "fitness_centre"}),
    ("hair_beauty", {"shop": "hairdresser beauty"}), ("laundry", {"shop": "laundry dry_cleaning"}),
    ("clothing", {"shop": "clothes shoes"}), ("hardware", {"shop": "hardware doityourself"}),
    ("childcare", {"amenity": "childcare kindergarten"}), ("clinic", {"amenity": "doctors clinic", "healthcare": "doctor clinic"}),
    ("dentist", {"amenity": "dentist", "healthcare": "dentist"}), ("bank", {"amenity": "bank"}),
    ("pet", {"shop": "pet", "amenity": "veterinary"}), ("bookstore", {"shop": "books"}), ("bike", {"shop": "bicycle"})]
LOOKUP = {(k, v): t for t, tags in TYPES for k, vs in tags.items() for v in vs.split()}
# City register categories that clearly mean one of our types. Others ("Retail Sales - General", "Fitness/Personal Trainer",
# "Pet Care/Grooming/...", mobile vendors, home kitchens, independent stylists) are too vague or not storefronts, so are not used.
REGISTER_TYPES = {"Restaurants": "restaurant", "Cafes": "cafe", "Bars - Taverns": "bar", "Bakery": "bakery", "Convenience Store": "convenience", "Grocery Store/Supermarkets": "grocery",
                  "Drugs Stores & Pharmacies": "pharmacy", "Beauty - Parlors & Shops": "hair_beauty", "Barbershops": "hair_beauty", "Laundry Services": "laundry", "Laundromats - Self Service": "laundry",
                  "Medical Offices": "clinic", "Dental Offices": "dentist", "Veterinarians": "pet", "Day Care": "childcare"}
# Types that the two sources may label differently for the same place.
GROUP = {**{t: "food" for t in ("restaurant", "fast_food", "cafe", "bar", "bakery")}, "convenience": "shop", "grocery": "shop"}
# Former uses that were business premises (so not a bus stop or a school).
PREMISES = set("restaurant fast_food cafe bar pub pharmacy bank clinic doctors dentist childcare veterinary cinema nightclub car_rental dojo ice_cream marketplace theatre".split())

urllib3.util.connection.HAS_IPV6 = False  # GitHub's machines have no IPv6 route
S = requests.Session()
S.headers["User-Agent"] = "sacramento-simulator/1.0"
SOURCES, CHECKS, NOTES = [], [], []
to_m = Transformer.from_crs(4326, 3310, always_xy=True).transform  # California equal-area metres
to_deg = Transformer.from_crs(3310, 4326, always_xy=True).transform


def log(*a):
    print(f"[{time.strftime('%H:%M:%S')}]", *a, flush=True)


def check(name, ok, detail):
    CHECKS.append(dict(name=name, passed=bool(ok), detail=str(detail)))
    log("PASS" if ok else "FAIL", name, "-", detail)


def source(name, what, url, date, rows, status, licence):
    SOURCES.append(dict(name=name, what=what, url=url, date=date, rows=rows, status=status, licence=licence))


def write(name, obj):
    (NEW / name).write_text(json.dumps(obj, separators=(",", ":"), ensure_ascii=False, allow_nan=False), encoding="utf-8")


def fetch(url, method="get", **kw):
    """Retry busy or broken servers; give up at once on a plain refusal."""
    kw.setdefault("timeout", (20, 300))
    for wait in (5, 20, 60, None):
        try:
            r = S.request(method, url, **kw)
            r.raise_for_status()
            return r
        except requests.RequestException as e:
            code = getattr(e.response, "status_code", None)
            if wait is None or (code and code < 500 and code != 429):
                raise
            time.sleep(wait)


def newest(urls):
    errs = []
    for u in urls:
        try:
            return fetch(u), u
        except requests.RequestException as e:
            errs.append(f"{u}: {e}"[:200])
    raise RuntimeError("No address worked: " + "; ".join(errs))


def modified(r):
    return dt.datetime.strptime(r.headers["Last-Modified"][5:16], "%d %b %Y").date().isoformat() if "Last-Modified" in r.headers else None


# ---------- City ArcGIS ----------

def arc(url, params):
    for wait in (5, 20, 60, None):
        j = fetch(url, params={"f": "json", **params}).json()
        if "error" not in j:
            return j
        if wait is None:
            raise RuntimeError(f"{url}: {j['error']}")
        time.sleep(wait)


def layer(service, fields, geometry=True, lid=0, where="1=1", name=None):
    """Every row of a City layer, page by page, compared with the server's own count."""
    u = f"{CITY}/{service}/FeatureServer/{lid}"
    meta = arc(u, {})
    want = arc(u + "/query", {"where": where, "returnCountOnly": "true"})["count"]
    oid, rows = meta.get("objectIdField") or "OBJECTID", []
    while len(rows) < want:
        got = arc(u + "/query", {"where": where, "outFields": fields, "orderByFields": oid, "resultOffset": len(rows), "resultRecordCount": min(1000, meta.get("maxRecordCount", 1000)),
                                 "returnGeometry": str(geometry).lower(), "outSR": 4326, "f": "geojson" if geometry else "json"})["features"]
        if not got:
            break
        rows += got
    check(f"City layer {name or service} read in full", len(rows) == want and want > 0, f"{len(rows):,} of {want:,} rows")
    info = meta.get("editingInfo") or {}
    ed = info.get("dataLastEditDate") or info.get("lastEditDate")
    return rows, dt.datetime.fromtimestamp(ed / 1000, dt.timezone.utc).date().isoformat() if ed else None, u


def geom_m(f):
    g = f.get("geometry")
    return make_valid(transform(to_m, shape(g))) if g else None


# ---------- 1. Area and cells ----------
log("Area:", AREA)
rows, bdate, burl = layer("City_Boundary", "CITY_NAME")
boundary = unary_union([geom_m(f) for f in rows])
source("City of Sacramento boundary", "City outline", burl, bdate, len(rows), "measured", CITY_LICENCE)
rows, hdate, hurl = layer("Neighborhoods", "NAME")
hoods = [(f["properties"]["NAME"], geom_m(f)) for f in rows if f["properties"]["NAME"]]
source("City of Sacramento neighborhoods", "Neighborhood outlines", hurl, hdate, len(rows), "measured", CITY_LICENCE)
missing = CORE - {n for n, _ in hoods}
check("Downtown and Midtown neighborhoods found", not missing, f"missing: {sorted(missing) or 'none'}")
core = unary_union([g for n, g in hoods if n in CORE]).buffer(20).buffer(-20)  # closes hairline gaps
area = core if AREA == "core" else boundary
outer = area.buffer(BUFFER_M)


def fill(g):
    ids = set()
    for p in getattr(g, "geoms", [g]):
        if p.geom_type == "Polygon":
            ids |= set(h3.geo_to_cells(transform(to_deg, p), RES))
    return ids


def rnd(g, step=5):
    return json.loads(json.dumps(mapping(g)), parse_float=lambda x: round(float(x), step))


inside = fill(area)
CELLS = {}
for c in sorted(inside | fill(outer)):
    lat, lon = h3.cell_to_latlng(c)
    poly = transform(to_m, Polygon([(x, y) for y, x in h3.cell_to_boundary(c)]))
    pt = Point(to_m(lon, lat))
    name = next((n for n, g in hoods if g.contains(pt)), None)
    if name is None:
        best = max(((g.intersection(poly).area, n) for n, g in hoods if g.intersects(poly)), default=(0, None))
        name = best[1] if best[0] > 0.1 * poly.area else None
    CELLS[c] = dict(id=c, lat=round(lat, 5), lon=round(lon, 5), in_area=c in inside, neighborhood=name, pop=0.0, households=0.0, median_income=None,
                    no_car_households=0.0, jobs=0, jobs_sector={f"CNS{i:02d}": 0 for i in range(1, 21)}, resident_workers=0,
                    transit_departures=[0] * 24, commercial_share=None, _poly=poly)
log(len(CELLS), "cells,", len(inside), "in area")
W, So, E_, N = (*to_deg(*outer.bounds[:2]), *to_deg(*outer.bounds[2:]))
W, So, E_, N = W - .01, So - .01, E_ + .01, N + .01


def cell_of(lat, lon):
    c = h3.latlng_to_cell(lat, lon, RES)
    return c if c in CELLS else None


feats = [dict(type="Feature", properties=dict(name="Downtown and Midtown" if AREA == "core" else "City of Sacramento", kind="area"), geometry=rnd(transform(to_deg, area.simplify(8))))]
for n, g in sorted(hoods, key=lambda x: x[0]):
    if AREA == "city" or n in CORE:
        feats.append(dict(type="Feature", properties=dict(name=n, kind="neighborhood", core=n in CORE), geometry=rnd(transform(to_deg, g.simplify(8)))))
write("area.geojson", dict(type="FeatureCollection", features=feats))

# ---------- 2. Zoning ----------
rows, zdate, zurl = layer("Zoning", "BASE_ZONE")
zones = [(f["properties"]["BASE_ZONE"], geom_m(f)) for f in rows]
zones = [(z, g) for z, g in zones if g is not None and not g.is_empty]
ztree = STRtree([g for _, g in zones])
for c in CELLS.values():
    hit = [zones[i] for i in ztree.query(c["_poly"], predicate="intersects")]
    zoned = unary_union([g.intersection(c["_poly"]) for _, g in hit]).area if hit else 0
    if zoned > 0.1 * c["_poly"].area:
        com = [g.intersection(c["_poly"]) for z, g in hit if z in COMMERCIAL]
        c["commercial_share"] = round(min(1, unary_union(com).area / zoned), 3) if com else 0.0
source("City of Sacramento zoning", "Share of each cell zoned for commerce (zones " + ", ".join(sorted(COMMERCIAL)) + ")", zurl, zdate, len(rows), "estimated", CITY_LICENCE)


def zone_at(pt):
    hit = [zones[i][0] for i in ztree.query(pt, predicate="intersects")]
    return next((z for z in hit if z in COMMERCIAL), hit[0] if hit else None)


# ---------- 3. Census blocks ----------
log("Census blocks")
r, u = newest([f"{CENSUS}/geo/tiger/TIGER{y}/TABBLOCK20/tl_{y}_06_tabblock20.zip" for y in (2026, 2025, 2024)])
with zipfile.ZipFile(io.BytesIO(r.content)) as z:
    dbf = io.BytesIO(z.read(next(n for n in z.namelist() if n.endswith(".dbf"))))
blocks, bg_blocks, total_blocks = {}, collections.defaultdict(list), 0
for rec in shapefile.Reader(dbf=dbf).iterRecords():
    total_blocks += 1
    g = rec["GEOID20"]
    if g[:5] in COUNTIES:
        blocks[g] = dict(cell=cell_of(float(rec["INTPTLAT20"]), float(rec["INTPTLON20"])), pop=int(rec["POP20"] or 0), hu=int(rec["HOUSING20"] or 0),
                         xy=to_m(float(rec["INTPTLON20"]), float(rec["INTPTLAT20"])))
        bg_blocks[g[:12]].append(blocks[g])
block_url, block_date = u, modified(r)
del dbf, r
log(len(blocks), "blocks read,", sum(b["cell"] is not None for b in blocks.values()), "in cells")

# ---------- 4. ACS ----------
ACS_YEAR = None


def acs(table):
    """Rows for our counties' block groups, the city and the counties. Negative codes mean missing."""
    global ACS_YEAR
    years = [ACS_YEAR] if ACS_YEAR else [TODAY.year - 1, TODAY.year - 2, TODAY.year - 3]
    r, u = newest([f"{CENSUS}/programs-surveys/acs/summary_file/{y}/table-based-SF/data/5YRData/acsdt5y{y}-{table.lower()}.dat" for y in years])
    ACS_YEAR = int(re.search(r"acsdt5y(\d{4})", u).group(1))
    keep = tuple("1500000US" + c for c in COUNTIES) + (CITY_PLACE,) + tuple("0500000US" + c for c in COUNTIES)
    out, head = {}, None
    for line in io.StringIO(r.text):
        v = line.rstrip("\r\n").split("|")
        if head is None:
            head = v
        elif v[0].startswith(keep):
            row = {}
            for k, x in zip(head[1:], v[1:]):
                if "_E" in k:
                    n = float(x) if x not in ("", ".", "null") else None
                    row[int(k.split("_E")[1])] = n if n is not None and n >= 0 else None
            out[v[0]] = row
    log(table, ACS_YEAR, len(out), "rows")
    return out, u, modified(r)


T = {t: acs(t) for t in ("B01003", "B11001", "B19013", "B25044", "B08302")}
P = "1500000US"
bgs = [g[len(P):] for g in T["B01003"][0] if g.startswith(P)]
check("Block groups match census blocks", set(bgs) == set(bg_blocks), f"{len(bgs):,} in the survey, {len(bg_blocks):,} in the block file")
income = collections.defaultdict(list)
city_direct = 0.0


def shares(bl, key):
    tot = sum(b[key] for b in bl)
    return [b[key] / tot for b in bl] if tot else [1 / len(bl)] * len(bl)


for g in bgs:
    bl = bg_blocks.get(g)
    if not bl:
        continue
    pop, hh, inc = T["B01003"][0][P + g].get(1), T["B11001"][0][P + g].get(1), T["B19013"][0][P + g].get(1)
    car = T["B25044"][0][P + g]
    nocar = car[3] + car[10] if car.get(3) is not None and car.get(10) is not None else None
    for b, ps, hs in zip(bl, shares(bl, "pop"), shares(bl, "hu")):
        b["est"] = (pop or 0) * ps
        if AREA == "city" and boundary.contains(Point(b["xy"])):
            city_direct += b["est"]
        c = CELLS.get(b["cell"])
        if c:
            c["pop"] += (pop or 0) * ps
            c["households"] += (hh or 0) * hs
            c["no_car_households"] += (nocar or 0) * hs
            if inc is not None and hh and hs:
                income[b["cell"]].append((inc, hh * hs))
for k, c in CELLS.items():
    if income[k]:
        c["median_income"] = round(sum(i * w for i, w in income[k]) / sum(w for _, w in income[k]))
    for f in ("pop", "households", "no_car_households"):
        c[f] = round(c[f], 1)
survey = f"{ACS_YEAR - 4}-{ACS_YEAR}"
for t, what, st in (("B01003", "People", "estimated"), ("B11001", "Households", "estimated"), ("B19013", "Household income (middle value; 250,001 means 250,000 or more)", "estimated"),
                    ("B25044", "Households without a car", "estimated"), ("B08302", "When workers leave home", "estimated")):
    source(f"Census American Community Survey {t}", what + (", shared out from block groups to cells" if t != "B08302" else ""), T[t][1], survey, sum(x.startswith(P) for x in T[t][0]) if t != "B08302" else 1, st, PUBLIC)
source("Census 2020 block counts", "People and homes per block, used to share out block group figures", block_url, block_date, len(blocks), "measured", PUBLIC)

gone = {t: sum(T[t][0][P + g].get(i) is None for g in bgs if g.startswith("06067") for i in cols) for t, cols in (("B01003", [1]), ("B11001", [1]), ("B25044", [3, 10]))}
check("No block group in the county lacks people, homes or cars", not any(gone.values()), f"missing values: {gone}")
sac = sum(v.get(1) or 0 for k, v in T["B01003"][0].items() if k.startswith(P + "06067"))
county = T["B01003"][0]["0500000US06067"][1]
check("Block group people add up to Sacramento County", abs(sac / county - 1) < .001, f"{sac:,.0f} against {county:,.0f}")
city_pop = T["B01003"][0][CITY_PLACE][1]
in_pop = sum(c["pop"] for c in CELLS.values() if c["in_area"])
if AREA == "city":
    check("People in cells match the Census figure for the city", abs(in_pop / city_pop - 1) < .05, f"{in_pop:,.0f} against {city_pop:,.0f} (blocks inside the outline: {city_direct:,.0f})")
    for f, t, cols in (("households", "B11001", [1]), ("no_car_households", "B25044", [3, 10])):
        a, b = sum(c[f] for c in CELLS.values() if c["in_area"]), sum(T[t][0][CITY_PLACE][i] for i in cols)
        check(f"{f} match the Census figure for the city", abs(a / b - 1) < .07, f"{a:,.0f} against {b:,.0f}")
else:
    want = sum(b.get("est", 0) for b in blocks.values() if area.contains(Point(b["xy"])))
    check("People in cells match blocks inside the outline", abs(in_pop / want - 1) < .1, f"{in_pop:,.0f} against {want:,.0f}")

# Leaving home: the Census groups the hours; wide groups are spread evenly.
v, hours = T["B08302"][0][CITY_PLACE], [0.0] * 24
for cols, hrs in (((2,), range(0, 5)), ((3, 4), [5]), ((5, 6), [6]), ((7, 8), [7]), ((9, 10), [8]), ((11,), [9]), ((12,), [10]), ((13,), [11]), ((14,), range(12, 16)), ((15,), range(16, 24))):
    for h in hrs:
        hours[h] += sum(v[c] for c in cols) / len(hrs) / v[1]
hours = [round(x, 5) for x in hours]
hours[7] = round(hours[7] + 1 - sum(hours), 5)
write("depart_time.json", dict(hours=hours, status="estimated", source=f"Census American Community Survey B08302, City of Sacramento, {v[1]:,.0f} workers who travel to work. Counts are measured; midnight-5am, noon-4pm and 4pm-midnight are published as single groups and spread evenly here.", date=survey))
check("Departure shares add up to 1", abs(sum(hours) - 1) < 1e-6 and min(hours) >= 0, round(sum(hours), 6))

# ---------- 5. LODES jobs and commutes ----------
log("Jobs")
LODES = "https://lehd.ces.census.gov/data/lodes/LODES8/ca"
r, u = newest([f"{LODES}/wac/ca_wac_S000_JT00_{y}.csv.gz" for y in range(TODAY.year - 1, TODAY.year - 6, -1)])
LY = int(re.search(r"_(\d{4})\.csv", u).group(1))


def gz(r):
    return csv.reader(io.TextIOWrapper(gzip.GzipFile(fileobj=io.BytesIO(r.content))))


it = gz(r)
head = next(it)
ix = {k: i for i, k in enumerate(head)}
n = county_jobs = 0
unknown_jobs = 0
for row in it:
    b = row[ix["w_geocode"]]
    if b[:5] not in COUNTIES:
        continue
    n += 1
    j = int(row[ix["C000"]])
    county_jobs += j if b[:5] == "06067" else 0
    if b not in blocks:
        unknown_jobs += j
        continue
    c = CELLS.get(blocks[b]["cell"])
    if c:
        c["jobs"] += j
        for i in range(1, 21):
            c["jobs_sector"][f"CNS{i:02d}"] += int(row[ix[f"CNS{i:02d}"]])
check("Every job's block is in the block file", unknown_jobs == 0, f"{unknown_jobs} jobs unmatched")
check("Jobs in Sacramento County are plausible", 500_000 < county_jobs < 1_000_000, f"{county_jobs:,}")
source("Census LODES workplaces", "Jobs by block and sector", u, str(LY), n, "measured", PUBLIC)
u = f"{LODES}/rac/ca_rac_S000_JT00_{LY}.csv.gz"
it = gz(fetch(u))
head, n = next(it), 0
hi, ci = head.index("h_geocode"), head.index("C000")
for row in it:
    b = blocks.get(row[hi])
    if b:
        n += 1
        if b["cell"]:
            CELLS[b["cell"]]["resident_workers"] += int(row[ci])
source("Census LODES homes", "Workers by home block", u, str(LY), n, "measured", PUBLIC)
log("Commutes")
flow = collections.Counter()
for part in ("main", "aux"):  # aux = people who live outside California
    u = f"{LODES}/od/ca_od_{part}_JT00_{LY}.csv.gz"
    r = fetch(u)
    n = 0
    with gzip.open(io.BytesIO(r.content), "rt") as f:
        head = next(f).rstrip().split(",")
        assert head[:3] == ["w_geocode", "h_geocode", "S000"], head
        for line in f:
            w, h, s = line.split(",", 3)[:3]
            wb, hb = blocks.get(w), blocks.get(h)
            wc, hc = wb and wb["cell"], hb and hb["cell"]
            if wc or hc:
                flow[hc or "OUT", wc or "OUT"] += int(s)
                n += 1
    source(f"Census LODES commutes ({'homes in California' if part == 'main' else 'homes in other states'})", "Home and work block pairs", u, str(LY), n, "measured", PUBLIC)
commute = [[h, w, j] for (h, w), j in sorted(flow.items())]
write("commute.json", commute)
tj, tw = sum(c["jobs"] for c in CELLS.values()), sum(j for _, w, j in commute if w != "OUT")
check("Commutes add up to jobs", abs(tw / tj - 1) < .005, f"{tw:,} commuters into cells against {tj:,} jobs")
tr, th = sum(c["resident_workers"] for c in CELLS.values()), sum(j for h, _, j in commute if h != "OUT")
check("Commutes add up to resident workers", abs(th / tr - 1) < .02, f"{th:,} against {tr:,} (people working in other states are not in the pairs)")
in_jobs = sum(c["jobs"] for c in CELLS.values() if c["in_area"])
check("Jobs in the area are a sensible part of the county", (60_000 if AREA == "core" else 200_000) < in_jobs < county_jobs * .75, f"{in_jobs:,} of {county_jobs:,}")

# ---------- 6. Buses and light rail ----------
log("Transit")
feeds, errs = [], []
for u in ("https://apps.sacrt.com/gtfs/srtd/google_transit.zip", "https://storage.googleapis.com/storage/v1/b/mdb-latest/o/us-california-sacramento-regional-transit-gtfs-3621.zip?alt=media"):
    try:
        z = zipfile.ZipFile(io.BytesIO(fetch(u).content))
    except Exception as e:
        errs.append(f"{u}: {e}"[:200])
        continue

    def gtfs(n, z=z):
        return csv.DictReader(io.TextIOWrapper(z.open(n), "utf-8-sig")) if n in z.namelist() else iter(())
    cal, exc = list(gtfs("calendar.txt")), list(gtfs("calendar_dates.txt"))
    days = [c["start_date"] for c in cal] + [c["date"] for c in exc if c["exception_type"] == "1"]
    ends = [c["end_date"] for c in cal] + [c["date"] for c in exc if c["exception_type"] == "1"]
    feeds.append((max(ends), min(days), u, gtfs, cal, exc))
    if max(ends) >= TODAY.strftime("%Y%m%d"):
        break
if not feeds:
    raise RuntimeError("No SacRT timetable: " + "; ".join(errs))
end, start, gurl, gtfs, cal, exc = max(feeds, key=lambda f: f[0])
trips = {t["trip_id"]: t["service_id"] for t in gtfs("trips.txt")}
per_service = collections.Counter(trips.values())


def running(day):
    d, name = day.strftime("%Y%m%d"), day.strftime("%A").lower()
    on = {c["service_id"] for c in cal if c["start_date"] <= d <= c["end_date"] and c[name] == "1"}
    on |= {x["service_id"] for x in exc if x["date"] == d and x["exception_type"] == "1"}
    return on - {x["service_id"] for x in exc if x["date"] == d and x["exception_type"] == "2"}


d0, d1 = (dt.datetime.strptime(x, "%Y%m%d").date() for x in (start, end))
span = [d0 + dt.timedelta(i) for i in range((d1 - d0).days + 1)]
span = [d for d in span if d.weekday() in (1, 2, 3)]
# Weeks clear of public holidays and the usual school breaks.
TERM = (((1, 20), (2, 10)), ((2, 24), (3, 20)), ((4, 14), (5, 20)), ((9, 9), (11, 6)))
term = [d for d in span if any(a <= (d.month, d.day) <= b for a, b in TERM)]
if not term:
    NOTES.append("The SacRT timetable covers no ordinary school-term weeks, so another weekday was used.")
span = term or span
counts = {d: sum(per_service[s] for s in running(d)) for d in span}
usual = collections.Counter(counts.values()).most_common(1)[0][0]  # the ordinary day, not a holiday
usual_days = [d for d in span if counts[d] == usual]
day = usual_days[len(usual_days) // 2]
on = running(day)
stop_cell = {s["stop_id"]: cell_of(float(s["stop_lat"]), float(s["stop_lon"])) for s in gtfs("stops.txt") if s.get("stop_lat")}
times, used = collections.defaultdict(list), 0
for st in gtfs("stop_times.txt"):
    if trips.get(st["trip_id"]) in on:
        times[st["trip_id"]].append((int(st["stop_sequence"]), st["stop_id"], st["departure_time"]))
check("No headway-only trips in the timetable", not list(gtfs("frequencies.txt")), "frequencies.txt is empty or absent")
for seq in times.values():
    for _, stop, t in sorted(seq)[:-1]:  # nobody boards at the last stop
        c = stop_cell.get(stop)
        if c and t:
            CELLS[c]["transit_departures"][int(t.split(":")[0]) % 24] += 1
            used += 1
if end < TODAY.strftime("%Y%m%d"):
    NOTES.append(f"The newest SacRT timetable ended {d1}.")
check("Transit day is an ordinary term-time weekday", bool(term), day.strftime("%A %d %B %Y"))
check("Weekday departures found", used > 5000, f"{used:,} departures, {len(times):,} trips, on {day}")
source("SacRT timetable (GTFS)", f"Bus and light rail departures on an ordinary weekday, {day}; timetable runs {d0} to {d1}", gurl, day.isoformat(), used, "measured", "SacRT open data terms")

# ---------- 7. OpenStreetMap ----------
log("OpenStreetMap")
KEYS = ("shop", "amenity", "leisure", "healthcare")
VKEYS = ("disused:shop", "disused:amenity", "abandoned:shop", "abandoned:amenity")


def osm_type(t):
    """First matching type; a tag may hold several values, as in hairdresser;beauty."""
    return next((LOOKUP[k, v.strip()] for k in KEYS for v in t.get(k, "").split(";") if (k, v.strip()) in LOOKUP), None)


def wanted(t):
    return osm_type(t) or t.get("shop") == "vacant" or any(k in t for k in VKEYS)


def from_overpass(host):
    vals = collections.defaultdict(set)
    for (k, v) in LOOKUP:
        vals[k].add(v)
    vals["shop"].add("vacant")
    box = f"({So:.4f},{W:.4f},{N:.4f},{E_:.4f})"
    q = "[out:json][timeout:180];(" + "".join(f'nwr["{k}"~"(^|; ?)({"|".join(sorted(v))})(;|$)"]{box};' for k, v in vals.items()) + "".join(f'nwr["{k}"]{box};' for k in VKEYS) + ");out meta center;"
    j = fetch(f"https://{host}/api/interpreter", "post", data={"data": q}, timeout=(20, 240)).json()
    if j.get("remark"):
        raise RuntimeError(j["remark"])
    out = []
    for e in j["elements"]:
        p = e if e["type"] == "node" else e.get("center")
        if p:
            out.append(dict(id=f"{e['type']}/{e['id']}", lat=p["lat"], lon=p["lon"], tags=e["tags"], date=e["timestamp"][:10]))
    return out, j["osm3s"]["timestamp_osm_base"][:10], f"https://{host}/api/interpreter"


def from_bbbike():
    import osmium
    u = "https://download.bbbike.org/osm/bbbike/Sacramento/Sacramento.osm.pbf"
    r = fetch(u)
    p = RAW / "bbbike.osm.pbf"
    p.write_bytes(r.content)
    b = osmium.io.Reader(str(p)).header().box()
    if not (b.valid() and b.bottom_left.lat <= So and b.bottom_left.lon <= W and b.top_right.lat >= N and b.top_right.lon >= E_):
        raise RuntimeError("The BBBike extract does not cover the whole area")
    out = []
    for o in osmium.FileProcessor(str(p)).with_locations().with_filter(osmium.filter.KeyFilter(*KEYS, *VKEYS)):
        t = {x.k: x.v for x in o.tags}
        if not wanted(t):
            continue
        if o.is_node():
            lat, lon = o.lat, o.lon
        elif o.is_way():
            pts = [(n.lat, n.lon) for n in o.nodes if n.location.valid()]
            if not pts:
                continue
            lat, lon = (sum(x) / len(pts) for x in zip(*pts))
        else:
            continue  # a handful of multi-part outlines; the live servers include them
        out.append(dict(id=f"{'node' if o.is_node() else 'way'}/{o.id}", lat=lat, lon=lon, tags=t, date=o.timestamp.date().isoformat()))
    return out, modified(r), u


osm, errs = None, []
for name, fn in (("overpass.private.coffee", lambda: from_overpass("overpass.private.coffee")), ("overpass.kumi.systems", lambda: from_overpass("overpass.kumi.systems")),
                 ("overpass-api.de", lambda: from_overpass("overpass-api.de")), ("BBBike", from_bbbike)):
    try:
        osm = fn()
        if len(osm[0]) < 500:
            raise RuntimeError(f"only {len(osm[0])} places")
        break
    except Exception as e:
        osm = None
        errs.append(f"{name}: {e}"[:200])
        log("OpenStreetMap server failed:", errs[-1])
if not osm:
    raise RuntimeError("No OpenStreetMap server worked: " + "; ".join(errs))
if errs:
    NOTES.append("OpenStreetMap servers that failed this time: " + "; ".join(errs))
osm, osm_date, osm_url = osm
PERSON = re.compile(r"\b(dr|dds|dmd|md|do|dpm|phd|lcsw|mft|od|dc|family (day|child) ?care)\b|\bd\.?d\.?s\b|\bm\.d\b", re.I)


HEALTH = re.compile(r"dent|smile|ortho|oral|clinic|medic|health|care|cent(er|re)|hospital|wellness|parenthood|kaiser|sutter|dignity|mercy|associates|group|urgent|physical|therapy|acupunct|eye|vision|family|pediatric", re.I)


def public_name(t, kind):
    """Shop names are public, but practices named after a person are left unnamed."""
    n = (t.get("name") or t.get("brand") or "").strip()
    if not n or (kind in ("clinic", "dentist", "childcare", "pet") and PERSON.search(n)) or (kind in ("clinic", "dentist") and not HEALTH.search(n)) or re.search(r"@|\d{3}[-. ]\d{4}", n):
        return None
    return n


biz, seen, hidden = [], collections.defaultdict(list), 0
for e in sorted(osm, key=lambda e: (not e["id"].startswith("node"), e["id"])):
    t = e["tags"]
    kind = osm_type(t)
    c = cell_of(e["lat"], e["lon"])
    if not kind or not c or t.get("opening_hours") in ("closed", "off") or t.get("disused") == "yes" or t.get("abandoned") == "yes":
        continue
    name = public_name(t, kind)
    hidden += name is None and bool(t.get("name"))
    x, y = to_m(e["lon"], e["lat"])
    if any(name and name == n2 and math.hypot(x - x2, y - y2) < 60 for n2, x2, y2 in seen[kind]):
        continue  # the same shop drawn twice, as a point and as a building
    seen[kind].append((name, x, y))
    biz.append(dict(id=e["id"], name=name, type=kind, source="osm", lat=round(e["lat"], 5), lon=round(e["lon"], 5), cell=c, date=e["date"], _p=Point(x, y), _t=t))
source("OpenStreetMap businesses", "Active businesses of our 20 types. Volunteer map: some are missing or out of date", osm_url, osm_date, len(biz), "measured", OSM_LICENCE)
osm_counts = collections.Counter(b["type"] for b in biz)
shapes = collections.Counter(b["id"].split("/")[0] for b in biz)
log(dict(osm_counts), "by shape:", dict(shapes), "names withheld:", hidden)
check("Points, outlines and multi-part outlines all read", shapes["node"] and shapes["way"], dict(shapes))
check("Businesses found in OpenStreetMap", len(biz) > (400 if AREA == "core" else 1500), f"{len(biz):,}")

# ---------- 8. Empty spaces ----------
log("Business register")
ABBR = {"STREET": "ST", "AVENUE": "AVE", "AV": "AVE", "BOULEVARD": "BLVD", "DRIVE": "DR", "ROAD": "RD", "LANE": "LN", "COURT": "CT", "PLACE": "PL", "PARKWAY": "PKWY", "HIGHWAY": "HWY", "CIRCLE": "CIR",
        "WAY": "WAY", "NORTH": "N", "SOUTH": "S", "EAST": "E", "WEST": "W"}


def addr_key(num, street):
    num = re.match(r"\s*(\d+)", str(num or ""))
    words = re.sub(r"[^A-Z0-9 ]", " ", str(street or "").upper()).split()
    return (int(num.group(1)), " ".join(ABBR.get(w, w) for w in words)) if num and words else None


def unit_key(u):
    u = re.sub(r"\b(STE|SUITE|UNIT|APT)\b|[^A-Z0-9]", "", str(u or "").upper())
    return u or None


STOREFRONT = re.compile(r"retail|restaurant|cafe|food - other|beauty - parlor|barber|convenience|grocer|medical office|dental office|fitness|pet care|laundr|massage - est|bars|liquor|pharmac|day care|automotive|hotel|entertain|bakery|veterin", re.I)
# Not proof that a lot is in use.
WEAK_USE = re.compile(r"rental|parking|billboard|mobile|sidewalk|vending|seasonal|contractor|non-?profit|real estate|property|online|delivery|trucking|consultant|cottage", re.I)
BUSINESS_WORD = re.compile(r"\b(market|mart|foods?|grocery|store|shop|pharmacy|drugs?|cafe|coffee|tea|restaurant|grill|pizza|pizzeria|taqueria|tacos?|sushi|ramen|noodles?|pho|bbq|burgers?|chicken|kitchen|bistro|eatery|diner|deli|bar|pub|tavern|lounge|brewing|brewery|taproom|bakery|donuts?|doughnuts?|bagels?|laundromat|laundry|cleaners|wash|buffet|cuisine|express|house|liquor|gas|thai|china|chinese|mexican|indian|vietnamese|korean|japanese)\b", re.I)
# Phones, account numbers and mailing addresses are never requested. Owner names are read only in memory, to hide business names that contain them.
rows, rdate, rurl = layer("account_data_with_header_NEW", "OBJECTID,Business_Name,Principal_Owner_First_name,Principal_Owner_Last_Name,Business_Description,Business_Start_Date,Business_Close_Date,Current_Expire_Date,Current_License_Status,Location_Street_Number,Location_Direction,Location_Street_Name,Location_Street_Type,Location_Unit,Location_City", geometry=False, name="business register")
now_ms = time.time() * 1000
register, any_use, wanted_rows = collections.defaultdict(list), collections.defaultdict(list), []


def register_name(a, kind):
    """Publish a register name only when it is plainly a shop's name and holds no part of the owner's name."""
    n = re.sub(r"\s+", " ", a["Business_Name"] or "").strip()
    owner = set(re.findall(r"[a-z]{3,}", f"{a['Principal_Owner_First_name'] or ''} {a['Principal_Owner_Last_Name'] or ''}".lower())) if a["Principal_Owner_First_name"] else set()
    if kind in ("hair_beauty", "clinic", "dentist", "childcare", "pet") or not BUSINESS_WORD.search(n) or PERSON.search(n) or owner & set(re.findall(r"[a-z]{3,}", re.sub(r"'s\b", "", n.lower()))) or re.search(r"@|\d{3}[-. ]?\d{4}", n):
        return None
    return n.title().replace("'S", "'s")


for f in rows:
    a = {k: (v.strip() if isinstance(v, str) else v) for k, v in f["attributes"].items()}
    what = a["Business_Description"] or ""
    if a["Current_License_Status"] != "Active" or a["Business_Close_Date"] or (a["Current_Expire_Date"] or 0) < now_ms or (a["Location_City"] or "").upper() != "SACRAMENTO":
        continue
    direction = "" if a["Location_Direction"] in (None, "ON FILE") else a["Location_Direction"]
    k = addr_key(a["Location_Street_Number"], f"{direction} {a['Location_Street_Name'] or ''} {a['Location_Street_Type'] or ''}")
    if not k:
        continue
    t0 = a["Business_Start_Date"]
    row = dict(key=k, unit=unit_key(a["Location_Unit"]), start=dt.datetime.fromtimestamp(t0 / 1000, dt.timezone.utc).date().isoformat() if t0 and t0 > 0 else "")
    if not WEAK_USE.search(what):
        any_use[k].append(row)
    if STOREFRONT.search(what) and "Online" not in what:
        register[k].append(row)
    if what in REGISTER_TYPES:
        kind = REGISTER_TYPES[what]
        wanted_rows.append(dict(row, type=kind, oid=a["OBJECTID"], name=register_name(a, kind), match=re.sub(r"[^a-z0-9 ]", "", (a["Business_Name"] or "").lower())))
del rows[:]
check("Business register has usable addresses", len(register) > 1000, f"{len(register):,} addresses with an active storefront-type licence")

log("City addresses")
# Only addresses the City marks as business, or resident and business. Home addresses are never used.
addr_rows, adate, aurl = layer("All_Addresses", "FULLADDRESS,ADDRESSTYPE,APN_NODASH", lid=2, where="ADDRESSTYPE IN ('B','RB')", name="business addresses")
places = collections.defaultdict(list)
for f in addr_rows:
    a, g = f["properties"], geom_m(f)
    num, _, rest = re.sub(r"\s*(#|\bSTE\b|\bUNIT\b).*", "", (a["FULLADDRESS"] or "").upper()).strip().partition(" ")
    k = addr_key(num, rest)
    if k and g is not None and not g.is_empty:
        places[k].append((a["ADDRESSTYPE"], a["APN_NODASH"], g))
source("City of Sacramento addresses", "Finds the lot for each register address; only addresses marked as business are used", aurl, adate, len(addr_rows), "measured", CITY_LICENCE)

log("Matching the register to the map")
why, candidates, done = collections.Counter(), collections.defaultdict(list), set()
closed_units = [(addr_key(e["tags"].get("addr:housenumber"), e["tags"].get("addr:street")), e["date"]) for e in osm if any(k in e["tags"] for k in VKEYS) or e["tags"].get("shop") == "vacant"]
closed_units = {k: d for k, d in closed_units if k}
for x in sorted(wanted_rows, key=lambda x: (x["name"] is None, x["oid"])):
    lots = places.get(x["key"])
    if not lots:
        why["not at an address the City marks as business (home, mobile or outside the city)"] += 1
        continue
    kinds = {l[0] for l in lots}
    g = max((l[2] for l in lots), key=lambda g: g.area)
    pt = g.representative_point()
    lon, lat = to_deg(pt.x, pt.y)
    c = cell_of(lat, lon)
    if not c:
        why["outside the area"] += 1
    elif "B" not in kinds and (zone_at(pt) or "R").startswith("R") and zone_at(pt) != "RMX" and zone_at(pt) != "RO":
        why["home and business address in a housing zone"] += 1
    elif (x["type"], x["key"], x["unit"]) in done:
        why["second licence for the same premises"] += 1
    elif x["start"] <= closed_units.get(x["key"], ""):
        why["map says this place closed after the licence began"] += 1
    else:
        done.add((x["type"], x["key"], x["unit"]))
        candidates[GROUP.get(x["type"], x["type"])].append(dict(x, cell=c, lat=round(lat, 5), lon=round(lon, 5), _p=pt, _g=unary_union([l[2] for l in lots])))
GENERIC = set("the and of inc llc corp co restaurant cafe market store shop sacramento food foods pharmacy dental dentistry clinic salon medical bar grill".split())


def words(n):
    return {w for w in re.sub(r"[^a-z0-9 ]", "", (n or "").lower()).split() if len(w) > 2} - GENERIC


in_osm, added = collections.Counter(), []
for grp, cands in candidates.items():
    mapped = [b for b in biz if GROUP.get(b["type"], b["type"]) == grp]
    free = set(range(len(mapped)))
    tree = STRtree([b["_p"] for b in mapped]) if mapped else None
    left = []
    for x in cands:  # first by name, close by
        near = [i for i in (tree.query(x["_g"].buffer(100)) if tree else []) if i in free and mapped[i]["_p"].distance(x["_g"]) < 100]
        hit = next((i for i in near if words(mapped[i]["_t"].get("name")) & words(x["match"])), None)
        if hit is None:
            left.append(x)
        else:
            free.discard(hit)
            in_osm[x["type"]] += 1
    for x in left:  # then by place: each mapped business on the lot accounts for one licence
        near = [i for i in (tree.query(x["_g"].buffer(20)) if tree else []) if i in free and mapped[i]["_p"].distance(x["_g"]) < 20]
        same = [i for i in free if addr_key(mapped[i]["_t"].get("addr:housenumber"), mapped[i]["_t"].get("addr:street")) == x["key"]]
        hit = min(same or near, key=lambda i: mapped[i]["_p"].distance(x["_p"]), default=None)
        if hit is None:
            added.append(dict(id=f"reg-{x['oid']}", name=x["name"], type=x["type"], source="city_register", lat=x["lat"], lon=x["lon"], cell=x["cell"], date=rdate, _p=x["_p"], _t={}))
        else:
            free.discard(hit)
            in_osm[x["type"]] += 1
biz += added
reg_counts = collections.Counter(b["type"] for b in added)
by_type = collections.Counter(b["type"] for b in biz)
coverage = {t: dict(osm=osm_counts[t], register_added=reg_counts[t], register_already_in_osm=in_osm[t], register_has_this_type=t in REGISTER_TYPES.values()) for t, _ in TYPES}
log("Added from the register:", dict(reg_counts), "already on the map:", dict(in_osm), "not used:", dict(why))
check("Businesses found", len(biz) > (450 if AREA == "core" else 2000), f"{len(biz):,}: {len(biz) - len(added):,} from OpenStreetMap, {len(added):,} from the City register")
check("Every business type found", all(by_type[t] for t, _ in TYPES), f"none of: {[t for t, _ in TYPES if not by_type[t]] or 'nothing missing'}")
source("City business tax register", "Active licences in clear categories at business addresses that are not on OpenStreetMap; placed at the middle of the lot. Also used to see whether empty places are in use. Owner details are never kept, and names that could be a person's are hidden", rurl, rdate, len(added), "measured", CITY_LICENCE)

spaces, dropped = [], collections.Counter()
btree = STRtree([b["_p"] for b in biz])
lots_at = {k: {l[1] for l in v} for k, v in places.items()}
for e in osm:
    t = e["tags"]
    former = [t[k] for k in VKEYS if k in t]
    is_shop = t.get("shop") == "vacant" or any(k in t for k in ("disused:shop", "abandoned:shop")) or any(t.get(k) in PREMISES for k in ("disused:amenity", "abandoned:amenity"))
    c = cell_of(e["lat"], e["lon"])
    if not is_shop or not c:
        continue
    if any(t.get(k) not in (None, "vacant") for k in ("shop", "amenity", "office", "craft")) or t.get("leisure") == "fitness_centre":
        dropped["unit in use again on the map"] += 1
        continue
    pt = Point(to_m(e["lon"], e["lat"]))
    street = t.get("addr:street")
    address = f"{t['addr:housenumber']} {street}" + (f" {t['addr:unit']}" if t.get("addr:unit") else "") if street and t.get("addr:housenumber") else None
    key, unit = addr_key(t.get("addr:housenumber"), street), unit_key(t.get("addr:unit"))
    ev = ["OpenStreetMap marks this unit as vacant" if t.get("shop") == "vacant" else "OpenStreetMap marks the last business here as closed"]
    was = next((v.replace("_", " ") for v in former if v not in ("yes", "vacant")), None)
    if was:
        ev.append(f"last use: {was}")
    if not key:  # ask the City which parcel address this point falls in
        got = arc(f"{CITY}/All_Addresses/FeatureServer/2/query", {"geometry": f"{e['lon']},{e['lat']}", "geometryType": "esriGeometryPoint", "inSR": 4326, "spatialRel": "esriSpatialRelIntersects", "outFields": "FULLADDRESS", "returnGeometry": "false"})["features"]
        names = {(f["attributes"]["FULLADDRESS"] or "").strip() for f in got} - {""}
        if len(names) == 1:
            address = names.pop()
            num, _, rest = address.partition(" ")
            key = addr_key(num, rest)
            ev.append("address is that of the City parcel it stands on")
    lic = register.get(key, []) if key else []
    if any(x["start"] > e["date"] and x["unit"] == unit for x in lic):
        dropped["newer active licence at the same address"] += 1
        continue
    if lic:
        ev.append(f"the City register lists {len(lic)} active storefront licence{'s' if len(lic) > 1 else ''} at this street address, so check it is still empty")
    elif key:
        ev.append("the City register lists no active storefront licence at this address")
    spaces.append(dict(id=f"osm-{e['id'].replace('/', '-')}", kind="vacant_unit", lat=round(e["lat"], 5), lon=round(e["lon"], 5), cell=c, address=address, zone=zone_at(pt), size_sqft=None, size_status="unknown",
                       rent=None, condition=None, source="OpenStreetMap", date=e["date"], evidence="; ".join(ev) + ".", allowed_types=None))
units = len(spaces)
source("OpenStreetMap empty units", "Shops marked vacant, disused or abandoned", osm_url, osm_date, units, "measured", OSM_LICENCE)

log("Vacant lots")
rows, ldate, lurl = layer("Vacant_Lot_Program", "CASE_NUMBER,APN,ADDRESS,CASE_STATUS")
lot_addresses = collections.defaultdict(set)
for f in rows:
    num, _, rest = (f["properties"]["ADDRESS"] or "").partition(" ")
    if addr_key(num, rest):
        lot_addresses[addr_key(num, rest)].add(f["properties"]["APN"])
built = collections.defaultdict(list)
for svc in ("BldgPermitIssued_Archive", "BldgPermitIssued_CurrentYear"):
    got, pdate, purl = layer(svc, "Parcel_No,Current_Status,Status_Date", geometry=False, where="Sub_Type='New Building' AND Category<>'Private Garage'", name=f"{svc}, new buildings")
    for f in got:
        a = f["attributes"]
        if re.search(r"/(\d{4})$", a["Status_Date"] or ""):
            built[a["Parcel_No"]].append((int(a["Status_Date"][-4:]), a["Current_Status"]))
source("City building permits", "New-building permits, used to leave out lots that have since been built on", purl, pdate, sum(map(len, built.values())), "measured", CITY_LICENCE)
statuses = collections.Counter(f["properties"]["CASE_STATUS"] for f in rows)
check("Vacant lot cases include open ones", statuses.get("Open", 0) > 0, dict(statuses))
parcels = {}
for f in rows:
    p, g = f["properties"], geom_m(f)
    if p["CASE_STATUS"] != "Open" or g is None or g.is_empty:
        dropped["case not open or no shape"] += 1
        continue
    k = p["APN"] or p["CASE_NUMBER"]
    if k in parcels:
        dropped["second case on the same lot"] += 1
        if p["CASE_NUMBER"] <= parcels[k][0]["CASE_NUMBER"]:
            continue
    parcels[k] = (p, g)  # keep the newest case
for apn, (p, g) in sorted(parcels.items()):
    pt = g.representative_point()
    lon, lat = to_deg(pt.x, pt.y)
    c, z = cell_of(lat, lon), zone_at(pt)
    sqft = round(g.area * 10.76391)
    if not c:
        dropped["lot outside the area"] += 1
    elif z not in COMMERCIAL:
        dropped["lot not zoned for commerce"] += 1
    elif sqft < MIN_LOT_SQFT:
        dropped[f"lot under {MIN_LOT_SQFT} sq ft"] += 1
    elif len(btree.query(g, predicate="intersects")):
        dropped["lot has an active business"] += 1
    else:
        # Case numbers all look like 26-004880: two-digit year, then a serial number.
        m = re.fullmatch(r"(\d\d)-\d{6}", p["CASE_NUMBER"] or "")
        year = 2000 + int(m.group(1)) if m and 15 <= int(m.group(1)) <= TODAY.year - 2000 else None
        num, _, rest = (p["ADDRESS"] or "").partition(" ")
        key = addr_key(num, rest)
        parcels_here = lots_at.get(key, set()) | lot_addresses.get(key, set())
        permits = [x for x in built.get(apn, []) if year and x[0] > year]
        if any(st in ("Finaled", "Certificate of Occupancy", "Certificate of Compliance") for _, st in permits):
            dropped["new building finished since the case"] += 1
            continue
        if any_use.get(key) and len(parcels_here) <= 1:
            dropped["active licence at the lot's address"] += 1
            continue
        ev = [f"Listed in the City's Vacant Lot Program (case {p['CASE_NUMBER']}" + (f"; the number shows it was opened in {year})" if year else ")")]
        ev.append("Every case in that list is marked open, so this does not prove the lot is empty now")
        if permits and any(st in ("Issued", "Temporary C of O") for _, st in permits):
            ev.append(f"A new-building permit was issued in {max(y for y, _ in permits)}, so building may be under way")
        if any_use.get(key):
            ev.append("An active business licence uses the same street address, which covers more than one lot")
        ev.append("Size is measured from the City's lot outline")
        spaces.append(dict(id=f"lot-{apn}", kind="vacant_lot", lat=round(lat, 5), lon=round(lon, 5), cell=c, address=(p["ADDRESS"] or "").strip() or None, zone=z, size_sqft=sqft, size_status="measured", rent=None, condition=None,
                           source="City of Sacramento Vacant Lot Program", date=str(year) if year else None, evidence=". ".join(ev) + ".", allowed_types=None))
source("City Vacant Lot Program", "Lots listed in zones for commerce, less those that show signs of use", lurl, ldate, len(spaces) - units, "measured", CITY_LICENCE)
log("Spaces:", units, "units,", len(spaces) - units, "lots. Left out:", dict(dropped))
check("Empty spaces found", units >= (3 if AREA == "core" else 15) and len(spaces) - units >= (5 if AREA == "core" else 50), f"{units} units, {len(spaces) - units} lots; left out {dict(dropped)}")

NOTES.append("Allowed uses are not filled in: the City code site (codelibrary.amlegal.com) refused automated access (HTTP 403).")

# ---------- 9. Household spending ----------
log("Spending")
ITEMS = {"grocery": (["FOODHOME"], "Food at home, bought at any shop"), "pharmacy": (["DRUGS"], "Medicines, after insurance"), "bar": (["ALCAWAY"], "Alcohol away from home, including in restaurants"),
         "gym": (["620111"], "Social, recreation and health club memberships; wider than gyms"), "hair_beauty": (["650310"], "Personal care services"),
         "laundry": (["440210", "440120", "340520", "340530"], "Laundry and dry cleaning, coin-operated or not"), "clothing": (["APPAREL"], "Clothing, shoes and related services, bought anywhere including online"),
         "hardware": (["320420", "320430", "320902"], "Power tools, hand tools and other hardware"), "childcare": (["670320"], "Babysitting, childcare, daycare and preschool"),
         "clinic": (["560110"], "Physicians' services, out of pocket only"), "dentist": (["560210"], "Dental services, out of pocket only"), "pet": (["PETS"], "Pet food, supplies, services and vets"),
         "bookstore": (["590230"], "Books, including digital, bought anywhere"), "bike": (["600310"], "Bicycles")}
EAT = ("restaurant", "fast_food", "cafe")
codes = ["INCBEFTX", "FOODAWAY"] + [c for cs, _ in ITEMS.values() for c in cs]
BLS = "https://api.bls.gov/publicAPI/v1/timeseries/data/"
try:
    ids, data = [f"CXU{c}LB01{q:02d}M" for c in codes for q in range(2, 7)], {}
    for i in range(0, len(ids), 25):  # free limit: 25 series a query, 25 queries a day
        j = fetch(BLS, "post", json=dict(seriesid=ids[i:i + 25], startyear=str(TODAY.year - 5), endyear=str(TODAY.year))).json()
        if j["status"] != "REQUEST_SUCCEEDED":
            raise RuntimeError(f"{j['status']}: {j.get('message')}")
        for s in j["Results"]["series"]:
            data[s["seriesID"]] = {d["year"]: float(d["value"].replace(",", "")) for d in s["data"] if re.fullmatch(r"[\d,.]+", d["value"])}

    def by_fifth(cs):
        """Newest year in which income and every item have all five figures."""
        ok = [y for y in data["CXUINCBEFTXLB0102M"] if all(y in data.get(f"CXU{c}LB01{q:02d}M", {}) for c in cs + ["INCBEFTX"] for q in range(2, 7))]
        if not ok:
            return None, None
        y = max(ok)
        return y, [[data[f"CXUINCBEFTXLB01{q:02d}M"][y], sum(data[f"CXU{c}LB01{q:02d}M"][y] for c in cs)] for q in range(2, 7)]
    spending = {}
    for t, (cs, note) in ITEMS.items():
        y, v = by_fifth(cs)
        if v:
            spending[t] = dict(by_income=v, year=int(y), status="measured", source=f"BLS Consumer Expenditure Survey, national, item {'+'.join(cs)}", note=note + ". US average, not Sacramento.")
        else:
            NOTES.append(f"No complete spending figures for {t} ({'+'.join(cs)}).")
    y, v = by_fifth(["FOODAWAY"])
    if v:
        tot = sum(by_type[t] for t in EAT)
        for t in EAT:
            sh = by_type[t] / tot
            spending[t] = dict(by_income=[[i, round(d * sh, 1)] for i, d in v], year=int(y), status="estimated", source="BLS Consumer Expenditure Survey, national, item FOODAWAY, split by local outlet counts",
                               note=f"One BLS figure covers all food away from home, including school, work and travel meals. {sh:.0%} is given to this type because it has {by_type[t]} of the {tot} places to eat mapped here. This assumes the average place of each type sells the same. US average, not Sacramento.")
    check("Spending for most business types", len(spending) >= 14, f"{len(spending)} types: {', '.join(sorted(spending))}")
    check("Income rises across the five groups", all(a[0] < b[0] for s in spending.values() for a, b in zip(s["by_income"], s["by_income"][1:])), [x[0] for x in v or []])
    source("BLS Consumer Expenditure Survey", "Household spending by income fifth (US)", BLS, str(max(s["year"] for s in spending.values())), sum(map(len, data.values())), "measured", PUBLIC)
except Exception as e:
    old = CLEAN / "spending.json"
    if not old.exists():
        raise
    log("BLS failed, keeping the last good figures:", e)
    NOTES.append(f"BLS did not answer this time ({str(e)[:150]}); the last good spending figures are kept.")
    spending = json.loads(old.read_text(encoding="utf-8"))
    prev = [s for s in json.loads((CLEAN / "sources.json").read_text(encoding="utf-8")) if s["name"].startswith("BLS")]
    SOURCES += prev
write("spending.json", spending)

# ---------- 10. Final checks ----------
clean = [{k: v for k, v in c.items() if not k.startswith("_")} for c in CELLS.values()]
biz = [{k: v for k, v in b.items() if not k.startswith("_")} for b in biz]
write("cells.json", clean)
write("businesses.json", biz)
write("spaces.json", spaces)
write("sources.json", SOURCES)
ina = [c for c in clean if c["in_area"]]
check("Cells found", len(ina) > (60 if AREA == "core" else 2000), f"{len(ina):,} in the area, {len(clean) - len(ina):,} around it")
check("All coordinates are in the area", all(So <= x["lat"] <= N and W <= x["lon"] <= E_ for x in clean + biz + spaces), f"{len(clean) + len(biz) + len(spaces):,} points within {So:.3f},{W:.3f} to {N:.3f},{E_:.3f}")
check("Ids are unique", all(len({x['id'] for x in L}) == len(L) for L in (clean, biz, spaces)), "cells, businesses, spaces")
check("Job sectors add up to jobs", all(sum(c["jobs_sector"].values()) == c["jobs"] for c in clean), "every cell")
check("Homes without a car never exceed homes", all(c["no_car_households"] <= c["households"] + .2 for c in clean), "every cell")
check("Commercial shares are between 0 and 1", all(c["commercial_share"] is None or 0 <= c["commercial_share"] <= 1 for c in clean) and sum(c["commercial_share"] is not None for c in ina) > .9 * len(ina), f"{sum(c['commercial_share'] is not None for c in ina)} of {len(ina)} area cells have zoning")
incs = [c["median_income"] for c in ina if c["median_income"] is not None]
check("Incomes are plausible", incs and 5_000 < min(incs) and max(incs) <= 250_001, f"{min(incs):,} to {max(incs):,}; {len(ina) - len(incs)} area cells unknown")
check("Area cells have a neighborhood", sum(c["neighborhood"] is None for c in ina) < .1 * len(ina), f"{sum(c['neighborhood'] is None for c in ina)} without one")
text = "".join((NEW / f).read_text(encoding="utf-8") for f in ("businesses.json", "spaces.json", "cells.json"))
check("No emails or phone numbers", not re.search(r"[\w.]+@[\w.]+\.\w+|\(\d{3}\) ?\d{3}-\d{4}|\b\d{3}-\d{3}-\d{4}\b", text), "businesses, spaces, cells")
size = sum(f.stat().st_size for f in NEW.iterdir()) / 1e6
check("Files are small enough for the page", size < 15, f"{size:.1f} MB")
files = {f.name: f.stat().st_size for f in sorted(NEW.iterdir())}
passed = all(c["passed"] for c in CHECKS)
summary = dict(area=AREA, run=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), passed=passed, checks=CHECKS, notes=NOTES,
               counts=dict(cells=len(clean), cells_in_area=len(ina), people=round(in_pop), jobs=in_jobs, commute_pairs=len(commute), businesses=len(biz), businesses_by_type=coverage, register_rows_not_used=dict(why), vacant_units=units,
                           vacant_lots=len(spaces) - units, names_withheld=hidden, left_out=dict(dropped), spending_types=len(spending)), bytes=files)
if not passed:
    pathlib.Path("data/checks_failed.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False), encoding="utf-8")
    sys.exit("Checks failed; data/clean was left as it was: " + "; ".join(c["name"] for c in CHECKS if not c["passed"]))
(NEW / "checks.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False), encoding="utf-8")
pathlib.Path("data/checks_failed.json").unlink(missing_ok=True)
CLEAN.mkdir(parents=True, exist_ok=True)
for f in NEW.iterdir():
    shutil.copy(f, CLEAN / f.name)
log("Done", files)
