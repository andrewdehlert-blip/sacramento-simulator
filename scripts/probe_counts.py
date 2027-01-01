"""Look for real counts of people on foot and cars in Sacramento. Saves Sacramento rows that are plain counts, with each source's licence."""
import csv, io, json, pathlib, re, sys
sys.path.insert(0, "scripts")
from common import S, get, log, write_json
W, So, E, N = -121.65, 38.40, -121.28, 38.72
out = {}
def tell(name, f):
    try: out[name] = f()
    except Exception as e: out[name] = f"{type(e).__name__} {str(e)[:200]}"
    log(name, str(out[name])[:300])
def caltrans():
    p = get("https://data.ca.gov/api/3/action/package_show", params={"id": "at-count-dataset"}).json()["result"]
    r = dict(licence=p.get("license_title"), notes=(p.get("notes") or "")[:600], files=[])
    for x in p["resources"]:
        if x["format"].upper() != "CSV" or "ictionary" in x["name"]: continue
        with S.get(x["url"], stream=True, timeout=(20, 300)) as q:
            q.raise_for_status(); q.encoding = q.encoding or "utf-8-sig"
            it = csv.DictReader((l.decode("utf-8-sig", "replace") if isinstance(l, bytes) else l for l in q.iter_lines()))
            cols = it.fieldnames; la = next((c for c in cols if "lat" in c.lower()), None); lo = next((c for c in cols if "lon" in c.lower()), None); n = 0; keep = []
            for row in it:
                n += 1
                try: y, z = float(row[la]), float(row[lo])
                except (TypeError, ValueError, KeyError): continue
                if W < z < E and So < y < N: keep.append([row[c] for c in cols])
        kind = re.sub(r"\W+", "_", x["name"]).lower()
        r["files"].append(dict(name=x["name"], url=x["url"], columns=cols, rows=n, sacramento=len(keep), sample=keep[:3]))
        if keep:
            with open(f"data/source_tests/{kind}.csv", "w", newline="") as f: w = csv.writer(f); w.writerow(cols); w.writerows(keep)
    return r
def online():
    hits = {}
    for q in ("pedestrian count Sacramento", "pedestrian volume Sacramento", "bike ped counts SACOG", "SacRT ridership stop", "SacRT boardings", "transit boardings Sacramento", "HPMS AADT California", "traffic volume Sacramento", "pedestrian exposure Caltrans", "average daily traffic SACOG"):
        for x in get("https://www.arcgis.com/sharing/rest/search", params={"q": f'{q} AND type:"Feature Service"', "num": 15, "f": "json"}).json().get("results", []):
            hits[x["id"]] = dict(q=q, title=x["title"], owner_org=x.get("orgId"), url=x.get("url"), licence=re.sub("<.*?>", " ", x.get("licenseInfo") or "")[:200], about=(x.get("snippet") or "")[:160])
    return list(hits.values())
def layer(u):
    i = get(u, params={"f": "json"}).json(); box = f"{W},{So},{E},{N}"
    q = dict(geometry=box, geometryType="esriGeometryEnvelope", inSR=4326, spatialRel="esriSpatialRelIntersects", f="json")
    n = get(u + "/query", params={**q, "where": "1=1", "returnCountOnly": "true"}).json(); s = get(u + "/query", params={**q, "where": "1=1", "outFields": "*", "resultRecordCount": 2, "returnGeometry": "false"}).json()
    return dict(name=i.get("name"), terms=i.get("copyrightText"), count=n, sample=[f["attributes"] for f in s.get("features", [])], fields=[f["name"] for f in i.get("fields", [])][:80])
def folder(root, word):
    r = []
    top = get(root, params={"f": "json"}).json(); sv = top.get("services", [])
    for f in top.get("folders", []):
        try: sv += get(f"{root}/{f}", params={"f": "json"}).json().get("services", [])
        except Exception: pass
    return [s["name"] + " " + s["type"] for s in sv if re.search(word, s["name"], re.I)]
tell("caltrans_active", caltrans)
tell("arcgis_online", online)
tell("caltrans_services", lambda: folder("https://caltrans-gis.dot.ca.gov/arcgis/rest/services", "volume|aadt|hpms|count|ped|bike|traffic"))
tell("county_counts", lambda: get("https://www.arcgis.com/sharing/rest/content/items/81ed3db888be4163be1eae10819c0351", params={"f": "json"}).json())
def county():
    u = out["county_counts"]["url"]; u = u if re.search(r"/\d+$", u) else u + "/0"
    i = get(u, params={"f": "json"}).json(); s = get(u + "/query", params={"where": "1=1", "outFields": "*", "resultRecordCount": 3, "f": "json"}).json()
    return dict(url=u, fields=[f["name"] for f in i["fields"]], sample=[f["attributes"] for f in s["features"]])
tell("county_rows", county)
for u in ("https://caltrans-gis.dot.ca.gov/arcgis/rest/services/CHhighway/Traffic_AADT/FeatureServer/0", "https://geo.dot.gov/server/rest/services/Hosted/California_2018_PR/FeatureServer/0"):
    tell(u, lambda: layer(u))
tell("hpms_services", lambda: folder("https://geo.dot.gov/server/rest/services", "hpms|california|aadt"))
write_json("data/source_tests/counts_probe.json", out, indent=1)
