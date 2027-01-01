"""List the billboards mapped in OpenStreetMap inside the City of Sacramento. Runs on GitHub Actions.

Only signs tagged advertising=billboard. Operators' names and contacts are never read. Writes data/site/billboards.json.
If the map server can't be reached, the last good list stays. Cars passing each one are worked out on the page from the simulated streets.
"""
import json
import pathlib
import sys
import time

import requests

from common import S, log, write_json

OUT = pathlib.Path("data/site/billboards.json")
HOSTS = ("overpass-api.de", "overpass.private.coffee")
META = json.loads(pathlib.Path("data/site/meta.json").read_text())


def inside(x, y):
    yes = False
    for ring in META["outline"]:
        for (a, b), (c, d) in zip(ring, ring[1:] + ring[:1]):
            if (b > y) != (d > y) and x < (c - a) * (y - b) / (d - b) + a:
                yes = not yes
    return yes


def main():
    w, s, e, n = META["bounds"]
    q = f'[out:json][timeout:90];nwr["advertising"="billboard"]({s},{w},{n},{e});out center tags;'
    for host in HOSTS:
        try:
            r = S.post(f"https://{host}/api/interpreter", data={"data": q}, timeout=(15, 120))
            r.raise_for_status()
            j = r.json()
            break
        except (requests.RequestException, ValueError) as err:
            log(host, type(err).__name__)
            time.sleep(5)
    else:
        log("No map server answered. Keeping the last good list.")
        return 0 if OUT.exists() else 1
    out = []
    for x in j["elements"]:
        p = x if "lat" in x else x["center"]
        if inside(p["lon"], p["lat"]):
            out.append(dict(id=f"{x['type'][0]}{x['id']}", lon=round(p["lon"], 6), lat=round(p["lat"], 6), lit=x["tags"].get("lit") == "yes"))
    if not out and OUT.exists():
        log("An empty answer. Keeping the last good list.")
        return 0
    write_json(OUT, dict(source="OpenStreetMap", date=j["osm3s"]["timestamp_osm_base"][:10], billboards=sorted(out, key=lambda b: b["id"])))
    log(len(out), "billboards inside the city, of", len(j["elements"]), "nearby")
    return 0


if __name__ == "__main__":
    sys.exit(main())
