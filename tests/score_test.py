"""python tests/score_test.py   Checks data/site/site_scores.json after scripts/score_sites.py has run."""
import json
import pathlib

D = json.loads(pathlib.Path("data/site/site_scores.json").read_text())
T, S, SHOPS = D["types"], D["sites"], D["shops"]
KEYS = "luxury_coffee budget_coffee drive_up_coffee gym convenience_store laundromat car_wash salon_barber spa childcare tutoring".split()
SET = json.loads(pathlib.Path("data/score_settings.json").read_text())
assert list(T) == KEYS and D["status"] == "not tested"
for k in KEYS:
    assert abs(sum(SET["parts"][k]) - 1) < 1e-9, k
    b = T[k]["budget"]  # nobody counted twice: what shops sell, what leaks and what is spent elsewhere add up to every household's budget
    assert abs(b["sold"] + b["leak"] + b["away"] - b["budget"]) < 1e-4 * b["budget"] + 5, (k, b)
    assert T[k]["check"]["correction"] > 0 and T[k]["check"]["budget_correction"] > 0
    assert T[k]["label"] and T[k]["customer_word"] and isinstance(T[k]["by_car"], bool) and isinstance(T[k]["may_miss_shops"], bool)
n = 0
for i, s in S.items():
    assert list(s) == KEYS, i
    for k, v in s.items():
        n += 1
        assert abs(sum(v["parts"].values()) - 1) < .003, (i, k, v["parts"])
        assert 0 <= v["sales"][0] <= v["sales"][1] <= v["sales"][2] + 1 and v["sales"][2] <= v["most_sales"] + 1, (i, k, v["sales"])
        assert 0 <= v["customers"][0] <= v["customers"][1] <= v["customers"][2]
        lost = [q for _, q in v["takes_from"]]
        assert lost == sorted(lost, reverse=True) and sum(lost) <= 1.001, (i, k, lost)
        for j in v["compete5"] + v["compete10"] + v["helpers"] + [j for j, _ in v["takes_from"]]:
            assert 0 <= j < len(SHOPS)
        assert not set(v["compete5"]) & set(v["compete10"])
size = pathlib.Path("data/site/site_scores.json").stat().st_size
assert size < 1.5e6, size
print("ok:", len(S), "sites,", n, "site and type pairs,", len(SHOPS), "named places,", f"{size / 1e6:.2f} MB")
