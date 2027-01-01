"""Renew the real counts used to correct and check traffic. Run by hand on GitHub Actions; they change once a year or less.

Writes data/counts/hpms.json (federal highway records) and data/counts/sacrt_stops.json (SacRT boardings by stop).
data/counts/foot.json is typed in from public City documents.
"""
from common import S, write_json

HPMS = "https://geo.dot.gov/server/rest/services/Hosted/HPMS_FULL_CA_2025/FeatureServer/0"
STOPS = "https://services5.arcgis.com/XEP9VsTqaoaBCLbL/arcgis/rest/services/SacRT_Average_Weekday_Boardings_2022_WFL1/FeatureServer/0"
BOX = "-121.57,38.43,-121.35,38.69"


def rows(u, fields, where="1=1"):
    out = []
    while True:
        r = S.post(u + "/query", data=dict(geometry=BOX, geometryType="esriGeometryEnvelope", inSR=4326, outSR=4326, spatialRel="esriSpatialRelIntersects", where=where, f="json", outFields=fields, returnGeometry="true",
                                           resultOffset=len(out), resultRecordCount=1000), timeout=120)
        r.raise_for_status()
        j = r.json()
        if "error" in j:
            raise RuntimeError(str(j["error"])[:200])
        out += j.get("features", [])
        if not j.get("exceededTransferLimit"):
            return out


h = [[a["route_id"], a["f_system"], a["facility_type"], a["aadt"], [[[round(x, 5), round(y, 5)] for x, y, *_ in p] for p in f["geometry"]["paths"]]]
     for f in rows(HPMS, "route_id,f_system,facility_type,aadt", "aadt > 0") for a in [f["attributes"]] if f.get("geometry") and a["route_id"].split("_")[0] not in ("YOL", "RND")]
b = [[a["STOP_NAME"], round(f["geometry"]["x"], 6), round(f["geometry"]["y"], 6), round(a["ON_"], 1), round(a["OFF_"], 1)] for f in rows(STOPS, "STOP_NAME,ON_,OFF_") for a in [f["attributes"]]]
assert len(h) > 4000 and len(b) > 1000, "far fewer rows than before, so the last good files stay"
write_json("data/counts/hpms.json", dict(source="FHWA Highway Performance Monitoring System, California 2025 submission", url=HPMS, columns=["route", "road class", "1 one way, 2 two way, 4 ramp", "average daily traffic", "lines"], rows=h))
write_json("data/counts/sacrt_stops.json", dict(source="SacRT Average Weekday Boardings 2022, by stop", url=STOPS, columns=["stop", "longitude", "latitude", "on", "off"], rows=b))
