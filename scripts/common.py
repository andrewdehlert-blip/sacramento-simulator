"""Shared helpers: honest downloads, logging and checks."""
import json
import os
import pathlib
import time
import urllib.parse

import requests

RAW = pathlib.Path(os.environ.get("RAW_DIR", "data/raw"))
RAW.mkdir(parents=True, exist_ok=True)
AGENT = "sacramento-simulator (GitHub Actions; +https://github.com/andrewdehlert-blip/sacramento-simulator)"
S = requests.Session()
S.headers["User-Agent"] = AGENT
CITY_ORG = "https://services5.arcgis.com/54falWtcpty3V47Z/arcgis/rest/services"
START = time.time()


def log(*a):
    print(f"[{time.time() - START:6.0f}s]", *a, flush=True)


def get(url, tries=3, **kw):
    kw.setdefault("timeout", (20, 300))
    for i in range(tries):
        try:
            r = S.get(url, **kw)
            r.raise_for_status()
            return r
        except requests.RequestException as e:
            code = getattr(e.response, "status_code", None)
            if i == tries - 1 or (code and code < 500 and code != 429):
                raise
            time.sleep(15 * (i + 1))


def download(url, name=None):
    """Save a file once; return its path and the source's own file date."""
    p = RAW / (name or urllib.parse.urlparse(url).path.rsplit("/", 1)[-1])
    d = p.with_name(p.name + ".date")
    if not p.exists():
        with get(url, stream=True) as r:
            part = p.with_name(p.name + ".part")
            with part.open("wb") as f:
                for c in r.iter_content(1 << 20):
                    f.write(c)
            d.write_text(r.headers.get("Last-Modified", "")[5:16])
            part.rename(p)
        log("downloaded", url, f"{p.stat().st_size / 1e6:.1f} MB")
    return p, d.read_text() if d.exists() else ""


def newest(pattern, years, name=None):
    """Newest year that exists. Returns path, year, file date, address."""
    err = None
    for y in years:
        u = pattern.format(y=y)
        try:
            p, d = download(u, name)
            return p, y, d, u
        except requests.RequestException as e:
            err = e
    raise err


def arc(service, fields="*", geometry=True, where="1=1", lid=None, page=2000):
    """Read a whole City map layer. Returns features, address, last edit date; checks the row count."""
    base = f"{CITY_ORG}/{service}/FeatureServer"
    if lid is None:
        m = get(base, params={"f": "json"}).json()
        lid = (m.get("layers", []) + m.get("tables", []))[0]["id"]
    u = f"{base}/{lid}"
    m = get(u, params={"f": "json"}).json()
    ed = (m.get("editingInfo") or {}).get("dataLastEditDate") or (m.get("editingInfo") or {}).get("lastEditDate")
    day = time.strftime("%Y-%m-%d", time.gmtime(ed / 1000)) if ed else None
    want = get(u + "/query", params={"where": where, "returnCountOnly": "true", "f": "json"}).json()["count"]
    out = []
    while True:
        j = get(u + "/query", params={"where": where, "outFields": fields, "returnGeometry": str(geometry).lower(), "outSR": 4326,
                                      "orderByFields": m.get("objectIdField", "OBJECTID"), "resultOffset": len(out), "resultRecordCount": page, "f": "json"}).json()
        if "error" in j:
            raise RuntimeError(f"{service}: {str(j['error'])[:200]}")
        f = j.get("features", [])
        out += f
        if not f or len(out) >= want:
            break
    if len(out) != want:
        raise RuntimeError(f"{service}: got {len(out)} of {want} rows")
    log(service, len(out), "rows, edited", day)
    return out, u, day


def write_json(path, obj, **kw):
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    kw.setdefault("separators", (",", ":"))
    path.write_text(json.dumps(obj, ensure_ascii=False, **kw), encoding="utf-8")
