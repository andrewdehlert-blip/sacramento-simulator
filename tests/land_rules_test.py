"""Known answers for scripts/site_rules.py. Run: python tests/land_rules_test.py (needs data/inputs)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
import site_rules as R

CC = "Central City"
box = lambda lon, lat, w, h: [[[lon + x * .3048 / R.KX, lat + y * .3048 / R.KY] for x, y in ((0, 0), (w, 0), (w, h), (0, h), (0, 0))]]
# (what, site, type, expected)
SITES = {
    "906 J St, C-3, a block from light rail": ("C-3", "C-3-SPD", "SPD", CC, -121.4935, 38.5806, 1600, "storefront"),
    "K and 8th, C-2 next to a platform": ("C-2", "C-2-SPD", "SPD", CC, -121.4949, 38.5808, 5000, "land"),
    "far east, C-4, no district": ("C-4", "C-4", None, None, -121.4000, 38.5300, 20000, "land"),
    "South Natomas, HC, no district": ("HC", "HC", None, None, -121.5200, 38.6050, 20000, "land"),
    "Midtown, R-1B": ("R-1B", "R-1B-SPD", "SPD", CC, -121.4720, 38.5760, 3200, "land"),
    "Midtown, RO": ("RO", "RO-SPD", "SPD", CC, -121.4850, 38.5820, 3200, "land"),
    "no zone": (None, None, None, None, None, None, None, "storefront"),
    "zone not read": ("MIP", "MIP", None, None, -121.4000, 38.5300, 20000, "land"),
    "Northgate, C-2": ("C-2", "C-2-SPD", "SPD", "Northgate Boulevard", -121.4790, 38.6200, 20000, "land"),
    "Broadway-Stockton, C-2": ("C-2", "C-2-SPD", "SPD", "Broadway/Stockton", -121.4550, 38.5400, 20000, "land"),
    "Midtown, RMX, large coffee space": ("RMX", "RMX-SPD", "SPD", CC, -121.4850, 38.5700, 9000, "storefront"),
    "Midtown, OB": ("OB", "OB-SPD", "SPD", CC, -121.4950, 38.5880, 5000, "land"),
}
KNOWN = [
    ("906 J St, C-3, a block from light rail", dict(luxury_coffee="yes", drive_up_coffee="no", car_wash="no", childcare="limited", laundromat="limited", gym="yes")),
    ("K and 8th, C-2 next to a platform", dict(drive_up_coffee="no", car_wash="no", laundromat="yes", childcare="yes")),
    ("South Natomas, HC, no district", dict(drive_up_coffee="yes", car_wash="yes", gym="no", laundromat="no", convenience_store="limited")),
    ("Midtown, R-1B", dict(childcare="permit", budget_coffee="no", drive_up_coffee="no")),
    ("Midtown, RO", dict(childcare="yes", luxury_coffee="no", salon_barber="no")),
    ("no zone", dict.fromkeys(R.TYPES, "unknown")),
    ("zone not read", dict.fromkeys(R.TYPES, "unknown")),
    ("Northgate, C-2", dict(drive_up_coffee="no", car_wash="no", gym="yes")),
    ("Broadway-Stockton, C-2", dict(car_wash="no", convenience_store="yes")),
    ("Midtown, RMX, large coffee space", dict(luxury_coffee="permit", car_wash="no", tutoring="yes")),
    ("Midtown, OB", dict(luxury_coffee="limited", childcare="yes", drive_up_coffee="no")),
]
bad = n = 0


def check(what, got, want):
    global bad, n
    n += 1
    if got != want:
        bad += 1
        print("WRONG", what, "got", got, "expected", want)


for site, want in KNOWN:
    a = R.allowed(*SITES[site])
    check(site + ": all eleven types, each with s, why and url", all(set(a[t]) == {"s", "why", "url"} and a[t]["why"] and a[t]["url"].startswith("https://") for t in R.TYPES), True)
    for t, s in want.items():
        check(f"{site}: {t}", a[t]["s"], s)
# A C-4 car wash: by right over 1/2 mile from light rail, permit from 1/4 to 1/2, not allowed closer.
rail = R.ground()["rail"]
i = next(k for k, name in enumerate(rail[1]) if name.startswith("Watt/Manlove"))
x, y = rail[0][i] / (R.KX, R.KY)
step = -1 / R.KY  # one meter south, away from the tracks
for m, want in ((150, "no"), (QM := R.QUARTER, "unknown"), (600, "permit"), (1500, None)):
    lat = y + m * step
    d = R.to_rail(x, lat)[0]
    want = want or ("yes" if d > R.HALF + R.SLACK else "permit")
    check(f"C-4 car wash {d:.0f} m from a platform", R.allowed("C-4", "C-4", None, None, x, lat, 20000, "land")["car_wash"]["s"], want)
for what, lon, lat, want in (("State Capitol", -121.4934, 38.5766, True), ("McKinley Park, east of Alhambra", -121.4590, 38.5750, False), ("Land Park zoo, south of Broadway", -121.5040, 38.5400, False), ("Railyards", -121.5000, 38.5900, True), ("South Natomas", -121.5000, 38.6100, False)):
    check("Central City: " + what, R.central_city(lon, lat), want)
check("lane fits a 100 by 100 ft lot", R.lane_fits(box(-121.49, 38.57, 100, 100), 10000), True)
check("lane fits a 40 by 80 ft lot", R.lane_fits(box(-121.49, 38.57, 40, 80), 3200), False)
check("lane fits a 20 by 300 ft strip", R.lane_fits(box(-121.49, 38.57, 20, 300), 6000), False)
check("a small HC lot has no room for the lane", R.allowed("HC", "HC", None, None, -121.52, 38.605, 3200, "land", box(-121.52, 38.605, 40, 80))["drive_up_coffee"]["s"], "no")
print(f"{n - bad} of {n} checks passed")
sys.exit(bad > 0)
