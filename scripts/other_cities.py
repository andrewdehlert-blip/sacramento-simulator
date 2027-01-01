"""Describe every California intersection where Caltrans counted walkers (2023 to 2025), and Sacramento's ten counted ones, the same way:
jobs, residents who work and shops within a walk, transit stops. Writes data/source_tests/other_cities.json."""
import collections, csv, datetime, gzip, io, json, pathlib, sys, time
sys.path.insert(0, "scripts")
import numpy as np
from scipy.spatial import cKDTree
from common import S, get, log, write_json
pkg = get("https://data.ca.gov/api/3/action/package_show", params={"id": "at-count-dataset"}).json()["result"]["resources"]
tot, days, where, hours = collections.defaultdict(float), collections.defaultdict(set), {}, collections.defaultdict(lambda: np.zeros(24))
for r in pkg:
    if r["format"].upper() != "CSV" or not r["name"].startswith("Pedestrian Count"): continue
    with S.get(r["url"], stream=True, timeout=(20, 300)) as q:
        q.raise_for_status()
        for x in csv.DictReader(l.decode("utf-8-sig", "replace") for l in q.iter_lines()):
            try: d = datetime.datetime.fromisoformat(x["date"].replace("Z", "")); c = float(x["count"]); ll = (float(x["latitude"]), float(x["longitude"]))
            except (ValueError, KeyError, TypeError): continue
            k = x["loc_id"]; where[k] = ll; w = "weekday" if d.weekday() < 5 else "saturday" if d.weekday() == 5 else None
            if w: hours[k, w][d.hour] += c; days[k, w].add(d.date())
    log(r["name"], len(where), "sites so far")
SAC = {"J13": (38.57933, -121.48824), "J14": (38.57895, -121.48681), "K15": (38.57750, -121.48587), "12C": (38.58683, -121.48769), "12D": (38.58560, -121.48824), "12E": (38.58437, -121.48877), "12F": (38.58313, -121.48930), "12G": (38.58190, -121.48984), "12H": (38.58157, -121.49000), "16D": (38.58469, -121.48236)}
if len(sys.argv) > 1: SAC = {k: tuple(v) for k, v in json.loads(pathlib.Path(sys.argv[1]).read_text()).items()}
P = {**where, **SAC}; ids = list(P); K = np.array([110950, 111320 * np.cos(np.radians(37))]); xy = np.array([P[i] for i in ids])
def lodes(u): return csv.DictReader(io.TextIOWrapper(gzip.GzipFile(fileobj=io.BytesIO(get(u).content)), "utf-8"))
B = "https://lehd.ces.census.gov/data/lodes/LODES8/ca/"
blk = {}
for x in lodes(B + "ca_xwalk.csv.gz"):
    la, lo = float(x["blklatdd"]), float(x["blklondd"])
    blk[x["tabblk2020"]] = (la, lo)
names = list(blk); at = {b: i for i, b in enumerate(names)}; bxy = np.array([blk[b] for b in names]); log("blocks", len(names))
J = np.zeros((len(names), 5)); cols = ["jobs", "office", "food_fun", "shops", "health_school"]
for x in lodes(B + "wac/ca_wac_S000_JT00_2024.csv.gz"):
    i = at.get(x["w_geocode"]); v = lambda *n: sum(int(x[f"CNS{a:02d}"]) for a in n)
    if i is not None: J[i] = [int(x["C000"]), v(9, 10, 11, 12, 13, 20), v(17, 18), v(7), v(15, 16)]
H = np.zeros(len(names))
for x in lodes(B + "rac/ca_rac_S000_JT00_2024.csv.gz"):
    i = at.get(x["h_geocode"]);
    if i is not None: H[i] = int(x["C000"])
out = []
for n, i in enumerate(ids):
    d = np.hypot(*((bxy - xy[n]) * [110950, 111320 * np.cos(np.radians(xy[n][0]))]).T)
    f = {}
    for m in (250, 500, 1000):
        k = d < m; f[f"homes_{m}"] = float(H[k].sum()); f.update({f"{c}_{m}": float(J[k, j].sum()) for j, c in enumerate(cols)})
    la, lo = xy[n]; f["osm"] = {}
    for m in (200, 400):
        q = f"""[out:json][timeout:60];nwr(around:{m},{la},{lo})[shop];out count;nwr(around:{m},{la},{lo})[amenity~"^(restaurant|cafe|fast_food|bar|pub|bank|pharmacy|cinema|theatre|library|ice_cream)$"];out count;(node(around:{m},{la},{lo})[highway=bus_stop];node(around:{m},{la},{lo})[railway~"station|tram_stop|halt"];);out count;nwr(around:{m},{la},{lo})[amenity~"^(school|university|college)$"];out count;"""
        for t in range(6):
            try:
                r = S.post(f"https://{('overpass-api.de', 'overpass.private.coffee')[t % 2]}/api/interpreter", data={"data": q}, timeout=(15, 90)); r.raise_for_status(); f["osm"][str(m)] = [int(e["tags"]["total"]) for e in r.json()["elements"]]; break
            except Exception as e: time.sleep(6 * (t + 1))
        time.sleep(1.2)
    row = dict(id=i, at=[round(float(v), 5) for v in xy[n]], sacramento=i in SAC, features=f)
    for w in ("weekday", "saturday"):
        if days[i, w]: row[w] = dict(days=len(days[i, w]), per_hour=(hours[i, w] / len(days[i, w])).round(2).tolist())
    out.append(row)
log("places described", len(out), "without shops data", sum(len(o["features"]["osm"]) < 2 for o in out))
write_json("data/source_tests/other_cities.json", out)
