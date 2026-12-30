"""Temporary: category lists and formats. No personal fields."""
import collections, json, pathlib, re, time, traceback, requests
B = "https://services5.arcgis.com/54falWtcpty3V47Z/arcgis/rest/services"
O = {}
S = requests.Session(); S.headers["User-Agent"] = "sacramento-simulator/1.0"
def q(u, **p):
    j = S.get(u + "/query", params={"f": "json", "where": "1=1", "returnGeometry": "false", **p}, timeout=90).json()
    if "error" in j: raise RuntimeError(j["error"])
    return j
def groups(u, f, where="1=1"):
    j = q(u, where=where, groupByFieldsForStatistics=f, outStatistics=json.dumps([dict(statisticType="count", onStatisticField="OBJECTID", outStatisticFieldName="n")]))
    return sorted([[*[x["attributes"][k] for k in f.split(",")], x["attributes"]["n"]] for x in j["features"]], key=lambda x: -x[-1])
def part(name):
    def d(fn):
        try: O[name] = fn()
        except Exception: O[name] = "FAILED " + traceback.format_exc()[-500:]
    return d
@part("active_categories")
def _(): return groups(B + "/account_data_with_header_NEW/FeatureServer/0", "Business_Description", "Current_License_Status='Active'")
@part("address_types")
def _(): return groups(B + "/All_Addresses/FeatureServer/2", "ADDRESSTYPE,MAILTYPE")
@part("cases")
def _():
    rows, off = [], 0
    while True:
        f = q(B + "/Vacant_Lot_Program/FeatureServer/0", outFields="CASE_NUMBER", resultOffset=off, resultRecordCount=1000, orderByFields="OBJECTID")["features"]
        if not f: break
        rows += [x["attributes"]["CASE_NUMBER"] or "" for x in f]; off += len(f)
    return dict(masks=collections.Counter(re.sub(r"\d", "9", r) for r in rows).most_common(12), prefixes=sorted(collections.Counter(r[:5] for r in rows).items())[:80], sample=rows[:8])
@part("permits")
def _():
    out = {}
    for s in ("BldgPermitIssued_CurrentYear", "BldgPermitIssued_Archive"):
        u = f"{B}/{s}/FeatureServer/0"
        fs = [f["name"] for f in S.get(u, params={"f": "json"}).json()["fields"]]
        out[s] = {"fields": fs}
        for f in fs:
            if re.search(r"status|type|category|class", f, re.I):
                try: out[s][f] = groups(u, f)[:40]
                except Exception as e: out[s][f] = str(e)[:100]
        pick = [f for f in fs if re.search(r"number|apn|parcel|date|status|address|units", f, re.I) and not re.search("contractor|owner|phone|name", f, re.I)]
        out[s]["sample"] = [x["attributes"] for x in q(u, outFields=",".join(pick), resultRecordCount=3)["features"]]
    return out
@part("code_sites")
def _():
    out = {}
    for u in ("https://library.qcode.us/robots.txt", "https://library.qcode.us/lib/sacramento_ca/pub/city_code/item/title_17", "https://ecode360.com/robots.txt", "https://ecode360.com/SA5009", "https://www.cityofsacramento.gov/community-development/planning/zoning"):
        try:
            r = S.get(u, timeout=40); t = re.sub(r"(?s)<script.*?</script>|<[^>]+>", " ", r.text)
            out[u] = [r.status_code, r.url, len(r.text), re.sub(r"\s+", " ", t)[:700], [h for h in re.findall(r'href="([^"]+)"[^>]*>([^<]{0,80})', r.text) if re.search("17\\.2|zon|commercial", h[1], re.I)][:25]]
        except Exception as e: out[u] = str(e)[:200]
    return out
pathlib.Path("data/probe.json").write_text(json.dumps(O, indent=0, ensure_ascii=False), encoding="utf-8")
