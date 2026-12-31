"""Step 1. Download the open data and reduce it to the pieces the simulation needs.

Writes data/inputs/ (not saved in the project; kept on the inputs-cache branch):
  net.npz       streets, cut at every junction, for the metro area
  places.json   shops, services, parking, schools, hotels (OpenStreetMap)
  census.npz    people and homes by block group, blocks with people
  jobs.npz      jobs by block and home-to-work pairs
  transit.json  stops with departures by hour, weekday and Saturday
  area.json     city line and neighborhoods
  sources.json  what was read, how many rows, how old
"""
import collections
import csv
import datetime as dt
import io
import json
import pathlib
import re
import zipfile

import numpy as np
import osmium
import pandas as pd
import shapefile

from common import S, arc, download, log, newest, write_json

OUT = pathlib.Path("data/inputs")
OUT.mkdir(parents=True, exist_ok=True)
YEARS = range(dt.date.today().year, 2021, -1)
COUNTIES = ("06067", "06113", "06061", "06017", "06101")
SOURCES = []
PUBLIC = "Public domain (US government)"
CITY = "City of Sacramento open data"
OSM = "Open Database License (ODbL), (c) OpenStreetMap contributors"


def source(name, used_for, url, date, rows, licence):
    SOURCES.append(dict(name=name, used_for=used_for, url=url, date=date, rows=int(rows), licence=licence))
    log("SOURCE", name, date, rows)


# ---------------------------------------------------------------- area
city, u, d = arc("City_Boundary")
source("City of Sacramento boundary", "City line", u, d, len(city), CITY)
hoods, u, d = arc("Neighborhoods", "NAME")
source("City of Sacramento neighborhoods", "Neighborhood names", u, d, len(hoods), CITY)
write_json(OUT / "area.json", dict(city=[f["geometry"]["rings"] for f in city], hoods=[dict(name=f["attributes"]["NAME"], rings=f["geometry"]["rings"]) for f in hoods]))
rows, u, d = arc("TrafficCount")
source("City of Sacramento Traffic Counts", "Checking foot and car traffic", u, d, len(rows), CITY)
write_json(OUT / "traffic_counts.json", [dict(f["attributes"], lon=(f.get("geometry") or {}).get("x"), lat=(f.get("geometry") or {}).get("y"),
                                              paths=(f.get("geometry") or {}).get("paths")) for f in rows])

# ---------------------------------------------------------------- transit
p, d = download("https://apps.sacrt.com/gtfs/srtd/google_transit.zip")
z = zipfile.ZipFile(p)


def table(n):
    if n not in z.namelist():
        return []
    return [{(k or "").strip(): (v or "").strip() for k, v in r.items() if isinstance(v, str)} for r in csv.DictReader(io.TextIOWrapper(z.open(n), "utf-8-sig"))]


cal, cd = table("calendar.txt"), table("calendar_dates.txt")
DAYS = "monday tuesday wednesday thursday friday saturday sunday".split()


def running(day):
    s, k = day.strftime("%Y%m%d"), DAYS[day.weekday()]
    on = {c["service_id"] for c in cal if c[k] == "1" and c["start_date"] <= s <= c["end_date"]}
    for c in cd:
        if c["date"] == s:
            (on.add if c["exception_type"] == "1" else on.discard)(c["service_id"])
    return on


trips, routes = table("trips.txt"), {r["route_id"]: r for r in table("routes.txt")}
starts = [c["start_date"] for c in cal] + [c["date"] for c in cd]
lo, hi = (dt.datetime.strptime(f(starts + [c["end_date"] for c in cal]), "%Y%m%d").date() for f in (min, max))
per = collections.Counter(t["service_id"] for t in trips)


def pick(wd):
    """The most ordinary such day in the timetable: the middle one by number of trips."""
    c = [(sum(per[s] for s in running(x)), x) for x in (lo + dt.timedelta(i) for i in range((hi - lo).days + 1)) if x.weekday() == wd]
    c = sorted(x for x in c if x[0])
    if not c:
        log("timetable files", z.namelist(), "calendar", cal[:3], "dates", cd[:3], "services in trips", per.most_common(5), "span", lo, hi)
    return c[len(c) // 2][1]


dates = dict(weekday=pick(2), saturday=pick(5))
rail = {r for r, x in routes.items() if x["route_type"] in ("0", "1", "2")}
day_of = {k: running(v) for k, v in dates.items()}
trip = {t["trip_id"]: t for t in trips}
dep = {k: collections.defaultdict(lambda: [0] * 24) for k in dates}
railstops = set()
nst = 0
for st in table("stop_times.txt"):
    nst += 1
    t = trip[st["trip_id"]]
    if t["route_id"] in rail:
        railstops.add(st["stop_id"])
    if st["departure_time"]:
        h = int(st["departure_time"].split(":")[0]) % 24
        for k, on in day_of.items():
            if t["service_id"] in on:
                dep[k][st["stop_id"]][h] += 1
stops = [dict(name=s["stop_name"], lon=float(s["stop_lon"]), lat=float(s["stop_lat"]), rail=s["stop_id"] in railstops,
              weekday=dep["weekday"].get(s["stop_id"]), saturday=dep["saturday"].get(s["stop_id"])) for s in table("stops.txt")]
write_json(OUT / "transit.json", dict(dates={k: str(v) for k, v in dates.items()}, stops=[s for s in stops if s["weekday"] or s["saturday"]]))
source("SacRT timetable", f"Bus and light rail stops; an ordinary Wednesday ({dates['weekday']}) and Saturday ({dates['saturday']})", "https://apps.sacrt.com/gtfs/srtd/google_transit.zip", f"runs {lo} to {hi}", nst, "SacRT open data terms")

# ---------------------------------------------------------------- OpenStreetMap
osm_urls = ["https://download.geofabrik.de/north-america/us/california/norcal-latest.osm.pbf", "https://download.bbbike.org/osm/bbbike/Sacramento/Sacramento.osm.pbf"]
for osm_url in osm_urls:
    try:
        pbf, day = download(osm_url, "metro.osm.pbf")
        break
    except Exception as e:
        log("could not get", osm_url, type(e).__name__)
W, So, E, N = -121.65, 38.36, -121.13, 38.75
DRIVE = {"motorway": 0, "trunk": 1, "primary": 2, "secondary": 3, "tertiary": 4, "unclassified": 5, "residential": 6, "living_street": 7,
         "motorway_link": 8, "trunk_link": 8, "primary_link": 8, "secondary_link": 8, "tertiary_link": 8}
WALK = {"pedestrian": 9, "footway": 10, "path": 10, "steps": 10, "cycleway": 11, "service": 12}
CLASSES = {**DRIVE, **WALK}
PLACE_KEYS = ("shop", "amenity", "leisure", "tourism", "office", "craft", "healthcare", "club")
KEEP = PLACE_KEYS + ("name", "brand", "cuisine", "drive_through", "capacity", "parking", "access", "opening_hours", "self_service", "automated", "addr:housenumber", "addr:street",
                     "beauty", "disused:shop", "disused:amenity", "building:levels", "sport", "takeaway", "fee", "wheelchair")
SKIP_AMENITY = set("bench waste_basket bicycle_parking drinking_water toilets recycling waste_disposal parking_space parking_entrance fountain shelter vending_machine post_box telephone clock bbq hunting_stand grave_yard loading_dock trolley_bay letter_box".split())
SKIP_LEISURE = set("swimming_pool picnic_table firepit garden pitch playground track outdoor_seating common".split())
ways, uses, places = [], collections.Counter(), []


def tagset(o):
    t = o.tags
    if not any(k in t for k in PLACE_KEYS) and "disused:shop" not in t and "disused:amenity" not in t:
        return None
    if t.get("amenity") in SKIP_AMENITY or t.get("leisure") in SKIP_LEISURE or t.get("tourism") in ("information", "artwork", "viewpoint"):
        return None
    return {k: t[k] for k in KEEP if k in t}


fp = osmium.FileProcessor(str(pbf)).with_locations().with_areas(osmium.filter.KeyFilter(*PLACE_KEYS, "disused:shop", "disused:amenity"))
for o in fp:
    if o.is_node():
        if len(o.tags) and W < o.lon < E and So < o.lat < N:
            t = tagset(o)
            if t:
                places.append(dict(id=f"n{o.id}", lon=round(o.lon, 6), lat=round(o.lat, 6), **t))
    elif o.is_way():
        t = o.tags
        h = t.get("highway")
        c = CLASSES.get(h)
        if c is None or t.get("area") == "yes" or t.get("access") in ("private", "no") and h not in DRIVE:
            continue
        if h in ("footway", "path", "cycleway") and t.get("footway") in ("sidewalk", "crossing", "access_aisle", "traffic_island"):
            continue
        if h == "service" and t.get("service") in ("parking_aisle", "driveway", "drive-through"):
            continue
        if h == "cycleway" and t.get("foot") == "no":
            continue
        pts = [(n.ref, n.lon, n.lat) for n in o.nodes if n.location.valid()]
        if len(pts) < 2 or not any(W < x < E and So < y < N for _, x, y in pts):
            continue
        one = t.get("oneway")
        one = 1 if one in ("yes", "1", "true") or t.get("junction") == "roundabout" or h == "motorway" and one != "no" else -1 if one == "-1" else 0
        ms = re.match(r"\d+", t.get("maxspeed", ""))
        ln = re.match(r"\d+", t.get("lanes", ""))
        foot = h not in ("motorway", "motorway_link", "trunk", "trunk_link") and t.get("foot") != "no" or t.get("foot") in ("yes", "designated")
        ways.append((c, one, int(ms[0]) if ms else 0, int(ln[0]) if ln else 0, foot, t.get("name", ""), pts))
        uses.update(p[0] for p in pts)
        uses.update((pts[0][0], pts[-1][0]))  # ends always cut
    elif o.is_area():
        t = tagset(o)
        if t:
            ring = [(n.lon, n.lat) for r in o.outer_rings() for n in r]
            if not ring:
                continue
            a = np.array(ring)
            x, y = a.mean(0)
            if not (W < x < E and So < y < N):
                continue
            k = 111320 * np.cos(np.radians(y))
            s = abs(np.dot(a[:-1, 0], a[1:, 1]) - np.dot(a[1:, 0], a[:-1, 1])) / 2 * k * 110950
            places.append(dict(id=("w" if o.from_way() else "r") + str(o.orig_id()), lon=round(x, 6), lat=round(y, 6), m2=round(s), **t))
log("ways", len(ways), "places", len(places))
index, xy, ends, attrs, geo, gptr, names = {}, [], [], [], [], [0], {"": 0}


def nid(p):
    if p[0] not in index:
        index[p[0]] = len(index)
        xy.append(p[1:])
    return index[p[0]]


for c, one, ms, ln, foot, name, pts in ways:
    ni = names.setdefault(name, len(names))
    seg = [pts[0]]
    for p in pts[1:]:
        seg.append(p)
        if uses[p[0]] > 1:
            if len(seg) > 1:
                ends.append((nid(seg[0]), nid(seg[-1])))
                attrs.append((c, one, ms, ln, foot, ni))
                geo += [q[1:] for q in seg]
                gptr.append(len(geo))
            seg = [p]
np.savez_compressed(OUT / "net.npz", xy=np.array(xy), ends=np.array(ends, np.int32), attrs=np.array(attrs, np.int32), geo=np.array(geo), gptr=np.array(gptr, np.int64), names=np.array(list(names)))
write_json(OUT / "places.json", places)
source("OpenStreetMap", "Streets, shops, services, parking and schools", osm_url, day, len(ends) + len(places), OSM)
log("street pieces", len(ends), "junctions", len(xy))

# ---------------------------------------------------------------- Census
ACS = "https://www2.census.gov/programs-surveys/acs/summary_file/{y}/table-based-SF/data/5YRData/acsdt5y{y}-%s.dat"
TABLES = dict(b01001="Age and sex", b19001="Household income", b11016="Household size", b25044="Cars and renting", b23025="Who works",
              b08301="How people get to work", b08302="When people leave for work", b14007="Who is in school", b26001="People in group housing", b19013="Middle household income")
census = {}


def published(y):
    """True only if every table is out for that year, so that all figures describe the same people."""
    for t in TABLES:
        r = S.head(ACS.format(y=y) % t, timeout=60, allow_redirects=True)
        if r.status_code != 200:
            log("ACS", y, t, "HTTP", r.status_code)
            return False
    return True


ACS_YEAR = next(y for y in YEARS if published(y))
for t, what in TABLES.items():
    try:
        p, y, d, u = newest(ACS % t, [ACS_YEAR])
    except Exception as e:
        log("MISSING", t, e)
        continue
    pre = tuple("1500000US" + c for c in COUNTIES) + tuple("1400000US" + c for c in COUNTIES)
    with p.open() as f:
        head = f.readline().strip().split("|")
        keep = [i for i, h in enumerate(head) if "_E" in h]
        ids, val = [], []
        for line in f:
            if line.startswith(pre):
                r = line.rstrip("\n").split("|")
                ids.append(r[0][9:])
                val.append([float(r[i]) if r[i] not in ("", ".") else np.nan for i in keep])
    v = np.array(val, np.float32)
    v[v < 0] = np.nan  # the Census uses large negative numbers for "not available"
    census[t], census[t + "_id"] = v, np.array(ids)
    n = sum(len(i) == 12 for i in ids)
    source(f"Census American Community Survey {t.upper()}", what + ("" if n else " (tract figures: not published by block group)"), u, f"{y - 4}-{y}", n or len(ids), PUBLIC)
    p.unlink()
p, y, d, u = newest("https://www2.census.gov/geo/tiger/TIGER{y}/TABBLOCK20/tl_{y}_06_tabblock20.zip", YEARS)
blk = []
for r in shapefile.Reader(str(p)).iterRecords(fields=["GEOID20", "INTPTLAT20", "INTPTLON20", "POP20", "HOUSING20", "ALAND20"]):
    if r["GEOID20"].startswith(COUNTIES):
        blk.append((r["GEOID20"], float(r["INTPTLON20"]), float(r["INTPTLAT20"]), int(r["POP20"]), int(r["HOUSING20"]), int(r["ALAND20"])))
source("Census 2020 blocks", "Where in each block group people live", u, "2020 (file " + d + ")", len(blk), PUBLIC)
bid = np.array([b[0] for b in blk])
census.update(block_id=bid, block=np.array([b[1:] for b in blk], np.float64))
np.savez_compressed(OUT / "census.npz", **census)

# ---------------------------------------------------------------- jobs
LODES = "https://lehd.ces.census.gov/data/lodes/LODES8/ca/"
p, y, d, u = newest(LODES + "wac/ca_wac_S000_JT00_{y}.csv.gz", YEARS)
wac = pd.read_csv(p, dtype={"w_geocode": str})
wac = wac[wac.w_geocode.str.startswith(COUNTIES)]
source("Census LODES workplaces", "Jobs by block and kind of work", u, str(y), len(wac), PUBLIC)
cns = [f"CNS{i:02d}" for i in range(1, 21)]
bpos = {b: i for i, b in enumerate(bid)}
jobs = dict(wac_block=wac.w_geocode.map(bpos).to_numpy(np.int32), wac=wac[["C000", "CE01", "CE02", "CE03"] + cns].to_numpy(np.int32))
parts = []
for k, what in (("main", "Where people live and work"), ("aux", "Workers who live in other states")):
    p, y, d, u = newest(LODES + "od/ca_od_" + k + "_JT00_{y}.csv.gz", YEARS)
    n = 0
    for c in pd.read_csv(p, dtype={"w_geocode": str, "h_geocode": str}, usecols=["w_geocode", "h_geocode", "S000", "SE01", "SE02", "SE03"], chunksize=2_000_000):
        c = c[c.w_geocode.str.startswith(COUNTIES) | c.h_geocode.str.startswith(COUNTIES)]
        n += len(c)
        # far homes are kept by county only
        h = c.h_geocode.map(bpos).fillna(-1).astype(np.int32)
        w = c.w_geocode.map(bpos).fillna(-1).astype(np.int32)
        parts.append(pd.DataFrame(dict(h=h, w=w, hc=c.h_geocode.str[:5].astype(np.int32), n=c.S000, a=c.SE01, b=c.SE02, c=c.SE03)))
    source(f"Census LODES commutes ({k})", what, u, str(y), n, PUBLIC)
od = pd.concat(parts)
far = od[(od.h < 0) & (od.w >= 0)].groupby(["hc", "w"], as_index=False)[["n", "a", "b", "c"]].sum()
near = od[od.h >= 0]
jobs.update(od=near[["h", "w", "n", "a", "b", "c"]].to_numpy(np.int32), far=far.to_numpy(np.int32))
np.savez_compressed(OUT / "jobs.npz", **jobs)

write_json(OUT / "sources.json", dict(read=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), sources=SOURCES), indent=1)
for f in sorted(OUT.iterdir()):
    log(f.name, f"{f.stat().st_size / 1e6:.1f} MB")
