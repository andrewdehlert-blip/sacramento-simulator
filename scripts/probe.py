"""Temporary: spending item names and address fields. No personal fields."""
import json, pathlib, traceback, requests
B = "https://services5.arcgis.com/54falWtcpty3V47Z/arcgis/rest/services"
O = {}
S = requests.Session(); S.headers["User-Agent"] = "sacramento-simulator/1.0"


def part(name):
    def d(fn):
        try: O[name] = fn()
        except Exception: O[name] = "FAILED " + traceback.format_exc()[-600:]
    return d


@part("addresses")
def _():
    out = {}
    m = S.get(B + "/All_Addresses/FeatureServer", params={"f": "json"}).json()
    for l in m.get("layers", []) + m.get("tables", []):
        u = f"{B}/All_Addresses/FeatureServer/{l['id']}"
        x = S.get(u, params={"f": "json"}).json()
        c = S.get(u + "/query", params={"f": "json", "where": "1=1", "returnCountOnly": "true"}).json()
        s = S.get(u + "/query", params={"f": "json", "where": "1=1", "outFields": "*", "resultRecordCount": 3, "outSR": 4326}).json()
        out[u] = dict(name=l["name"], geom=x.get("geometryType"), max=x.get("maxRecordCount"), count=c, sample=[f["attributes"] for f in s.get("features", [])])
    return out
@part("cx")
def _():
    j = S.get("https://api.db.nomics.world/v22/datasets/BLS/cx", timeout=90).json()
    d = j["datasets"]["docs"][0]
    v = d["dimensions_values_labels"]
    want = "FOODHOME FOODAWAY ALCAWAY DRUGS APPAREL PERSCARE 650310 440210 440120 HHPERSRV 560110 560210 PETS 610310 610320 READING 600310 620111 620121 320903 670310 190903 INCBEFTX MISCHHEQ".split()
    out = {"dims": list(v), "indexed": d.get("indexed_at")}
    for k, x in v.items():
        x = dict(x) if not isinstance(x, dict) else x
        out[k] = {c: x[c] for c in want if c in x} or list(x.items())[:12]
        if "item" in k.lower():
            out["search"] = {c: n for c, n in x.items() if any(w in n.lower() for w in ("laundry", "book", "hardware", "day care", "daycare", "babysit", "club", "restaurant", "carry-out", "bakery", "bicycl", "bank", "tools", "eyecare", "physician", "dental", "vet services", "pet"))}
    return out


pathlib.Path("data/probe.json").write_text(json.dumps(O, indent=0, ensure_ascii=False), encoding="utf-8")
