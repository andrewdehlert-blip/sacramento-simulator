"""Download one real file or query from every source; write results.md.

Runs on GitHub Actions. A failing source is recorded, never hidden, and never
stops the other tests. Details go to data/source_tests/*.json.
"""
import collections
import csv
import datetime as dt
import gzip
import io
import json
import pathlib
import re
import time
import zipfile

import requests

OUT = pathlib.Path("data/source_tests")
RAW = pathlib.Path("data/raw")
OUT.mkdir(parents=True, exist_ok=True)
RAW.mkdir(parents=True, exist_ok=True)
S = requests.Session()
S.headers["User-Agent"] = "sacramento-simulator (GitHub Actions; +https://github.com/andrewdehlert-blip/sacramento-simulator)"
CITY_ORG = "https://services5.arcgis.com/54falWtcpty3V47Z/arcgis/rest/services"
BBOX = "38.437,-121.561,38.686,-121.362"  # south, west, north, east
ROWS = []


def save(name, obj):
    (OUT / f"{name}.json").write_text(json.dumps(obj, indent=1, ensure_ascii=False), encoding="utf-8")


def get(url, **kw):
    kw.setdefault("timeout", (15, 180))
    r = S.get(url, **kw)
    r.raise_for_status()
    return r


def first(urls, **kw):
    """First URL that answers; the failures are kept for the report."""
    errs = []
    for u in urls:
        try:
            return get(u, **kw), errs
        except requests.RequestException as e:
            errs.append(f"{u.rsplit('/', 1)[-1]}: {short(e)}")
    raise RuntimeError("; ".join(errs))


def short(e):
    r = getattr(e, "response", None)
    if r is not None:
        return f"HTTP {r.status_code}"
    return f"{type(e).__name__}: {e}".replace("|", "/").replace("\n", " ")[:300]


def test(source, what):
    def deco(fn):
        t = time.time()
        row = dict(source=source, what=what, ok=False, rows="", local="", date="", url="", note="")
        try:
            row.update(fn())
            row["ok"] = bool(row["rows"])
            if not row["ok"]:
                row["note"] = "Answered, but with zero rows. " + row["note"]
        except Exception as e:  # recorded in the report
            row["note"] = short(e)
        row["seconds"] = round(time.time() - t, 1)
        print(json.dumps(row), flush=True)
        ROWS.append(row)
        return fn
    return deco


def modified(r):
    return "file modified " + r.headers["Last-Modified"][5:16] if "Last-Modified" in r.headers else "no file date given"


@test("Census ACS", "5-year population table B01003, block groups")
def acs():
    r, errs = first([f"https://www2.census.gov/programs-surveys/acs/summary_file/{y}/table-based-SF/data/5YRData/acsdt5y{y}-b01003.dat" for y in (2025, 2024, 2023)])
    lines = r.text.splitlines()
    sac = [x for x in lines if x.startswith("1500000US06067")]
    year = re.search(r"5y(\d{4})", r.url).group(1)
    return dict(rows=len(lines) - 1, local=f"{len(sac)} Sacramento County block groups", date=f"5 years ending {year}; {modified(r)}", url=r.url, note="Newer years tried: " + "; ".join(errs) if errs else "")


@test("Census ACS", "5-year departure time to work, table B08302")
def acs_depart():
    r, _ = first([f"https://www2.census.gov/programs-surveys/acs/summary_file/{y}/table-based-SF/data/5YRData/acsdt5y{y}-b08302.dat" for y in (2025, 2024, 2023)])
    lines = r.text.splitlines()
    return dict(rows=len(lines) - 1, local=f"{sum(x.startswith('1500000US06067') for x in lines)} Sacramento County block groups", date=modified(r), url=r.url)


@test("Census TIGER", "California block group shapes")
def tiger():
    import shapefile
    r, errs = first([f"https://www2.census.gov/geo/tiger/TIGER{y}/BG/tl_{y}_06_bg.zip" for y in (2026, 2025, 2024)])
    p = RAW / "bg.zip"
    p.write_bytes(r.content)
    recs = [x.as_dict() for x in shapefile.Reader(str(p)).records()]
    return dict(rows=len(recs), local=f"{sum(x['COUNTYFP'] == '067' for x in recs)} in Sacramento County", date=modified(r), url=r.url, note="; ".join(errs))


def lodes(kind, name):
    r, errs = first([f"https://lehd.ces.census.gov/data/lodes/LODES8/ca/{kind}/ca_{name}_{y}.csv.gz" for y in (2024, 2023, 2022)])
    n = loc = jobs = 0
    for row in csv.DictReader(io.TextIOWrapper(gzip.GzipFile(fileobj=io.BytesIO(r.content)))):
        n += 1
        if (row.get("w_geocode") or row.get("h_geocode")).startswith("06067"):
            loc += 1
            jobs += int(row.get("C000") or row.get("S000"))
    year = re.search(r"_(\d{4})\.csv", r.url).group(1)
    return dict(rows=n, local=f"{loc} rows, {jobs:,} jobs in Sacramento County", date=f"{year} data; {modified(r)}", url=r.url, note="Newer years tried: " + "; ".join(errs) if errs else "")


@test("Census LODES", "Jobs by workplace block")
def wac():
    return lodes("wac", "wac_S000_JT00")


@test("Census LODES", "Home-to-work block pairs")
def od():
    return lodes("od", "od_main_JT00")


@test("City of Sacramento open data", "Catalogue of published datasets")
def catalogue():
    r, errs = first(["https://data.cityofsacramento.org/api/feed/dcat-us/1.1.json", "https://data.cityofsacramento.org/data.json"])
    ds = r.json()["dataset"]
    save("city_catalogue", [dict(title=d.get("title"), modified=d.get("modified"), url=next((x.get("accessURL") for x in d.get("distribution", []) if "rest/services" in (x.get("accessURL") or "")), d.get("landingPage"))) for d in ds])
    return dict(rows=len(ds), local="all City", date="newest entry " + max(str(d.get("modified", ""))[:10] for d in ds), url=r.url, note="; ".join(errs))


@test("City ArcGIS server", "Service list, then rows in every relevant layer")
def arcgis():
    services = get(CITY_ORG, params={"f": "json"}).json()
    if "error" in services:
        raise RuntimeError(services["error"])
    services = services["services"]
    pat = re.compile(r"business|vacan|zoning|parcel|land.?use|licen|permit|neighborhood|city.?(limit|bound)|commercial|corridor|pbid|cannabis|building|code", re.I)
    found = []
    for s in services:
        if s["type"] != "FeatureServer" or not pat.search(s["name"]):
            continue
        base = s.get("url") or f"{CITY_ORG}/{s['name']}/FeatureServer"
        try:
            meta = get(base, params={"f": "json"}).json()
            for layer in meta.get("layers", []) + meta.get("tables", []):
                u = f"{base}/{layer['id']}"
                m = get(u, params={"f": "json"}).json()
                c = get(u + "/query", params={"where": "1=1", "returnCountOnly": "true", "f": "json"}).json()
                one = get(u + "/query", params={"where": "1=1", "outFields": "*", "resultRecordCount": 1, "returnGeometry": "false", "f": "json"}).json()
                ed = (m.get("editingInfo") or {}).get("dataLastEditDate") or (m.get("editingInfo") or {}).get("lastEditDate")
                # Field names only plus filled/empty: public file, so no sample personal details.
                attrs = (one.get("features") or [{}])[0].get("attributes", {})
                found.append(dict(service=s["name"], layer=layer["name"], url=u, count=c.get("count"), geometry=m.get("geometryType"), edited=dt.datetime.fromtimestamp(ed / 1000, dt.timezone.utc).date().isoformat() if ed else None, fields=[f["name"] for f in m.get("fields", [])], filled=[k for k, v in attrs.items() if v not in (None, "", " ")]))
        except Exception as e:
            found.append(dict(service=s["name"], error=short(e)))
    save("city_services", [s["name"] for s in services])
    save("city_layers", found)
    good = [f for f in found if f.get("count")]
    dates = [f["edited"] for f in good if f.get("edited")]
    return dict(rows=sum(f["count"] for f in good), local=f"{len(good)} relevant layers with rows, of {len(services)} services", date="newest edit " + max(dates) if dates else "unknown", url=CITY_ORG, note=f"{sum('error' in f for f in found)} layers failed")


def ipv4_only():
    """GitHub's machines have no IPv6 route; without this, a host's IPv6 error can hide the IPv4 one."""
    import urllib3.util.connection as c
    c.HAS_IPV6 = False


ipv4_only()


def tries(fn, waits=(0, 15, 45)):
    """Run fn, waiting longer after each failure."""
    err = None
    for w in waits:
        time.sleep(w)
        try:
            return fn()
        except Exception as e:
            err = e
            code = getattr(getattr(e, "response", None), "status_code", None)
            if code and code < 500 and code != 429:
                break
    raise err


OVERPASS_Q = f'[out:json][timeout:120];(nwr["shop"]({BBOX});nwr["amenity"~"^(restaurant|cafe|fast_food|bar|pub|pharmacy|bank|clinic|dentist|doctors|childcare|gym|post_office|veterinary)$"]({BBOX});nwr["disused:shop"]({BBOX});nwr["disused:amenity"]({BBOX}););out tags center;'


def overpass(host):
    def run():
        r = S.post(f"https://{host}/api/interpreter", data={"data": OVERPASS_Q}, timeout=(15, 180))
        r.raise_for_status()
        j = r.json()
        if j.get("remark"):
            raise RuntimeError(j["remark"])
        return j
    j = tries(run)
    e = j["elements"]
    kinds = collections.Counter(next(f"{k}={x['tags'][k]}" for k in ("shop", "amenity", "disused:shop", "disused:amenity") if k in x["tags"]) for x in e)
    save("overpass_kinds", dict(kinds.most_common()))
    vac = sum(x["tags"].get("shop") == "vacant" or any(k.startswith("disused:") for k in x["tags"]) for x in e)
    return dict(rows=len(e), local=f"{vac} marked vacant or disused", date="map as of " + j["osm3s"]["timestamp_osm_base"][:10], url=f"https://{host}/api/interpreter")


def extract(url, name):
    import osmium
    p = RAW / name

    def run():
        with get(url, stream=True, timeout=(15, 120)) as r:
            mod = modified(r)
            with p.open("wb") as f:
                for c in r.iter_content(1 << 20):
                    f.write(c)
        return mod
    mod = tries(run)
    s, w, n, e = map(float, BBOX.split(","))
    box = osmium.io.Reader(str(p)).header().box()
    total = loc = 0
    for o in osmium.FileProcessor(str(p), osmium.osm.NODE).with_filter(osmium.filter.KeyFilter("shop", "amenity")):
        total += 1
        loc += s <= o.lat <= n and w <= o.lon <= e
    note = f"{p.stat().st_size / 1e6:.0f} MB; row count is shop and amenity points only. "
    if box.valid():
        b = [round(x, 3) for x in (box.bottom_left.lat, box.bottom_left.lon, box.top_right.lat, box.top_right.lon)]
        whole = b[0] <= s and b[1] <= w and b[2] >= n and b[3] >= e
        note += f"Covers the whole city: {'yes' if whole else 'NO'} (file covers {b}, city needs {[s, w, n, e]})"
    else:
        note += "The file does not state the area it covers"
    return dict(rows=total, local=f"{loc} shop/amenity points in the city's area", date=mod, url=url, note=note)


for _name, _host in (("Overpass, main server", "overpass-api.de"), ("Overpass, Kumi copy", "overpass.kumi.systems"), ("Overpass, Private.coffee copy", "overpass.private.coffee")):
    test(f"OpenStreetMap: {_name}", "Shops, food and services in the city's area")(lambda h=_host: overpass(h))
for _name, _url, _file in (("Geofabrik", "https://download.geofabrik.de/north-america/us/california/norcal-latest.osm.pbf", "norcal.osm.pbf"),
                           ("BBBike", "https://download.bbbike.org/osm/bbbike/Sacramento/Sacramento.osm.pbf", "bbbike.osm.pbf")):
    test(f"OpenStreetMap: {_name}", "Map extract download")(lambda u=_url, f=_file: extract(u, f))


@test("City business register", "Business Operation Tax Information")
def register():
    u = f"{CITY_ORG}/account_data_with_header_NEW/FeatureServer"
    meta = get(u, params={"f": "json"}).json()
    lay = (meta.get("layers", []) + meta.get("tables", []))[0]
    u += f"/{lay['id']}"
    m = get(u, params={"f": "json"}).json()
    c = get(u + "/query", params={"where": "1=1", "returnCountOnly": "true", "f": "json"}).json()["count"]
    ed = (m.get("editingInfo") or {}).get("dataLastEditDate") or (m.get("editingInfo") or {}).get("lastEditDate")
    day = dt.datetime.fromtimestamp(ed / 1000, dt.timezone.utc).date().isoformat() if ed else "unknown"
    # Field names only: the register holds personal details.
    save("business_register", dict(url=u, rows=c, geometry=m.get("geometryType"), edited=day, fields=[dict(name=f["name"], type=f["type"].replace("esriFieldType", "")) for f in m["fields"]]))
    return dict(rows=c, local="all City", date=f"last edit {day}", url=u, note=f"{len(m['fields'])} fields; only field names are kept here because the register names people")


@test("SacRT", "Bus and light rail schedule (GTFS)")
def sacrt():
    urls = ["https://apps.sacrt.com/gtfs/srtd/google_transit.zip"]
    note = ""
    try:  # The public Mobility Database lists the agency's current address.
        cat = get("https://storage.googleapis.com/storage/v1/b/mdb-csv/o/sources.csv?alt=media").text
        hits = [r for r in csv.DictReader(io.StringIO(cat)) if re.search(r"sacrt|Sacramento Regional", json.dumps(r), re.I) and r.get("data_type") == "gtfs"]
        save("sacrt_catalogue", hits)
        main = [r for r in hits if "(SacRT)" in r["provider"]]
        main.sort(key=lambda r: r.get("status") != "active")
        urls += [r[k] for r in main for k in ("urls.direct_download", "urls.latest") if r.get(k) and r[k] not in urls]
    except Exception as e:
        note = "Feed catalogue: " + short(e) + ". "
    today = dt.date.today().strftime("%Y%m%d")
    errs, expired = [], None
    for u in urls:
        try:
            z = zipfile.ZipFile(io.BytesIO(tries(lambda: get(u)).content))
        except Exception as e:
            errs.append(f"{u}: {short(e)}")
            continue

        def rows(n):
            return list(csv.DictReader(io.TextIOWrapper(z.open(n), "utf-8-sig"))) if n in z.namelist() else []
        cal, cd = rows("calendar.txt"), rows("calendar_dates.txt")
        ends = [c["end_date"] for c in cal] + [c["date"] for c in cd if c["exception_type"] == "1"]
        starts = [c["start_date"] for c in cal] + [c["date"] for c in cd if c["exception_type"] == "1"]
        out = dict(rows=len(rows("stop_times.txt")), local=f"{len(rows('stops.txt'))} stops, {len(rows('routes.txt'))} routes", date=f"service {min(starts)} to {max(ends)}", url=u)
        if max(ends) < today:
            errs.append(f"{u}: EXPIRED, service ended {max(ends)}")
            expired = expired or out
            continue
        out["note"] = note + "Timetable is current. " + "; ".join(errs)
        return out
    if expired:
        expired["note"] = "**No current timetable found; this one has EXPIRED.** " + note + "; ".join(errs)
        return expired
    raise RuntimeError(note + "; ".join(errs))


def bls_api(ids, y0, y1):
    """The free BLS API: at most 25 series a request and 25 requests a day."""
    out = {}
    for i in range(0, len(ids), 25):
        r = S.post("https://api.bls.gov/publicAPI/v1/timeseries/data/", json={"seriesid": ids[i:i + 25], "startyear": str(y0), "endyear": str(y1)}, timeout=60)
        r.raise_for_status()
        j = r.json()
        if j["status"] != "REQUEST_SUCCEEDED":
            raise RuntimeError(f"{j['status']}: {j.get('message')}")
        for s in j["Results"]["series"]:
            out[s["seriesID"]] = {d["year"] + ("" if d["period"] in ("A01", "M13") else d["period"]): d["value"] for d in s["data"]}
    return out


def bls_row(series, what):
    empty = [k for k, v in series.items() if not v]
    return dict(rows=sum(map(len, series.values())), local=f"{len(series) - len(empty)} of {len(series)} series have data {what}",
                date="latest " + max((y for v in series.values() for y in v), default="none"), url="https://api.bls.gov/publicAPI/v1/timeseries/data/",
                note="No data for: " + ", ".join(empty) if empty else "")


CE_ITEMS = ["FOODAWAY", "PERSSERV", "FEESADM", "620111", "440120", "440210", "490100", "670310", "670903", "FOODHOME"]
YEAR = dt.date.today().year


@test("BLS API: Consumer Expenditure Survey", "Household spending, by income fifth and for everyone")
def bls_ce():
    x = bls_api([f"CXU{i}LB01{q:02d}M" for i in CE_ITEMS for q in range(1, 7)], YEAR - 4, YEAR)
    save("bls_series", x)
    return bls_row(x, "(US figures)")


SOC = "353023 412011 411011 399031 395012 395011 395092 395094 319011 399011 252011 119031 253041 516011 537061 434171".split()


@test("BLS API: wages", "Hourly pay, Sacramento metro area")
def bls_wages():
    # OEU + M + 7-digit area + 6-digit industry + 6-digit job + 2-digit figure (03 mean, 08 median hourly)
    x = bls_api([f"OEUM0040900000000{s}{d}" for s in SOC for d in ("03", "08")], YEAR - 3, YEAR)
    save("bls_wages", x)
    return bls_row(x, "(Sacramento-Roseville-Folsom)")


@test("BLS: American Time Use Survey", "Activity file: what people do, hour by hour")
def atus():
    r, errs = first([f"https://www.bls.gov/tus/datafiles/atusact-{y}.zip" for y in (2025, 2024)])
    z = zipfile.ZipFile(io.BytesIO(r.content))
    n = next(x for x in z.namelist() if x.endswith(".dat"))
    return dict(rows=sum(1 for _ in z.open(n)) - 1, local="US figures", date=modified(r), url=r.url, note="; ".join(errs))


@test("BLS: business survival", "How long new California businesses last")
def bed():
    r, errs = first([f"https://www.bls.gov/bdm/ca_age_total_table{n}.txt" for n in (7, 6)])
    return dict(rows=len(r.text.splitlines()), local="California", date=modified(r), url=r.url, note="; ".join(errs))


@test("Census Business Dynamics Statistics", "Businesses by state and age")
def bds():
    r, errs = first([f"https://www2.census.gov/programs-surveys/bds/tables/time-series/{y}/bds{y}_st_fa.csv" for y in (2024, 2023, 2022, 2021)])
    rows = list(csv.DictReader(io.StringIO(r.text)))
    return dict(rows=len(rows), local=f"{sum(x['st'] == '06' for x in rows)} California rows", date="latest year " + max(x["year"] for x in rows), url=r.url, note="; ".join(errs))


@test("Economic Census", "File list for the latest census")
def econ():
    r = get("https://www2.census.gov/programs-surveys/economic-census/data/2022/")
    links = re.findall(r'href="([^"?/][^"]*)"', r.text)
    save("economic_census_files", links)
    return dict(rows=len(links), local="-", date="2022", url=r.url, note="Folder list only; the sales files are picked when the model is checked")


def arc_layer(service, lid=None):
    u = f"{CITY_ORG}/{service}/FeatureServer"
    if lid is None:
        m = get(u, params={"f": "json"}).json()
        lid = (m.get("layers", []) + m.get("tables", []))[0]["id"]
    u += f"/{lid}"
    m = get(u, params={"f": "json"}).json()
    c = get(u + "/query", params={"where": "1=1", "returnCountOnly": "true", "f": "json"}).json()["count"]
    ed = (m.get("editingInfo") or {}).get("dataLastEditDate") or (m.get("editingInfo") or {}).get("lastEditDate")
    return u, m, c, dt.datetime.fromtimestamp(ed / 1000, dt.timezone.utc).date().isoformat() if ed else "unknown"


def arc_rows(u, fields="*", page=2000):
    out = []
    while True:
        j = get(u + "/query", params={"where": "1=1", "outFields": fields, "returnGeometry": "false", "resultOffset": len(out), "resultRecordCount": page, "f": "json"}).json()
        if "error" in j:
            raise RuntimeError(str(j["error"])[:200])
        f = j.get("features", [])
        out += f
        if not f or not j.get("exceededTransferLimit"):
            return out


@test("City of Sacramento: Traffic Counts", "Every count, with cars and people on foot")
def traffic():
    u, m, c, day = arc_layer("TrafficCount")
    rows = [f["attributes"] for f in arc_rows(u)]
    prof = {}
    for f in m["fields"]:
        v = [r[f["name"]] for r in rows if r[f["name"]] not in (None, "", " ")]
        nums = [x for x in v if isinstance(x, (int, float))]
        prof[f["name"]] = dict(type=f["type"].replace("esriFieldType", ""), alias=f.get("alias"), filled=len(v), above_zero=sum(x > 0 for x in nums),
                               min=min(nums, default=None), max=max(nums, default=None), common=collections.Counter(str(x)[:40] for x in v).most_common(5))
    save("traffic_counts", dict(url=u, rows=c, edited=day, geometry=m.get("geometryType"), fields=prof, sample=rows[:3]))
    return dict(rows=len(rows), local="all City", date=f"last edit {day}", url=u, note=f"{len(prof)} fields; how many are filled is in data/source_tests/traffic_counts.json")


@test("City of Sacramento: Zoning", "Zone shapes")
def zoning():
    u, m, c, day = arc_layer("Zoning")
    names = [f["name"] for f in m["fields"]]
    z = next(n for n in names if re.search("zon", n, re.I))
    save("zoning", dict(url=u, rows=c, fields=names, common=collections.Counter(str(f["attributes"][z]) for f in arc_rows(u, z)).most_common(60)))
    return dict(rows=c, local="all City", date=f"last edit {day}", url=u)


@test("City of Sacramento: crime reports", "Reports from the last three years")
def crime():
    u, m, c, day = arc_layer("Police_Crime_3Years")
    save("crime", dict(url=u, rows=c, edited=day, geometry=m.get("geometryType"), fields=[[f["name"], f["type"].replace("esriFieldType", "")] for f in m["fields"]]))
    return dict(rows=c, local="all City", date=f"last edit {day}", url=u, note="Only field names are kept here")


@test("California childcare licensing", "Licensed child care centers")
def childcare():
    j = get("https://data.chhs.ca.gov/api/3/action/package_search", params={"q": "community care licensing", "rows": 10}).json()["result"]["results"]
    res = [(p["title"], x["name"], x["url"], x.get("last_modified")) for p in j for x in p["resources"] if (x.get("format") or "").upper() == "CSV"]
    save("childcare_files", res)
    pick = [x for x in res if re.search(r"child.?care.?center", f"{x[1]} {x[2]}", re.I)] or res
    r = get(pick[0][2])
    rows = list(csv.DictReader(io.StringIO(r.content.decode("utf-8-sig", "replace"))))
    co = next((k for k in rows[0] if "county" in k.lower()), None)
    save("childcare_fields", list(rows[0]))
    return dict(rows=len(rows), local=f"{sum('SACRAMENTO' in (x[co] or '').upper() for x in rows) if co else '?'} in Sacramento County", date=(pick[0][3] or "unknown")[:10], url=pick[0][2])


@test("OpenFreeMap", "Map background, no key")
def tiles():
    r = get("https://tiles.openfreemap.org/planet")
    j = r.json()
    t = get(j["tiles"][0].format(z=14, x=2662, y=6286))
    return dict(rows=len(j["vector_layers"]), local=f"one Downtown tile, {len(t.content):,} bytes", date="-", url="https://tiles.openfreemap.org/planet", note="Row count is map layers")


def cell(x):
    return str(x).replace("|", "/").replace("\n", " ") or "-"


now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
ok = sum(r["ok"] for r in ROWS)
md = ["# Data source test", "", f"Run on GitHub Actions: {now}", "",
      f"**{ok} of {len(ROWS)} tests returned real rows.** Each test downloads a real file or runs a real query, not a home page.", "",
      "| Source | Tested | Worked | Rows | Sacramento | Data date | Errors and notes |", "| --- | --- | --- | ---: | --- | --- | --- |"]
for r in ROWS:
    n = f"{r['rows']:,}" if r["rows"] else "0"
    md.append(f"| {r['source']} | {r['what']} | {'Yes' if r['ok'] else '**No**'} | {n} | {cell(r['local'])} | {cell(r['date'])} | {cell(r['note'])} |")
md += ["", "## Addresses used", ""] + [f"- {r['source']}, {r['what'].lower()}: {r['url'] or 'none worked'}" for r in ROWS]
md += ["", "OpenStreetMap is one map with several download servers, so one working server is enough.", "",
       "The test says who it is (`sacramento-simulator (GitHub Actions)`) and never poses as a web browser. A refusal is recorded as a refusal.", ""]
pathlib.Path("results.md").write_text("\n".join(md), encoding="utf-8")
save("summary", dict(run=now, tests=ROWS))
