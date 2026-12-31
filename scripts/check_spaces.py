"""Weekly check of the spaces in data/research/spaces.csv.

For each listing page it records only plain facts: whether the site's robots.txt
allows the check, the HTTP answer, whether the page still shows the address,
the size and the rent we recorded, and words that suggest the space is gone.
No page text, photos or descriptions are saved. Output: data/checks/spaces-DATE.json
"""
import csv
import datetime as dt
import hashlib
import html
import json
import pathlib
import re
import sys
import time
import urllib.parse
import urllib.robotparser

import requests

AGENT = "sacramento-simulator (GitHub Actions; +https://github.com/andrewdehlert-blip/sacramento-simulator)"
SPACES = pathlib.Path("data/research/spaces.csv")
OUT = pathlib.Path("data/checks")
GONE_WORDS = ["leased", "sold", "under contract", "no longer available", "off market",
              "pending", "in escrow", "page not found", "404"]
S = requests.Session()
S.headers["User-Agent"] = AGENT


def text_of(page):
    page = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", page)
    page = re.sub(r"(?s)<[^>]+>", " ", page)
    return re.sub(r"\s+", " ", html.unescape(page)).strip()


def numbers(s):
    return [x.replace(",", "") for x in re.findall(r"\d[\d,]*\.?\d*", s or "")]


def has_number(text, value):
    """True if the page shows this number, with or without a thousands comma."""
    if not value or value == "unknown":
        return None
    try:
        v = float(value)
    except ValueError:
        return None
    forms = {f"{v:,.0f}", f"{v:.0f}"} if v >= 100 else {f"{v:.2f}", f"{v:g}"}
    return any(re.search(r"(?<![\d.,])" + re.escape(f) + r"(?![\d,])", text) for f in forms)


def address_found(text, address):
    m = re.match(r"\s*(\d+)[\d\-]*\s+(\w+)", address)
    if not m:
        return None
    num, word = m.groups()
    return bool(re.search(r"\b" + num + r"\b", text)) and word.lower() in text.lower()


robots = {}


def allowed(url):
    host = urllib.parse.urlparse(url)
    base = f"{host.scheme}://{host.netloc}"
    if base not in robots:
        rp = urllib.robotparser.RobotFileParser()
        try:
            r = S.get(base + "/robots.txt", timeout=30)
            rp.parse(r.text.splitlines() if r.status_code == 200 else [])
        except requests.RequestException:
            rp.parse([])
        robots[base] = rp
        time.sleep(2)
    return robots[base].can_fetch(AGENT, url)


def main():
    today = dt.date.today().isoformat()
    rows = list(csv.DictReader(SPACES.open()))
    out = []
    for r in rows:
        url = r["listing_url"]
        rec = {"id": r["id"], "url": url, "checked": today}
        if r.get("weekly_status") == "gone" or not url:
            rec["result"] = "skipped"
            out.append(rec)
            continue
        if not allowed(url):
            rec["result"] = "robots.txt does not allow automated checks"
            out.append(rec)
            continue
        try:
            resp = S.get(url, timeout=(20, 60), allow_redirects=True)
            rec["http"] = resp.status_code
            rec["final_url"] = resp.url
            t = text_of(resp.text) if resp.ok else ""
            rec["address_found"] = address_found(t, r["address"]) if t else False
            rec["size_found"] = has_number(t, r["size_sqft"]) if t else None
            rec["rent_found"] = has_number(t, r["rent_usd_per_sqft_month"]) if t else None
            low = t.lower()
            rec["gone_words"] = [w for w in GONE_WORDS if re.search(r"\b" + re.escape(w) + r"\b", low)]
            rec["text_sha1"] = hashlib.sha1(t.encode()).hexdigest() if t else None
            rec["result"] = "loaded" if resp.ok else f"HTTP {resp.status_code}"
        except requests.RequestException as e:
            rec["result"] = f"failed: {type(e).__name__}"
        out.append(rec)
        print(rec["id"], rec["result"], rec.get("address_found"), rec.get("size_found"),
              rec.get("rent_found"), rec.get("gone_words"), flush=True)
        time.sleep(3)
    OUT.mkdir(parents=True, exist_ok=True)
    p = OUT / f"spaces-{today}.json"
    p.write_text(json.dumps(out, indent=1))
    print("wrote", p, len(out), "rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
