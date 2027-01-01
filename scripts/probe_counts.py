"""Second look: daily traffic on federal-aid streets (HPMS), SacRT boardings by stop, and how California's counted sidewalks fill up by hour."""
import collections, csv, datetime, re, sys
sys.path.insert(0, "scripts")
from common import S, get, log, write_json
W, So, E, N = -121.57, 38.43, -121.35, 38.69
out = {}
def tell(name, f):
    try: out[name] = f()
    except Exception as e: out[name] = f"{type(e).__name__} {str(e)[:300]}"
    log(name, str(out[name])[:600])
def rows(u, fields, geom=True, where="1=1"):
    q = dict(geometry=f"{W},{So},{E},{N}", geometryType="esriGeometryEnvelope", inSR=4326, outSR=4326, spatialRel="esriSpatialRelIntersects", where=where, f="json", outFields=fields, returnGeometry=str(geom).lower())
    r = []
    while True:
        j = S.post(u + "/query", data={**q, "resultOffset": len(r), "resultRecordCount": 1000}, timeout=120).json()
        if "error" in j: raise RuntimeError(str(j["error"])[:250])
        f = j.get("features", []); r += f
        if not f or not j.get("exceededTransferLimit"): return r
def hpms(y):
    u = f"https://geo.dot.gov/server/rest/services/Hosted/HPMS_FULL_CA_{y}/FeatureServer/0"
    i = get(u, params={"f": "json"}).json()
    if "error" in i: raise RuntimeError(str(i["error"]))
    have = [f["name"] for f in i["fields"]]; low = {h.lower(): h for h in have}
    want = [low[c] for c in ("route_id", "route_name", "route_number", "aadt", "aadtvn", "f_system", "facility_type", "facilityty", "through_lanes", "year_record", "ownership", "aadt_year", "aadt_valuedate", "begin_point", "end_point") if c in low]
    aadt = low["aadt"]; f = rows(u, ",".join(want), True, f"{aadt} > 0")
    write_json(f"data/source_tests/hpms_{y}.json", dict(url=u, fields=have, rows=[dict(f_["attributes"], path=[[[round(p[0], 5), round(p[1], 5)] for p in l] for l in f_["geometry"]["paths"]]) for f_ in f if f_.get("geometry")]))
    return dict(rows=len(f), terms=i.get("copyrightText"), about=re.sub("<.*?>", " ", i.get("description") or "")[:300], fields=have, sample=[x["attributes"] for x in f[:3]])
for y in (2025, 2024): tell(f"hpms_{y}", lambda: hpms(y))
def sacrt():
    s = get("https://www.arcgis.com/sharing/rest/search", params={"q": "orgid:XEP9VsTqaoaBCLbL", "num": 100, "f": "json"}).json()["results"]
    r = dict(org=get("https://www.arcgis.com/sharing/rest/portals/XEP9VsTqaoaBCLbL", params={"f": "json"}).json().get("name"), items=[dict(t=x["title"], type=x["type"], url=x.get("url"), lic=re.sub("<.*?>", " ", x.get("licenseInfo") or "")[:300], mod=x["modified"]) for x in s])
    root = "https://services5.arcgis.com/XEP9VsTqaoaBCLbL/arcgis/rest/services/SacRT_Average_Weekday_Boardings_2022_WFL1/FeatureServer"
    r["layers"] = []
    for l in get(root, params={"f": "json"}).json()["layers"]:
        u = f"{root}/{l['id']}"; i = get(u, params={"f": "json"}).json(); fs = [f["name"] for f in i["fields"]]
        f = rows(u, "*"); r["layers"].append(dict(name=l["name"], fields=fs, rows=len(f), geometry=i.get("geometryType")))
        write_json(f"data/source_tests/sacrt_boardings_{l['id']}.json", [dict({k: v for k, v in x["attributes"].items() if not re.search("creat|edit", k, re.I)}, **({"lon": round(x["geometry"]["x"], 6), "lat": round(x["geometry"]["y"], 6)} if "x" in (x.get("geometry") or {}) else {})) for x in f])
    return r
tell("sacrt", sacrt)
def hours():
    """Share of a day's walkers in each hour at California's counted sites, weekday and Saturday, and how busy the sites are."""
    u = "https://publish.data.ca.gov/dataset/a6328169-40c5-4c44-9fce-4aeefde3fbbb/resource/8196d82b-b3f8-46bd-b16c-ab20a4f6169d/download/caltrans_pedestrian_hourly_count_2024.csv"
    t = collections.defaultdict(float); days = collections.defaultdict(set); where = {}; sample = []
    with S.get(u, stream=True, timeout=(20, 300)) as q:
        for row in csv.DictReader(l.decode("utf-8-sig", "replace") for l in q.iter_lines()):
            if len(sample) < 4: sample.append(row)
            try:
                d = datetime.datetime.fromisoformat(row["date"].replace("Z", "")); c = float(row["count"])
            except (ValueError, KeyError): continue
            k = "weekday" if d.weekday() < 5 else "saturday" if d.weekday() == 5 else "sunday"
            t[row["loc_id"], k, d.hour] += c; days[row["loc_id"], k].add(d.date()); where[row["loc_id"]] = [float(row["latitude"]), float(row["longitude"]), row["district"]]
    return dict(sample=sample, sites={i: dict(at=w, days={k: len(days[i, k]) for k in ("weekday", "saturday", "sunday")}, per_day={k: [round(t[i, k, h] / max(len(days[i, k]), 1), 2) for h in range(24)] for k in ("weekday", "saturday", "sunday")}) for i, w in where.items()})
tell("hours", hours)
write_json("data/source_tests/counts_probe2.json", out, indent=1)
