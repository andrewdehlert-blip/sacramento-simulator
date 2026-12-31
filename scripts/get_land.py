"""Look at the city layers first (first test run; replaced by the real script)."""
import json

from common import CITY_ORG, S, arc, get, log, write_json

out = {}


def q(u, **p):
    p.setdefault("f", "json")
    p.setdefault("where", "1=1")
    j = get(u + "/query", params=p).json()
    return j.get("count", [f["attributes"] for f in j.get("features", [])] if "features" in j else j.get("error", j))


def groups(u, fields, oid="OBJECTID", where="1=1"):
    r = q(u, where=where, groupByFieldsForStatistics=fields, outStatistics=json.dumps([dict(statisticType="count", onStatisticField=oid, outStatisticFieldName="n")]), orderByFields="n DESC")
    return [list(x.values()) for x in r][:80] if isinstance(r, list) else r


for svc in ("Public_Facing_Zoning_Viewer", "Title_17_Amendments_to_Zoning_and_General_Plan", "Zoning", "LeapVParcel", "Vacant_Lot_Program", "SPDs", "TOD_Regulations_2024", "ParkingRestrictedArea", "Streetcar_Line", "Streetcar_Stops", "lightrail_stations", "Specific_Plan_Areas", "All_Addresses"):
    try:
        b = f"{CITY_ORG}/{svc}/FeatureServer"
        m = get(b, params={"f": "json"}).json()
        o = out[svc] = dict(item=m.get("serviceItemId"), description=m.get("serviceDescription"), text=m.get("description"), layers={})
        if m.get("serviceItemId"):
            i = get(f"https://www.arcgis.com/sharing/rest/content/items/{m['serviceItemId']}", params={"f": "json"}).json()
            o["about"] = {k: i.get(k) for k in ("title", "snippet", "description", "modified", "tags", "accessInformation")}
        for l in m.get("layers", []) + m.get("tables", []):
            x = get(f"{b}/{l['id']}", params={"f": "json"}).json()
            r = (x.get("drawingInfo") or {}).get("renderer") or {}
            o["layers"][l["id"]] = dict(name=x.get("name"), text=x.get("description"), draws=[r.get(k) for k in ("type", "field1", "field2", "valueExpression")], where=x.get("definitionQuery") or x.get("viewDefinitionQuery"),
                                        fields={f["name"]: f.get("alias") for f in x.get("fields", [])}, rows=q(f"{b}/{l['id']}", returnCountOnly="true"))
    except Exception as e:
        out[svc] = f"{type(e).__name__}: {str(e)[:200]}"
    log(svc, json.dumps(out[svc])[:6000])
V = f"{CITY_ORG}/Public_Facing_Zoning_Viewer/FeatureServer"
T = f"{CITY_ORG}/Title_17_Amendments_to_Zoning_and_General_Plan/FeatureServer/0"
for name, f in {
    "viewer action": lambda: groups(V + "/0", "PLNG_ACTION"),
    "viewer 0 base": lambda: groups(V + "/0", "BASEZN_NEW,BASEZN_OLD", where="BASEZN_NEW<>BASEZN_OLD"),
    "viewer 1 base": lambda: groups(V + "/1", "BASEZN_NEW,BASEZN_OLD", where="BASEZN_NEW<>BASEZN_OLD"),
    "viewer all": lambda: groups(V + "/0", "BASEZN_NEW"),
    "viewer spd": lambda: groups(V + "/0", "SPD_NEW"),
    "viewer overlay": lambda: groups(V + "/0", "OVERLAYS_NEW"),
    "viewer changed": lambda: q(V + "/0", where="ZONE_NEW<>ZONE_OLD", outFields="APN,PLNG_ACTION,ZONE_NEW,ZONE_OLD", returnGeometry="false", resultRecordCount=40),
    "title17": lambda: groups(T, "Existing_Base_Zone,New_Base_Zone", where="Existing_Base_Zone<>New_Base_Zone"),
    "title17 flag": lambda: groups(T, "Zone_Amendment"),
    "title17 same": lambda: groups(T, "Existing_Base_Zone"),
    "leap use": lambda: groups(f"{CITY_ORG}/LeapVParcel/FeatureServer/0", "EXISTING_U"),
    "leap tier": lambda: groups(f"{CITY_ORG}/LeapVParcel/FeatureServer/0", "TIER"),
    "leap zone": lambda: groups(f"{CITY_ORG}/LeapVParcel/FeatureServer/0", "BASE_ZONE"),
    "lot status": lambda: groups(f"{CITY_ORG}/Vacant_Lot_Program/FeatureServer/0", "CASE_STATUS"),
    "leap sample": lambda: q(f"{CITY_ORG}/LeapVParcel/FeatureServer/0", outFields="APN,STREET_NBR,STREET_NAM,CALC_ACRES,EXISTING_U,BASE_ZONE,TIER,PERMIT_NUM", returnGeometry="false", resultRecordCount=8),
    "lot sample": lambda: q(f"{CITY_ORG}/Vacant_Lot_Program/FeatureServer/0", outFields="APN,ADDRESS,CASE_NUMBER,CASE_STATUS", returnGeometry="false", resultRecordCount=8),
    "zoning spd": lambda: groups(f"{CITY_ORG}/Zoning/FeatureServer/0", "SPDNAME"),
    "zoning overlay": lambda: groups(f"{CITY_ORG}/Zoning/FeatureServer/0", "OVERLAY"),
    "zoning newest": lambda: q(f"{CITY_ORG}/Zoning/FeatureServer/0", outFields="BASE_ZONE,ZONE,ORDINANCE,ORD_DATE,CHANG_DATE", orderByFields="CHANG_DATE DESC", returnGeometry="false", resultRecordCount=12),
}.items():
    try:
        out[name] = f()
    except Exception as e:
        out[name] = f"{type(e).__name__}: {str(e)[:200]}"
    log(name, json.dumps(out[name])[:5000])
write_json("data/source_tests/land_probe.json", out, indent=1)
