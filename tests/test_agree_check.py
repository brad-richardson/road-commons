"""The check of the pairs behind "where both have a speed limit": the draw, the rule, and the corrected shares."""
import collections, pathlib, sys
import pytest

np = pytest.importorskip("numpy"); [pytest.importorskip(m) for m in ("numba", "shapely", "pyarrow", "duckdb", "PIL")]
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "coverage_map"))
import agree_check as A, geo


def test_second_value_and_the_same_nearest_as_the_figures():
    rng = np.random.default_rng(1); P = (rng.integers(0, 40000, (300, 4)) + 2**31).astype(np.uint32); P[:, 2:] = P[:, :2] + rng.integers(0, 6000, (300, 2)).astype(np.uint32); value = rng.integers(3, 9, 300) * 10
    X, Y, D = (rng.integers(0, 40000, 400) + 2**31).astype(np.uint32), (rng.integers(0, 40000, 400) + 2**31).astype(np.uint32), rng.integers(0, 256, 400).astype(np.uint8)
    got, far = A.two(X, Y, D, P, value, 25.0, 30); old = geo.nearest(X, Y, D, P, value, np.full(400, 25.0), 30)
    assert ((got[:, 0] >= 0) == (old >= 0)).all() and (value[got[:, 0]] == value[old])[old >= 0].all() and (old >= 0).sum() > 30
    k = got[:, 1] >= 0; assert k.any() and (value[got[k, 0]] != value[got[k, 1]]).all() and (far[k, 0] <= far[k, 1]).all()


def test_places_for_large_and_small_countries():
    km = {"A": collections.Counter(same=900, near=0, far=100), "B": collections.Counter(same=90, near=10, far=0), "C": collections.Counter(same=5, near=5, far=5)}; first, n = A.parts(km, 100, 2)
    assert first == ["A", "B"] and set(n["same"]) == {"A", "B", ""} and set(n["near"]) == {"B", ""} and n["same"]["A"] > n["same"]["B"] > 10 and all(abs(sum(v.values()) - 100) <= 1 for v in n.values())


def test_names():
    assert A.same_name("Rue Neuve", "D 178", "x", "D178") is True
    assert A.same_name(None, None, "Main Street", "US 1") is None and A.same_name(None, "D915F", None, "D 919") is False


def place(others=(), m=2.0, own=((-200, 0, 200, 0),), hw=None, cls=5, road=((-150, 0), (-50, 0), (0, 0), (50, 0), (150, 0))):
    p = {"m": m, "class": cls, "turn": 0, "lines": [{"own": True, "source": 1, "is": {}, "pieces": [list(q) for q in own]}], "roads": [{"own": True, "class": cls, "xy": [list(q) for q in road]}, *({"own": False, "class": c, "xy": [[x, y] for x in (-150, -50, 0, 50, 150)]} for y, c in others)]}
    return p | ({"way_there": {"hw": hw, "name": None, "ref": None}} if hw else {})


def test_rule_only_where_it_is_safe():
    away = lambda y: ((-200, y, 200, y),)
    assert A.verdict_of(place()) == ("right", "alone on the road")
    assert A.verdict_of(place(hw="motorway_link")) == ("look", "ramp") and A.verdict_of(place(hw="motorway_link"), names=False)[0] == "right"
    assert A.verdict_of(place(others=[(9, 6)], m=3, own=away(3))) == ("look", "another road beside it")
    assert A.verdict_of(place(others=[(20, 0)], m=10, own=away(10), cls=0)) == ("right", "one side of a divided road")
    assert A.verdict_of(place(others=[(20, 3)], m=10, own=away(10), cls=0))[0] == "look"          # a main road beside a motorway
    assert A.verdict_of(place(m=20, own=away(20))) == ("look", "far from the line")
    assert A.verdict_of(place(m=1, own=((0, 1, 60, 1),), road=((0, 0), (-20, 45), (-50, 90), (-80, 140))))[0] == "look"  # leaves the road


def test_wrong_pairs_come_out_of_each_part():
    km = {("same", "A"): 800.0, ("near", "A"): 100.0, ("far", "A"): 100.0}; at = lambda s, r, w, u=0: [(s, "A", "right")] * r + [(s, "A", "wrong")] * w + [(s, "A", "unclear")] * u
    e = A.estimate(km, at("same", 100, 0) + at("near", 100, 0) + at("far", 50, 50), {s: (50, 0) for s in A.STRATA}, 200); r = e["left out"]
    assert r["same"][0] == pytest.approx(84.2, .001) and r["far"][0] == pytest.approx(5.3, .02) and r["far: wrong pairs"][0] == 50 and r["same"][1] <= 84.2 <= r["same"][2]
    e = A.estimate(km, at("same", 100, 0) + at("near", 100, 0) + at("far", 80, 0, 20), {s: (50, 0) for s in A.STRATA}, 200); assert e["as right"]["same"][0] == 80 and e["as wrong"]["same"][0] > e["left out"]["same"][0] == 80
    e = A.estimate(km, [(s, "A", "rule") for s in A.STRATA for _ in range(50)], {"same": (50, 5), "near": (50, 0), "far": (50, 0)}, 200); assert e["left out"]["same: wrong pairs"][0] == 10   # the rule's own mistakes count
