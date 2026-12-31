"""Weekly look at the city's business register for the eleven business types.

Only these fields are read: description, start, close and expiry dates, licence
status, street name and ZIP code. Owners' names, phone numbers, mailing
addresses, business names and street numbers are never requested, so they can't
be saved or logged. Each account number is kept only as a short one-way hash, so
next week's run can tell which records are new.
Output: data/checks/businesses-DATE.json and data/checks/business-descriptions.json
"""
import datetime as dt
import hashlib
import json
import pathlib
import sys
import time
from collections import Counter

import requests

AGENT = "sacramento-simulator (GitHub Actions; +https://github.com/andrewdehlert-blip/sacramento-simulator)"
LAYER = ("https://services5.arcgis.com/54falWtcpty3V47Z/arcgis/rest/services/"
         "account_data_with_header_NEW/FeatureServer/0")
FIELDS = ["Account_Number", "Business_Description", "Business_Start_Date", "Business_Close_Date",
          "Current_Expire_Date", "Current_License_Status", "Location_Street_Name",
          "Location_Street_Type", "Location_Zip_code"]
OUT = pathlib.Path("data/checks")
S = requests.Session()
S.headers["User-Agent"] = AGENT


def day(ms):
    return dt.datetime.fromtimestamp(ms / 1000, dt.timezone.utc).date().isoformat() if ms else None


def main():
    types = {k: v for k, v in json.load(open("data/business_types.json")).items() if not k.startswith("_")}
    info = S.get(LAYER, params={"f": "json"}, timeout=60).json()
    edited = day((info.get("editingInfo") or {}).get("lastEditDate"))
    rows, start = [], 0
    while True:
        r = S.get(LAYER + "/query", params={"where": "1=1", "outFields": ",".join(FIELDS),
                                            "orderByFields": "OBJECTID", "resultOffset": start,
                                            "resultRecordCount": 2000, "f": "json"}, timeout=120).json()
        feats = r.get("features", [])
        rows += [f["attributes"] for f in feats]
        if not feats or not r.get("exceededTransferLimit"):
            break
        start += len(feats)
        time.sleep(1)
    print("rows", len(rows), "edited", edited, flush=True)
    desc = Counter((a.get("Business_Description") or "").strip().upper() for a in rows)
    kept = []
    for a in rows:
        d = (a.get("Business_Description") or "").lower()
        t = [k for k, words in types.items() if any(w in d for w in words)]
        if not t:
            continue
        kept.append({
            "id": hashlib.sha1(str(a.get("Account_Number")).encode()).hexdigest()[:12],
            "types": t,
            "description": (a.get("Business_Description") or "").strip().upper(),
            "start": day(a.get("Business_Start_Date")),
            "close": day(a.get("Business_Close_Date")),
            "expires": day(a.get("Current_Expire_Date")),
            "status": a.get("Current_License_Status"),
            "street": " ".join(x for x in [a.get("Location_Street_Name"), a.get("Location_Street_Type")] if x),
            "zip": (a.get("Location_Zip_code") or "")[:5],
        })
    OUT.mkdir(parents=True, exist_ok=True)
    today = dt.date.today().isoformat()
    (OUT / f"businesses-{today}.json").write_text(json.dumps(
        {"register_last_edit": edited, "checked": today, "register_rows": len(rows), "records": kept}, indent=0))
    # Descriptions shared by at least 3 records, so one-off free text is not kept.
    (OUT / "business-descriptions.json").write_text(json.dumps(
        {"checked": today, "counts": {k: n for k, n in desc.most_common() if n >= 3}}, indent=0))
    print("kept", len(kept), Counter(t for k in kept for t in k["types"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
