"""Daily cars on state highways, counted or estimated by Caltrans, for the freeways in and around Sacramento.
Used by scripts/simulate.py to size traffic to and from other regions, and to check how many cars it puts on freeways.
Public map service, no sign-up. Writes data/caltrans_counts.json. Run on GitHub Actions: python scripts/caltrans_counts.py
"""
import sys
import time

from common import get, log, write_json

BASE = "https://caltrans-gis.dot.ca.gov/arcgis/rest/services/CHhighway"
BOX = "-122.0,38.2,-120.9,39.0"
out = {}
for name, svc in (("all", "Traffic_AADT"), ("trucks", "Truck_Volumes_AADT")):
    for kind in ("FeatureServer", "MapServer"):
        try:
            u = f"{BASE}/{svc}/{kind}/0"
            m = get(u, tries=2, params={"f": "json"}).json()
            if "error" in m:
                raise RuntimeError(str(m["error"])[:200])
            log(svc, m.get("name"), [f["name"] for f in m.get("fields", [])], (m.get("description") or "")[:600])
            rows, page = [], 1000
            while True:
                j = get(u + "/query", params={"where": "1=1", "outFields": "*", "geometry": BOX, "geometryType": "esriGeometryEnvelope", "inSR": 4326, "outSR": 4326,
                                              "returnGeometry": "true", "resultOffset": len(rows), "resultRecordCount": page, "f": "json"}).json()
                if "error" in j:
                    raise RuntimeError(str(j["error"])[:200])
                f = j.get("features", [])
                rows += [dict(x["attributes"], lon=round((x.get("geometry") or {}).get("x", 0), 6), lat=round((x.get("geometry") or {}).get("y", 0), 6)) for x in f]
                if not f or not j.get("exceededTransferLimit"):
                    break
            log(svc, len(rows), "rows", rows[:2])
            out[name] = dict(url=u, name=m.get("name"), about=(m.get("description") or "")[:600], rows=rows)
            break
        except Exception as e:
            log("could not read", svc, kind, type(e).__name__, str(e)[:200])
if "all" not in out:
    sys.exit("no counts")
write_json("data/caltrans_counts.json", dict(read=time.strftime("%Y-%m-%d"), **out))
