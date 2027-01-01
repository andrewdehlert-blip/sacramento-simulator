"""Score real shops that opened in 2022 or 2023, each without itself on the map. Rules: docs/ACCURACY.md.

python scripts/score_openings.py      reads data/checks/openings.json, writes data/checks/openings_sales.json
node scripts/check_openings.mjs       turns that into failures and compares them with what happened

The model and its settings are exactly the page's. Nothing here feeds back into the scores.
"""
import json
import os
import pathlib
import re
import sys

import numpy as np

PLACES = pathlib.Path("data/checks/openings.json")
os.environ["SCORE_PLACES"] = str(PLACES)
import score_sites as M  # noqa: E402  (reads the places named above)
from common import log, write_json  # noqa: E402

GROUP_OF = dict(luxury_coffee="coffee", budget_coffee="coffee", drive_up_coffee="coffee")
SELF_M, SPOT_M = 150, 40  # the same name this close is the shop itself; the same kind this close stands where it stood


def itself(k, s):
    """Rivals on the map that are this very shop, or one of its kind at the same spot."""
    out, words = [], lambda t: set(re.findall(r"[a-z0-9]{3,}", (t or "").lower())) - {"the", "and", "llc", "inc", "coffee", "roasters", "cafe", "sacramento", "center"}
    for j in np.flatnonzero(M.GROUP == GROUP_OF.get(s["type"], s["type"])):
        d = float(np.hypot(*(M.SXY[j] - M.QXY[k])))
        if d < SPOT_M or d < SELF_M and words(M.SHOPS[j]["name"]) & words(s["name"]):
            out.append(int(j))
    return out


def main():
    base, rows = M.PULL.copy(), {}
    for k, s in enumerate(M.SITES):
        own = itself(k, s)
        M.PULL = base.copy()
        M.PULL[own] = 0
        M.OWN = {t: M.PULL[:, i] >= .5 for i, t in enumerate(M.TYPES)}
        M._near.clear()
        u = M.run(M.SET)[0][s["type"]]
        tot = float(u["new"][k].sum())
        n, sales, top = M.customers_and_sales(s, s["type"], tot, u["typical"], M.SET)
        rows[s["id"]] = dict(customers=[round(x, 1) for x in n], sales=[round(x) for x in sales], most_sales=round(top),
                             core=bool(M.HOOD_CORE[len(M.SHOPS) + k]), taken_off=[M.SHOPS[j]["name"] or "unnamed" for j in own])
        log(s["id"], s["type"], rows[s["id"]]["sales"], "taken off the rivals:", rows[s["id"]]["taken_off"])
    write_json(pathlib.Path("data/checks/openings_sales.json"), rows)


if __name__ == "__main__":
    sys.exit(main())
