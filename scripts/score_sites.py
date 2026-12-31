"""Step 3 (scoring). Likely customers and sales for all eleven business types at every storefront and lot.

python scripts/score_sites.py --fetch   downloads two public lists (needs GitHub Actions, see .github/workflows/score.yml)
python scripts/score_sites.py           writes data/site/site_scores.json from files already in the project
"""
import csv
import io
import json
import pathlib
import re
import sys
import zipfile

from common import get, log, write_json

COMP = pathlib.Path("data/competitors_core.json")
CHHS = "https://data.chhs.ca.gov/dataset/46ffcbdf-4874-4cc1-92c2-fb715e3ad014/resource/7aed8063-cea7-4367-8651-c81643164ae0/download/tmpwya01y9s.csv"
CHHS_MAP = "https://gis.data.chhs.ca.gov/api/download/v1/items/db31b0884a074cff9260facb3f2ade45/csv?layers=0"
ECON = "https://www2.census.gov/programs-surveys/economic-census/data/2022/sector{s}/EC22{s}BASIC.zip"
NAICS = {"722515": ("72", "coffee and snack bars"), "713940": ("71", "fitness and recreation centers"), "445131": ("44", "convenience stores"),
         "812310": ("81", "coin laundries"), "811192": ("81", "car washes"), "812111": ("81", "barber shops"), "812112": ("81", "beauty salons"),
         "812199": ("81", "other personal care, massage and day spas included"), "624410": ("62", "child care services"), "611691": ("61", "exam preparation and tutoring")}
GEO = {"0500000US06067": "county", "1600000US0664000": "city"}


def fetch():
    """Licensed childcare centers with places and position, and 2022 sales by trade. No licensee, manager, phone or home provider is kept or logged."""
    out = json.loads(COMP.read_text()) if COMP.exists() else {}
    try:
        t = get(CHHS).content.decode("utf-8-sig", "replace")
        rows = [{k.strip().lower(): v for k, v in r.items() if k} for r in csv.DictReader(io.StringIO(t))]
        log("childcare columns", list(rows[0]), len(rows))
        keep = ("facility_number", "facility_name", "facility_zip", "facility_capacity", "facility_status", "file_date", "facility_type")
        rows = [{k: (r.get(k) or "").strip() for k in keep} for r in rows if "SACRAMENTO" in (r.get("county_name") or "").upper()]
        log("Sacramento County centers", len(rows), sorted({r["facility_status"] for r in rows}))
        where = {}
        try:
            g = csv.DictReader(io.StringIO(get(CHHS_MAP).content.decode("utf-8-sig", "replace")))
            log("map columns", g.fieldnames)
            low = {c.lower(): c for c in g.fieldnames}
            num = next(low[c] for c in low if re.search(r"fac.*(nbr|num|no)\b", c))
            lon = next(low[c] for c in low if c in ("x", "longitude", "fac_longitude", "lon", "long") or "longitude" in c)
            lat = next(low[c] for c in low if c in ("y", "latitude", "fac_latitude", "lat") or "latitude" in c)
            for r in g:
                where[r[num].lstrip("0").split(".")[0]] = (r[lon], r[lat])
            log("map rows", len(where))
        except Exception as e:
            log("childcare map file failed", type(e).__name__, str(e)[:200])
        cc, lost = [], 0
        for r in rows:
            if r["facility_status"].upper() not in ("LICENSED", "ON PROBATION"):
                continue
            p = where.get(r["facility_number"].lstrip("0"))
            try:
                x, y = float(p[0]), float(p[1])
                assert -122 < x < -121 and 38 < y < 39
            except Exception:
                x = y = None
                lost += 1
            person = re.match(r"^[A-Z'\- ]+, ", r["facility_name"])
            cc.append([None if person else r["facility_name"].title(), x and round(x, 5), y and round(y, 5), int(float(r["facility_capacity"] or 0)), r["facility_zip"][:5], r["facility_type"]])
        out["licensed_childcare"] = dict(source="California Community Care Licensing, Child Care Centers", url=CHHS, date=rows[0]["file_date"], columns=["name", "lon", "lat", "licensed places", "zip", "kind"], without_position=lost, rows=cc)
        log("licensed centers kept", len(cc), "without position", lost, "places", sum(c[3] for c in cc))
    except Exception as e:
        log("childcare list failed", type(e).__name__, str(e)[:300])
    found = {}
    for s in sorted({v[0] for v in NAICS.values()}):
        u = ECON.format(s=s)
        try:
            z = zipfile.ZipFile(io.BytesIO(get(u).content))
            n = max((i for i in z.infolist()), key=lambda i: i.file_size).filename
            head = None
            with z.open(n) as f:
                for line in io.TextIOWrapper(f, "latin-1"):
                    if head is None:
                        head = [c.strip('#" \n').upper() for c in line.split("|")]
                        log(s, n, head)
                        ci = next(i for i, c in enumerate(head) if c.startswith("NAICS") and not c.endswith(("_F", "LABEL", "_TTL")))
                        continue
                    if "US06067|" not in line and "US0664000|" not in line:
                        continue
                    v = [x.strip().strip('"') for x in line.split("|")]
                    g = next((GEO[x] for x in v[:12] if x in GEO), None)
                    if g and v[ci] in NAICS:
                        r = dict(zip(head, v))
                        found.setdefault(v[ci], []).append(dict(area=g, **{k: r[k] for k in r if re.match(r"(ESTAB|RCPTOT|EMP|PAYANN|TYPOP|TAXSTAT|FIRM)", k)}))
        except Exception as e:
            log("Economic Census failed", s, type(e).__name__, str(e)[:200])
    for k, r in sorted(found.items()):
        log(k, NAICS[k][1], json.dumps(r)[:900])
    out["economic_census_2022"] = dict(source="U.S. Census Bureau, 2022 Economic Census, places with staff", url=ECON, note="RCPTOT and PAYANN are in thousands of dollars", trades={k: dict(label=NAICS[k][1], rows=v) for k, v in found.items()})
    write_json(COMP, out, indent=0)


if __name__ == "__main__" and "--fetch" in sys.argv:
    fetch()
    sys.exit()
