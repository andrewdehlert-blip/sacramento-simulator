"""Which free public sources list real billboards in Sacramento? Saves counts, fields and a few plain rows. No owners' names."""
import json, pathlib, sys
sys.path.insert(0, "scripts")
import requests
H = {"User-Agent": "sacramento-simulator (GitHub Actions)"}
BOX = (38.437, -121.561, 38.686, -121.362)
out = {}
q = f"""[out:json][timeout:90];nwr["advertising"]({','.join(map(str, BOX))});out center tags;"""
for u in ("https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter"):
    try:
        r = requests.post(u, data={"data": q}, headers=H, timeout=120); r.raise_for_status()
        e = r.json()["elements"]; out["osm"] = [dict(id=f"{x['type'][0]}{x['id']}", lat=x.get("lat") or x["center"]["lat"], lon=x.get("lon") or x["center"]["lon"], tags={k: v for k, v in x["tags"].items() if not k.startswith(("operator", "contact", "phone"))}) for x in e]; break
    except Exception as e: out.setdefault("osm_errors", []).append(f"{u} {type(e).__name__} {str(e)[:150]}")
def get(u, **p):
    r = requests.get(u, params={"f": "json", **p}, headers=H, timeout=60); r.raise_for_status(); return r.json()
import re
WORD = re.compile(r"billboard|outdoor.?adv|\boda\b|_oda|sign(s|age)?\b|advert", re.I)
for name, root in (("caltrans", "https://caltrans-gis.dot.ca.gov/arcgis/rest/services"), ("city", "https://services5.arcgis.com/54falWtcpty3V47Z/arcgis/rest/services")):
    hits = []
    try:
        top = get(root); sv = list(top.get("services", []))
        for f in top.get("folders", []):
            try: sv += get(f"{root}/{f}").get("services", [])
            except Exception as e: hits.append(f"{f}: {type(e).__name__}")
        out[name + "_services"] = len(sv)
        for s in sv:
            if WORD.search(s["name"]):
                u = s.get("url") or f"{root}/{s['name']}/{s['type']}"
                try:
                    for l in get(u).get("layers", []):
                        i = get(f"{u}/{l['id']}"); n = get(f"{u}/{l['id']}/query", where="1=1", returnCountOnly="true").get("count")
                        hits.append(dict(service=s["name"], layer=l["name"], url=f"{u}/{l['id']}", rows=n, fields=[x["name"] for x in i.get("fields", [])], terms=(i.get("copyrightText") or "")[:300], about=re.sub("<.*?>", " ", i.get("description") or "")[:400]))
                except Exception as e: hits.append(f"{s['name']}: {type(e).__name__}")
    except Exception as e: hits.append(f"{type(e).__name__} {str(e)[:150]}")
    out[name] = hits
pathlib.Path("data/source_tests/billboards.json").write_text(json.dumps(out, indent=1))
print(len(out.get("osm", [])), {k: len(v) for k, v in out.items() if isinstance(v, list)})
