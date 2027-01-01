"""Checks on the car counts, the car test and the files the page reads. Run from the project folder: python tests/cars_test.py"""
import json
import pathlib
import subprocess
import sys

import numpy as np

sys.path.insert(0, "scripts")
import car_counts as cc  # noqa: E402

J = lambda p: json.loads(pathlib.Path(p).read_text())


def test_names():
    for a, b in (("24TH ST", "24th Street"), ("DEL PASO BL", "Del Paso Boulevard"), ("TILDEN WY", "Tilden Way"), ("MC KINLEY BL", "McKinley Boulevard"), ("BRDWAY", "Broadway"), ("N ST", "N Street"), ("NORTH 7TH ST", "North 7th Street"), ("HITHERWY", "Hither Way")):
        assert cc.key(a) == cc.key(b), (a, cc.key(a), cc.key(b))
    assert cc.cross(dict(STREETB="Btwn 18TH ST & 19TH ST", STREETC=None)) == (["18TH ST", "19TH ST"], False)
    assert cc.coord(dict(Longitude="38.56", Latitude="-121.4757")) == (-121.4757, 38.56)  # swapped
    assert cc.coord(dict(Longitude="38.34.23.84", Latitude="121.27.28.88")) is None
    assert cc.hour_of("1645/1745") == 16.75 and cc.hour_of("0.5") == 12


def test_car_check():
    c = J("data/car_check.json")
    i = {k: n for n, k in enumerate(c["columns"])}
    test = [p for p in c["places"] if p[i["test"]]]
    assert .25 < len(test) / len(c["places"]) < .36
    # the published figures can be worked out again from the published places
    x, y = (np.array([p[i[k]] for p in test], float) for k in ("after", "counted a day"))
    x = np.maximum(x, 1)
    r = np.corrcoef(np.argsort(np.argsort(x)), np.argsort(np.argsort(y)))[0, 1]
    m = J("data/site/meta.json")["checks"]["cars_against_city_counts"]
    assert set(m) >= {"streets", "rank_match", "share_of_counted_cars", "places_tested", "within_factor_2", "typical_error_times"}
    assert m["places_tested"] == len(test) and abs(m["rank_match"] - r) < .02 and abs(m["share_of_counted_cars"] - np.median(x / y)) < .02
    assert abs(m["within_factor_2"] - np.mean((x / y >= .5) & (x / y <= 2))) < .02
    for k in ("rows", "factors"):
        assert c[k]
    assert all(.3 < f["factor"] < 3 for f in c["factors"].values()), c["factors"]


def test_page_files():
    s, m = J("data/site/streets.json"), J("data/site/meta.json")
    assert len(s["columns"]) == 13 and {len(r) for r in s["streets"]} == {13}
    assert set(s) == {"columns", "names", "foot_index", "foot_shapes", "car_shapes", "streets"}
    assert all(r[7] >= 0 and r[9] >= 0 and 0 <= r[8] < len(s["car_shapes"]) and 0 <= r[4] < len(s["foot_shapes"]) for r in s["streets"])
    assert m["checks"]["simulated_people"] == m["checks"]["census_people"]
    assert all(len(J(f"data/site/people_{d}.json")["people"]) > 1900 for d in ("weekday", "saturday"))
    try:  # same layout as the version on the main branch before this change
        old = json.loads(subprocess.run(["git", "show", "58ccfe8:data/site/streets.json"], capture_output=True, check=True).stdout)
    except subprocess.CalledProcessError:
        return
    assert set(old) == set(s) and len(old["columns"]) == len(s["columns"])
    assert .95 < sum(r[1] <= 8 for r in s["streets"]) / sum(r[1] <= 8 for r in old["streets"]) < 1.05  # the map itself changes a little every week


def test_known_streets():
    """Streets the City counted must not be wildly off: a bad highway record once put 872 cars on 16th Street, and G Street had far too many."""
    s = J("data/site/streets.json")
    def middle(name, x0, x1, y0, y1):
        v = [r[7] for r in s["streets"] if s["names"][r[0]] == name and r[1] <= 7 and x0 < r[2][0] / 1e5 < x1 and y0 < r[2][1] / 1e5 < y1]
        return float(np.median(v))
    assert 8000 < middle("16th Street", -121.493, -121.480, 38.562, 38.588) < 27000
    assert 1000 < middle("G Street", -121.478, -121.465, 38.572, 38.582) < 9000
    assert sum(r[1] in (5, 6, 7) and r[7] > 12000 for r in s["streets"]) < 20


def test_foot_check():
    f = J("data/site/meta.json")["checks"]["foot_against_counts"]
    assert len(f["places"]) == len(J("data/counts/foot.json")["places"]) and 0 < f["share_of_counted"] < 3


def test_correction_leaves_walkers_alone():
    """The factors touch the car table only."""
    src = pathlib.Path("scripts/simulate.py").read_text()
    cut = src[src.index("by_piece = "):src.index("def foot_check")]
    assert 'FLOW[d]["car"] *= by_piece' in cut and '["foot"]' not in cut


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            f()
            print("passed", n)
