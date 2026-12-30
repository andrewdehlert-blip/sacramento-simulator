import copy
import json
import math
import pathlib
import sys

import numpy as np
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_model as m  # noqa: E402
import location_fit as lf  # noqa: E402
import make_test_data  # noqa: E402

BLOCKS = {"cells.json", "presence.json", "flows.json", "demand.json", "outlets.json", "gaps.json", "spaces.json",
          "validation.json", "meta.json"}


@pytest.fixture(scope="session")
def clean(tmp_path_factory):
    p = tmp_path_factory.mktemp("clean")
    make_test_data.make(p)
    return p


@pytest.fixture(scope="session")
def d(clean):
    return m.load(clean)


@pytest.fixture(scope="session")
def site(d, tmp_path_factory):
    out = tmp_path_factory.mktemp("site")
    m.write(m.build(d), out)

    def no_nan(x):
        raise ValueError(x)
    return {p.name: json.loads(p.read_text(encoding="utf-8"), parse_constant=no_nan) for p in out.iterdir()}


@pytest.mark.parametrize("day", ["weekday", "weekend"])
def test_people_are_conserved(d, day):
    p = m.presence(d, m.count_outlets(d), day)
    n = d["n"]
    present = (p["home"] + p["work"] + p["visit"]).sum(1)
    away = (p["flow"][:n, n].sum() * p["curve"][n])
    came = p["flow"][n, :n] @ p["curve"][:n]
    # visits out of the area equal visits in, so only commuting changes the total
    assert np.allclose(present, d["pop"].sum() - away + came)
    for k in ("home", "work", "visit"):
        assert p[k].min() >= -1e-9
    assert p["curve"].max() <= 1 and p["curve"].min() >= 0


def test_work_curve_time_is_right():
    dep = np.zeros(24)
    dep[8] = 1
    c = m.at_work_curve(dep, 8)
    assert c.sum() == pytest.approx(8 + m.TRAVEL_H)  # work plus the trip home
    assert c[7] == 0 and c[12] == 1 and c[20] == 0
    dep = np.roll(dep, 14)  # leaves at 22: at work after midnight
    assert m.at_work_curve(dep, 8)[2] == 1


def test_downtown_swells_on_weekdays(d):
    p = m.presence(d, m.count_outlets(d), "weekday")
    busiest = np.argsort(-d["jobs"])[:20]
    total = p["home"] + p["work"] + p["visit"]
    assert total[12][busiest].sum() > 2 * total[3][busiest].sum()


def test_shared_formula_by_hand():
    # two cells 1 km apart, beta 1, one outlet in cell 0, demand 100 and 50
    a, b = math.exp(-.12), math.exp(-1)
    K = np.array([[a, b], [b, a]])
    unmet, new, draw = m.gap(np.array([100., 50.]), np.array([1., 0.]), K)
    assert unmet == pytest.approx([100 * .5 / (.5 + a), 50 * .5 / (.5 + b)])
    assert unmet == pytest.approx([36.05, 28.80], abs=.01)
    assert new[1] == pytest.approx(100 * b / (.5 + a + b) + 50 * a / (.5 + b + a))
    assert new[0] == pytest.approx(100 * a / (.5 + 2 * a) + 50 * b / (.5 + 2 * b))
    # everything goes to the outlet or elsewhere
    assert draw[0] + unmet.sum() == pytest.approx(150)


def test_distance():
    d = m.distances(np.array([38.58, 38.58]), np.array([-121.49, -121.48]))
    assert d[0, 0] == .12 and d[0, 1] == pytest.approx(.869, abs=.002)


def test_demand_is_moved_not_added(d):
    dem, info = m.demand(d, np.zeros(d["n"]), parts=True)
    for t, x in info.items():
        net = x["residents"].sum() - x["left_area"].sum() + x["from_outside"].sum()
        assert dem[t].sum() == pytest.approx(net, abs=.05 * d["n"] + 1)
        assert dem[t].min() >= 0


def test_spending_interpolates():
    e = {"spending": {"grocery": {"by_income": [[10, 100], [20, 300]]}}, "income": np.array([15., 5., 99., np.nan]),
         "households": np.array([1., 0, 0, 0]), "n": 4}
    v, unit = m.spend_per_household(e, "grocery")
    assert v == pytest.approx([200, 100, 300, 200]) and unit == "dollars_per_year"
    assert m.spend_per_household(e, "bike")[1] == "visits_per_year"


def test_rank_with_ties_and_weights():
    v = np.array([1., 2., 2., 9.])
    assert m.place_rank(v, np.array([1., 1., 1., 1.]), np.array([1, 3])) == pytest.approx([.5, .875])
    assert m.place_rank(v, np.array([1., 0., 0., 1.]), np.array([1])) == pytest.approx([.5])


def test_holdout_does_not_leak(d, clean):
    hidden = m.fold_of(d) == 0
    before, near = m.holdout_scores(d, ~hidden)
    e = copy.deepcopy(d)
    # move every hidden outlet elsewhere: nothing may change
    e["o_cell"][hidden] = 0
    after, near2 = m.holdout_scores(e, ~hidden)
    assert np.array_equal(near, near2)
    for t in m.KEYS:
        assert np.array_equal(before[t], after[t], equal_nan=True)


def test_size_of_national_spending_does_not_feed_the_score(d):
    # spending.json splits "meals out" by outlet counts, hidden ones included. That only
    # scales a type's demand everywhere, which must leave the score as it was.
    C = m.count_outlets(d)[m.KEYS.index("cafe")]
    K = np.exp(-d["dist"] / .6)
    D = m.demand(d, np.zeros(d["n"]))["cafe"]
    assert np.allclose(m.score(D, C, K)[0], m.score(D * 3.7, C, K)[0], equal_nan=True)


def test_own_trade_jobs_do_not_feed_the_score(d):
    # the staff of a hidden cafe must not raise the cafe demand at its place
    base = copy.deepcopy(d)
    base["pop"] = base["pop"] * 10  # so that the 90% cap on residents plays no part
    more = copy.deepcopy(base)
    k, j = m.SECTORS.index("CNS18"), int(np.argmax(d["jobs"]))
    old = more["sector"][j].sum()
    more["sector"][j, k] += 500
    more["flow"][:, j] *= (old + 500) / old
    none = np.zeros(d["n"])
    a, b = m.demand(base, none), m.demand(more, none)
    assert np.allclose(a["cafe"], b["cafe"], atol=.11)
    assert b["bank"][j] > a["bank"][j]  # they are customers of other trades


def test_fit_features_do_not_see_the_type_they_predict(d):
    e = {**d, "resident_workers": m._num(d["cells"], "resident_workers")}
    k = m.KEYS.index("cafe")
    moved = {**e, "o_cell": np.where(d["o_type"] == k, 0, d["o_cell"]), "sector": d["sector"].copy()}
    moved["sector"][:, m.SECTORS.index("CNS18")] += 300  # staff of the trade
    assert np.array_equal(lf.features(e, k), lf.features(moved, k))
    assert not np.array_equal(lf.features(e, 0), lf.features(moved, 0))


def test_fit_features_far_from_test_cells_do_not_see_them(d):
    # the shared model trains on other types, whose features count cafes nearby
    e = {**d, "resident_workers": m._num(d["cells"], "resident_workers"), "block": lf.blocks(d)}
    land = m.open_cells(d)
    test = lf.split_blocks(e, land, 5, 1) == 0
    train = lf.away_from(e, land & ~test, test)
    assert train.any() and d["dist"][np.ix_(train, test)].min() > lf.NEAR_KM
    gone = m.only(e, ~test[d["o_cell"]])
    for k in (0, 5):
        assert np.array_equal(lf.features(e, k)[train], lf.features(gone, k)[train])


def test_blocks_stay_whole(d):
    e = {**d, "block": lf.blocks(d)}
    fold = lf.split_blocks(e, np.ones(d["n"], bool), 5, 1)
    for b in np.unique(e["block"]):
        assert len(set(fold[e["block"] == b])) == 1


def test_logistic_finds_a_known_answer():
    rng = np.random.default_rng(0)
    X = rng.normal(size=(20000, 2))
    y = (rng.random(20000) < 1 / (1 + np.exp(-(-.5 + X @ [1.0, -2.0])))).astype(float)
    assert lf.logistic(X, y, np.ones(20000), 1e-6) == pytest.approx([-.5, 1, -2], abs=.08)


def test_schema(site, d):
    n = d["n"]
    assert set(site) == BLOCKS
    c = site["cells.json"]
    assert set(c) == {"ids", "lat", "lon", "in_area", "neighborhood", "pop", "jobs", "median_income", "commercial_share"}
    assert all(len(v) == n for v in c.values())
    p = site["presence.json"]
    assert set(p) == {"weekday", "weekend", "parts", "status", "weekend_status"}
    blocks = [p["weekday"], p["weekend"], *p["parts"]["weekday"].values()]
    assert set(p["parts"]["weekday"]) == {"home", "work", "visit"}
    assert all(len(b) == 24 and all(len(h) == n for h in b) for b in blocks)
    assert np.allclose(sum(np.array(x) for x in p["parts"]["weekday"].values()), p["weekday"], atol=.051)
    assert set(site["demand.json"]) == set(site["gaps.json"]) == set(site["meta.json"]["types"]) == set(m.KEYS)
    for t in m.KEYS:
        g = site["gaps.json"][t]
        assert len(site["demand.json"][t]) == n and set(g) == {"score", "unmet", "new_outlet", "fit"}
        assert all(len(v) == n for v in g.values())
        assert all(s is None or 0 <= s <= 100 for s in g["score"] + g["fit"])
        assert set(site["meta.json"]["types"][t]) == {"label", "beta_km", "status", "note", "demand_unit", "thin_data"}
        for s, z, a in zip(g["score"], c["commercial_share"], c["in_area"]):
            assert s is None or (z >= m.MIN_COMMERCIAL and a)
    assert any(s is not None for s in site["gaps.json"]["cafe"]["score"])
    for i, lat, lon, t, name in site["outlets.json"]:
        assert 0 <= i < n and t in m.TYPES


def test_page_can_recompute_from_the_files(site):
    """The page uses only data/site and the shared formula; it must get our numbers."""
    c = site["cells.json"]
    dist = m.distances(np.array(c["lat"]), np.array(c["lon"]))
    for k, t in enumerate(m.KEYS):
        C = np.zeros(len(c["ids"]))
        for o in site["outlets.json"]:
            C[o[0]] += o[3] == t
        unmet, new, _ = m.gap(np.array(site["demand.json"][t]), C, np.exp(-dist / site["meta.json"]["types"][t]["beta_km"]))
        assert np.allclose(unmet, site["gaps.json"][t]["unmet"], atol=.06)
        assert np.allclose(new, site["gaps.json"][t]["new_outlet"], atol=.06)


def test_flows(site, d):
    f = site["flows.json"]
    assert 0 < len(f["trips"]) <= 2500
    for i, j, people, purpose, profile in f["trips"]:
        assert 0 <= i < d["n"] and 0 <= j < d["n"] and people > 0
        assert purpose in ("commute_out", "commute_home", "visit") and profile in f["profiles"]
    for p in f["profiles"].values():
        assert len(p) == 24 and sum(p) == pytest.approx(1, abs=.001)


def test_spaces_only_get_allowed_types(site, d):
    assert len(site["spaces.json"]) == len(d["spaces"])
    for s in site["spaces.json"]:
        assert len(s["best"]) <= 5
        assert all(b["why"] for b in s["best"])
        assert s["zoning_checked"] is (s["allowed_types"] is not None)
        if s["zoning_checked"]:
            assert all(b["type"] in s["allowed_types"] for b in s["best"])
        else:  # suggestions only where the cell has commercial zoning
            z = site["cells.json"]["commercial_share"][s["cell_index"]]
            a = site["cells.json"]["in_area"][s["cell_index"]]
            assert bool(s["best"]) == (z >= m.MIN_COMMERCIAL and a)
        if s["kind"] == "vacant_lot":
            assert all("Check that the lot is still empty." in b["why"] for b in s["best"])
        if not site["validation.json"]["location_fit"]["beats_baseline"]:
            assert [b["score"] for b in s["best"]] == sorted((b["score"] for b in s["best"]), reverse=True)
    assert any(s["best"] for s in site["spaces.json"])


def test_unknown_zoning_gives_no_suggestion_without_commercial_land(d):
    e = {**d, "commercial": np.zeros(d["n"])}
    counts = m.count_outlets(d)
    dem, info = m.demand(d, np.zeros(d["n"]), parts=True)
    for s in m.match_spaces(e, m.all_scores(d, counts, dem), counts, info):
        assert s["zoning_checked"] or s["best"] == []


def test_thin_data_rule(d):
    counts = np.zeros((len(m.KEYS), d["n"]))
    e = {**d, "pop": np.full(d["n"], 200000 / d["n"])}  # 200,000 people: expect 26 pharmacies
    k = m.KEYS.index("pharmacy")
    counts[k, 0] = 12
    assert m.thin_data(e, counts)["pharmacy"] is True
    counts[k, 0] = 13
    assert m.thin_data(e, counts)["pharmacy"] is False
    e["pop"] = np.zeros(d["n"])
    counts[k, 0] = m.MIN_OUTLETS - 1
    assert m.thin_data(e, counts)["pharmacy"] is True


def test_register_businesses_are_reported_separately(d):
    half = [{**b, "source": "city_register" if i % 2 else "osm"} for i, b in enumerate(d["outlets"])]
    v = m.validate({**d, "outlets": half})
    alone = m.holdout(m.only(d, np.arange(len(half)) % 2 == 0))["overall"]
    assert f"{alone['auc']:.2f}" in v["limits"][1] and "OpenStreetMap alone" in v["limits"][1]
    assert v["overall"] == m.holdout(d)["overall"]
    assert not any("OpenStreetMap alone" in x for x in m.validate(d)["limits"])


def test_validation_and_meta(site):
    v = site["validation.json"]
    assert set(v) == {"method", "folds", "seed", "overall", "baseline", "by_type", "limits", "location_fit"}
    f = v["location_fit"]
    assert {"overall", "by_type", "baseline", "beats_baseline", "differences", "limits"} <= set(f)
    assert f["beats_baseline"] is (f["differences"][-1]["ci_low"] > 0)
    for r in [v["overall"], *v["by_type"].values()]:
        assert r["ci_low"] <= r["auc"] <= r["ci_high"] and r["n"] >= m.MIN_TEST
    assert set(site["meta.json"]) == {"generated", "area", "center", "types", "sources", "assumptions", "counts", "fixture"}
    assert site["meta.json"]["fixture"] is True
    assert all(a["status"] in ("measured", "estimated", "assumed") for a in site["meta.json"]["assumptions"])


def test_same_input_same_output(clean, site):
    again = m.build(m.load(clean))
    for name in BLOCKS:
        a, b = json.loads(json.dumps(again[name])), copy.deepcopy(site[name])
        if name == "meta.json":
            a.pop("generated"), b.pop("generated")
        assert a == b, name


def test_test_data_stays_out_of_data():
    with pytest.raises(SystemExit):
        make_test_data.make(ROOT / "data" / "clean")


def test_race_is_never_read():
    text = (ROOT / "scripts" / "build_model.py").read_text(encoding="utf-8").lower()
    for w in ("white", "black_", "hispanic", "asian", "b03002", "b02001"):
        assert w not in text
