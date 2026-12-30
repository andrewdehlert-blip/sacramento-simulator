"""Temporary: look at field values needed to write fetch_data.py. No personal fields."""
import collections, json, pathlib, traceback, requests
B = "https://services5.arcgis.com/54falWtcpty3V47Z/arcgis/rest/services"
O = {}
S = requests.Session(); S.headers["User-Agent"] = "sacramento-simulator/1.0"


def q(u, **p):
    p.setdefault("f", "json"); p.setdefault("where", "1=1"); p.setdefault("returnGeometry", "false")
    j = S.get(u + "/query", params=p, timeout=90).json()
    if "error" in j: raise RuntimeError(j["error"])
    return j


def groups(u, f):
    j = q(u, groupByFieldsForStatistics=f, outStatistics=json.dumps([dict(statisticType="count", onStatisticField="OBJECTID", outStatisticFieldName="n")]))
    return [[*[x["attributes"][k] for k in f.split(",")], x["attributes"]["n"]] for x in j["features"]]


def part(name):
    def d(fn):
        try: O[name] = fn()
        except Exception: O[name] = "FAILED " + traceback.format_exc()[-600:]
    return d


@part("lots")
def _(): return groups(B + "/Vacant_Lot_Program/FeatureServer/0", "CASE_STATUS")
@part("zones")
def _(): return groups(B + "/Zoning/FeatureServer/0", "BASE_ZONE,DESCRIPTION")
@part("zone_types")
def _(): return groups(B + "/Zoning/FeatureServer/0", "TYPE")
@part("hoods")
def _(): return sorted(x["attributes"]["NAME"] or "" for x in q(B + "/Neighborhoods/FeatureServer/0", outFields="NAME")["features"])
@part("addresses")
def _():
    u = B + "/All_Addresses/FeatureServer"
    m = S.get(u + "/0", params={"f": "json"}).json()
    return dict(fields=[f["name"] for f in m["fields"]], geom=m.get("geometryType"), max=m.get("maxRecordCount"), n=q(u + "/0", returnCountOnly="true")["count"])
@part("register")
def _():
    m = S.get(B + "/account_data_with_header_NEW/FeatureServer", params={"f": "json"}).json()
    lay = (m.get("layers", []) + m.get("tables", []))[0]["id"]
    u = f"{B}/account_data_with_header_NEW/FeatureServer/{lay}"
    m = S.get(u, params={"f": "json"}).json()
    oid = m.get("objectIdField") or "OBJECTID"
    rows, off = [], 0
    while off < 60000:
        j = q(u, outFields="*", resultOffset=off, resultRecordCount=2000, orderByFields=oid)
        rows += [x["attributes"] for x in j["features"]]; off += len(j["features"])
        if not j["features"] or not j.get("exceededTransferLimit"): break
    out = dict(read=len(rows), geometry=m.get("geometryType"), fields={})
    for f in rows[0]:
        v = [r[f] for r in rows if r[f] not in (None, "", " ")]
        c = collections.Counter(map(str, v))
        d = dict(type=next((x["type"] for x in m["fields"] if x["name"] == f), None), filled=len(v), distinct=len(c))
        # values shown only when shared by many rows, so no person's details
        if not any(k in f.lower() for k in ("name", "phone", "mail", "owner", "addr", "street", "contact", "dba")):
            d["common"] = [x for x in c.most_common(60) if x[1] >= 25]
        out["fields"][f] = d
    return out
@part("cx_items")
def _():
    r = S.get("https://download.bls.gov/pub/time.series/cx/cx.item", timeout=60); r.raise_for_status()
    return r.text
@part("bls")
def _():
    items = "INCBEFTX INCAFTTX FOODHOME FOODAWAY ALCBEVG ALCAWAY BAKERY BAKPRODS BKRYPROD DRUGS NONPRESC APPAREL FOOTWEAR PERSCARE 650310 440210 HHPERSRV LAUNDRY MEDSERVS 560110 560210 PETSPLAY PETS 610310 620420 READING 590220 600310 620111 620121 670310 340211 340212 HKPGOPER MAINREPS 320903 PRFRNCDR FASTFOOD FULLSERV 190901 190902 190903 MISCHHEQ 320130 HOUSEOPS ENTRTAIN FEESADM TELEPHON OTHENTER SHOES".split()
    out = {}
    for i in range(0, len(items), 25):
        r = S.post("https://api.bls.gov/publicAPI/v1/timeseries/data/", json=dict(seriesid=[f"CXU{x}LB0104M" for x in items[i:i + 25]], startyear="2022", endyear="2026"), timeout=90)
        j = r.json(); out[f"msg{i}"] = [r.status_code, j.get("status"), j.get("message", [])[:5]]
        for s in (j.get("Results") or {}).get("series", []): out[s["seriesID"]] = {d["year"]: d["value"] for d in s["data"]}
    return out


pathlib.Path("data/probe.json").write_text(json.dumps(O, indent=0, ensure_ascii=False), encoding="utf-8")
