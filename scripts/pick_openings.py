"""Draw a blind random sample of shops that opened in the City in 2022 or 2023, to test the risk score.

The draw never looks at status, close date or expiry date. Those are added afterwards, only for the drawn
places, in a separate "register_outcome" object.

Privacy: the owner's last name is read only in memory, to drop every record whose business name contains it.
It is never printed, logged or saved. Owners' phone numbers, mailing addresses and first names are never requested.
Names that look like a person's own name are dropped too. Only the drawn places are saved, and only counts are logged.
Output: data/checks/openings_register.json
"""
import datetime as dt
import hashlib
import json
import pathlib
import random
import re
import sys
from collections import Counter, defaultdict

from shapely import STRtree
from shapely.geometry import Point, Polygon, shape

from common import arc, log, write_json
from make_storefronts import address_points, find, street

SEED = 20261231
FIRST, LAST = "2022-01-01", "2023-12-31"
DRAW = {"gym": 6, "convenience_store": 6, "laundromat": 6, "salon_barber": 6, "spa": 6, "childcare": 6, "tutoring": 5}
REGISTER = "account_data_with_header_NEW"
PLAIN = ["Account_Number", "Business_Name", "Business_Description", "Business_Start_Date", "Location_Street_Number", "Location_Direction",
         "Location_Street_Name", "Location_Street_Type", "Location_Unit", "Location_City", "Location_Zip_code", "Principal_Owner_Last_Name"]
OUTCOME = ["Current_License_Status", "Business_Close_Date", "Current_Expire_Date"]

# A trade word in the name says it is a shop, not only a person with a licence.
WORDS = {
    "gym": r"GYM|FITNESS|\bFIT\b|CROSSFIT|YOGA|PILATES|BARRE|BOXING|STRENGTH|TRAINING|STUDIO|ATHLETIC|MARTIAL|JIU|CYCLE|CLUB|WORKOUT",
    "convenience_store": r"MARKET|MART\b|MINIMART|LIQUOR|STORE|FOOD|GAS\b|EXPRESS|ELEVEN|CIRCLE K|AM ?PM|STOP|SHOP|GROCER|CONVENIENCE|DELI\b|CORNER",
    "laundromat": r"LAUND|WASH|COIN|LAVANDER|SUDS|CLEAN",
    "salon_barber": r"SALON|BARBER|HAIR|NAIL|BEAUTY|CUTS\b|LASH|BROW|STUDIO|PARLOR|SHOP",
    "spa": r"\bSPA\b|MASSAGE|WELLNESS|FOOT|REFLEXOLOGY|BODYWORK|RELAX|THERAPY",
    "childcare": r"CHILD|PRE-?SCHOOL|DAY ?CARE|SCHOOL|ACADEMY|LEARNING|KIDS|MONTESSORI|KINDER|EARLY|NURSERY",
    "tutoring": r"TUTOR|LEARNING|MATH|KUMON|SYLVAN|READING|EDUCATION|\bPREP\b|SCHOLAR|ACADEMIC|ACADEMY|SCHOOL|STUDY",
}
# For tutoring, schools that plainly teach something else.
NOT_TUTORING = r"DANCE|BALLET|MUSIC|MARTIAL|KARATE|JIU|TAEKWON|BEAUTY|BARBER|LASH|DRIVING|TRAFFIC|DRIVER|YOGA|SWIM|SOCCER|BASKETBALL|SPORTS|FITNESS|MASSAGE|PRESCHOOL|CHILD|ART\b|ARTS|ACTING|REAL ESTATE|SECURITY|COSMET|MEDICAL|NURS|CPR|FLIGHT"
SUITES = r"\bSOLA\b|PHENIX|SALON SUITE|SALON LOFT|MY SALON|IMAGE STUDIOS|\bSUITES?\b|\bROOM\b|\bCHAIR\b|\bBOOTH\b"
BEAUTY = {"BEAUTY - PARLORS & SHOPS", "BARBERSHOPS", "MASSAGE - ESTABLISHMENT"}
COMPANY = r"\b(INC|LLC|L L C|CORP|CORPORATION|CO|COMPANY|LP|LLP|LTD|GROUP|ENTERPRISES?|HOLDINGS?|PARTNERS(HIP)?|TRUST|FOUNDATION|CHURCH|DISTRICT|SERVICES?)\b"
GENERIC = set("THE A AN AND OF AT IN BY LLC INC CORP CO COMPANY SACRAMENTO SAC MIDTOWN DOWNTOWN NATOMAS CALIFORNIA CA".split())
GIVEN = set("""JAMES JOHN ROBERT MICHAEL WILLIAM DAVID RICHARD JOSEPH THOMAS CHARLES CHRISTOPHER DANIEL MATTHEW ANTHONY MARK DONALD STEVEN PAUL
ANDREW JOSHUA KENNETH KEVIN BRIAN GEORGE TIMOTHY RONALD EDWARD JASON JEFFREY RYAN JACOB GARY NICHOLAS ERIC JONATHAN STEPHEN LARRY JUSTIN SCOTT
BRANDON BENJAMIN SAMUEL GREGORY FRANK ALEXANDER RAYMOND PATRICK JACK DENNIS JERRY TYLER AARON JOSE ADAM NATHAN HENRY PETER KYLE CARLOS JUAN LUIS
JESUS MIGUEL VICTOR MARIO MANUEL ALEX ANGEL MARY PATRICIA JENNIFER LINDA ELIZABETH BARBARA SUSAN JESSICA SARAH KAREN LISA NANCY BETTY MARGARET
SANDRA ASHLEY KIMBERLY EMILY DONNA MICHELLE CAROL AMANDA DOROTHY MELISSA DEBORAH STEPHANIE REBECCA SHARON LAURA CYNTHIA KATHLEEN AMY ANGELA
SHIRLEY ANNA BRENDA PAMELA EMMA NICOLE HELEN SAMANTHA KATHERINE CHRISTINE RACHEL CAROLYN JANET MARIA HEATHER DIANE OLIVIA JULIE JOYCE VICTORIA
KELLY CHRISTINA LAUREN JOAN EVELYN OLGA ANDREA MEGAN CHERYL ALICIA VANESSA NATALIE TIFFANY CRYSTAL DANIELLE ERICA JASMINE MONICA VERONICA GABRIELA
ANA ROSA CARMEN DIANA TINA TRACY WENDY JENNY LILY KIM TONY JOE MIKE CHRIS MATT DAN STEVE JEFF BEN SAM NICK""".split())


def day(ms):
    return dt.datetime.fromtimestamp(ms / 1000, dt.timezone.utc).date().isoformat() if ms else None


def text(v):
    return re.sub(r"\s+", " ", str(v or "")).strip().upper()


def three_years(d):
    return f"{int(d[:4]) + 3}{d[4:]}" if d[5:] != "02-29" else f"{int(d[:4]) + 3}-03-01"


def has_owner_name(name, owner):
    """The owner field can also hold a company's name; that is not a person, so it does not count."""
    if len(owner) < 2 or re.search(COMPANY, owner) or any(re.search(w, owner) for w in WORDS.values()):
        return False
    flat = re.sub(r"[^A-Z ]", "", name)
    return any(len(p) > 1 and re.search(rf"\b{re.escape(p)}S?\b", flat) for p in re.sub(r"[^A-Z -]", "", owner).replace("-", " ").split())


def looks_like_person(name, words):
    """A common given name followed by one more word that is not a trade or place word."""
    left = [w for w in re.sub(r"[^A-Z' ]", " ", name).split() if w not in GENERIC]
    plain = [w for w in left if not re.search(words, w)]
    return len(plain) >= 2 and plain[0] in GIVEN


def main():
    types = {k: v for k, v in json.loads(pathlib.Path("data/business_types.json").read_text()).items() if k in DRAW}
    cats = sorted({c for v in types.values() for c in v})
    where = "Business_Description IN (" + ",".join("'" + c.replace("'", "''") + "'" for c in cats) + ")"
    feats, url, edited = arc(REGISTER, ",".join(PLAIN), geometry=False, where=where, lid=0)
    recs = []
    for f in feats:
        a = f["attributes"]
        addr = street(" ".join(text(a.get(k)) for k in ("Location_Direction", "Location_Street_Name", "Location_Street_Type")))
        recs.append({"account": str(a["Account_Number"]), "name": text(a["Business_Name"]), "cat": text(a["Business_Description"]), "start": day(a["Business_Start_Date"]),
                     "number": text(a["Location_Street_Number"]), "street": addr, "unit": text(a["Location_Unit"]), "city": text(a["Location_City"]),
                     "zip": text(a["Location_Zip_code"])[:5], "owner": text(a["Principal_Owner_Last_Name"])})
    at = defaultdict(list)
    for r in recs:
        at[r["number"], r["street"]].append(r)

    def crowd(r):
        """Salon suites: three or more units with beauty shops, or three others opened there within two years either side."""
        same = [x for x in at[r["number"], r["street"]] if x["cat"] in BEAUTY]
        y = int(r["start"][:4])
        near = [x for x in same if x is not r and x["start"] and abs(int(x["start"][:4]) - y) <= 2 and x["name"] != r["name"]]
        return len({x["unit"] for x in same if x["unit"]}) >= 3 or len(near) >= 3

    pools, why, in_cat = defaultdict(list), defaultdict(Counter), defaultdict(list)
    for r in recs:
        t = next(k for k, v in types.items() if r["cat"] in v)
        if not r["start"] or not FIRST <= r["start"] <= LAST:
            continue
        in_cat[t].append(r)
        n = re.sub(r"[^A-Z0-9]", "", r["name"])
        drop = ("no real street address" if not re.fullmatch(r"\d+", r["number"]) or not r["street"] or "ON FILE" in r["street"] or "BOX" in r["street"].split()
                else "not in Sacramento" if not r["city"].startswith("SAC")
                else "no trade word in the name" if not re.search(WORDS[t], r["name"])
                else "teaches something else" if t == "tutoring" and re.search(NOT_TUTORING, r["name"])
                else "name contains the owner's last name" if has_owner_name(r["name"], r["owner"])
                else "looks like a person's name" if looks_like_person(r["name"], WORDS[t])
                else "salon suite or several salons at one number" if t in ("salon_barber", "spa") and (re.search(SUITES, r["name"]) or re.search(r"SUITES|ROOM|CHAIR|BOOTH", r["unit"]) or crowd(r))
                else "same name registered there earlier" if any(x is not r and x["start"] and (x["start"], x["account"]) < (r["start"], r["account"]) and re.sub(r"[^A-Z0-9]", "", x["name"]) == n for x in at[r["number"], r["street"]])
                else None)
        if drop:
            why[t][drop] += 1
        else:
            pools[t].append(r)
    for r in recs:
        r.pop("owner")

    asks = {(int(r["number"]), int(r["number"]), r["street"]) for v in pools.values() for r in v}
    pts, adate, _ = address_points(asks)
    zones, zurl, zdate = arc("Zoning", "BASE_ZONE,ZONE")
    rings = [[Polygon(x) for x in (f.get("geometry") or {}).get("rings", []) if len(x) > 3] for f in zones]
    tree = STRtree([shape({"type": "MultiPolygon", "coordinates": [[list(p.exterior.coords)] for p in g]}) if g else Point() for g in rings])

    def zone_at(lon, lat):
        q = Point(lon, lat)
        hit = {((zones[i]["attributes"].get("BASE_ZONE") or "").strip(), (zones[i]["attributes"].get("ZONE") or "").strip())
               for i in tree.query(q.buffer(1e-7)) if sum(p.contains(q) for p in rings[i]) % 2}
        return next(iter(hit)) if len(hit) == 1 else (None, None)

    for t, v in pools.items():
        keep = []
        for r in v:
            n = int(r["number"])
            hit = find([(n, n, r["street"])], None, pts)
            if not hit:
                why[t]["address not among the City's address points"] += 1
                continue
            lon, lat = hit[0]
            base, zone = zone_at(lon, lat)
            if not base:
                why[t]["no single City zone there"] += 1
            elif re.match(r"R-?(\d|E)|RMX?$", base) and not base.startswith("RMX"):
                why[t]["housing zone"] += 1
            else:
                keep.append({**r, "lon": round(lon, 6), "lat": round(lat, 6), "zone": zone})
        pools[t] = sorted(keep, key=lambda r: hashlib.sha1(r["account"].encode()).hexdigest())

    # The blind draw: nothing about closing has been requested from the City up to this line.
    drawn = {t: random.Random(f"{SEED}-{t}").sample(pools[t], min(n, len(pools[t]))) for t, n in DRAW.items()}

    feats, _, _ = arc(REGISTER, ",".join(["Account_Number", *OUTCOME]), geometry=False, where=where, lid=0)
    end = {str(f["attributes"]["Account_Number"]): f["attributes"] for f in feats}

    def share(v):
        """Measured: share with a close date inside three years of the start date."""
        c = [day(end[r["account"]]["Business_Close_Date"]) for r in v]
        return round(sum(bool(x and x <= three_years(r["start"])) for x, r in zip(c, v)) / len(v), 3) if v else None

    def lapsed(v):
        """Same, also counting licences that ran out inside three years and are not Active."""
        k = 0
        for r in v:
            e = end[r["account"]]
            c, x = day(e["Business_Close_Date"]), day(e["Current_Expire_Date"])
            k += bool(c and c <= three_years(r["start"]) or not c and text(e["Current_License_Status"]) != "ACTIVE" and x and x <= three_years(r["start"]))
        return round(k / len(v), 3) if v else None

    places = []
    for t, v in drawn.items():
        for i, r in enumerate(v, 1):
            e = end[r["account"]]
            places.append({"id": hashlib.sha1(r["account"].encode()).hexdigest()[:12], "type": t, "draw": i, "name": r["name"], "address": f"{r['number']} {r['street']}",
                           "unit": r["unit"] or None, "zip": r["zip"], "lat": r["lat"], "lon": r["lon"], "zone": r["zone"], "start": r["start"],
                           "earlier_same_trade_at_address": sorted(x["start"] for x in at[r["number"], r["street"]] if x["cat"] == r["cat"] and x["start"] and x["start"] < r["start"] and x["unit"] == r["unit"]),
                           "register_outcome": {"status": e["Current_License_Status"], "close": day(e["Business_Close_Date"]), "expires": day(e["Current_Expire_Date"])}})
    out = {"seed": SEED, "window": [FIRST, LAST], "made": dt.date.today().isoformat(), "register_last_edit": edited, "register_url": url,
           "address_points_edited": adate, "zoning_edited": zdate, "zoning_url": zurl,
           "pools": {t: {"in_category": len(in_cat[t]), "in_category_closed_within_3y_share": share(in_cat[t]), "pool": len(pools[t]), "drawn": len(drawn[t]),
                         "closed_within_3y_share": share(pools[t]), "closed_or_lapsed_within_3y_share": lapsed(pools[t]), "dropped": dict(why[t])} for t in DRAW},
           "places": places}
    write_json("data/checks/openings_register.json", out, indent=1, separators=None)
    for t, p in out["pools"].items():
        log(t, p)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # an error's text can hold an address from a query, and these logs are public
        tb, lines = e.__traceback__, []
        while tb:
            lines.append(f"{pathlib.Path(tb.tb_frame.f_code.co_filename).name}:{tb.tb_lineno}")
            tb = tb.tb_next
        sys.exit(f"failed: {type(e).__name__} at {' > '.join(lines[-5:])}")
