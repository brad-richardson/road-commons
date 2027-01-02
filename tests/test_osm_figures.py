"""The comparison of our speed limits with those of OpenStreetMap: which column a point goes to, and the figures for the site."""
import json, pathlib, sys
import pytest

np = pytest.importorskip("numpy"); [pytest.importorskip(m) for m in ("numba", "shapely", "pyarrow", "duckdb", "pandas", "pmtiles")]
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "coverage_map"), str(ROOT / "website")]
import osm_comparison as S, osm_figures as F

U8 = lambda *v: np.array(v, np.uint8)


def test_each_point_has_one_place():
    kind, other = U8(1, 2, 1, 2, 0, 0, 0, 0, 0, 0), U8(0, 0, 0, 3, 0, 3, 5, 3, 4, 0); ahead = U8(50, 50, 0, 0, 50, 50, 50, 0, 0, 0)
    t = dict(zip(F.COLUMNS, F.classes(kind, other, ahead, ahead, np.zeros(10, np.int8)).T.astype(int).tolist()))
    assert t["both_posted"] == [1] + [0] * 9 and t["both_mixed"] == [0, 1] + [0] * 8
    assert t["ours_posted"] == [0, 0, 1] + [0] * 7 and t["ours_mixed"] == [0, 0, 0, 1] + [0] * 6
    assert t["theirs"] == [0, 0, 0, 0, 1, 1, 1, 0, 0, 0] and t["theirs_general"][5] == t["theirs_filled"][6] == 1
    assert t["general"] == [0] * 7 + [1, 0, 0] and t["filled"] == [0] * 8 + [1, 0]  # never as only ours


def test_value_to_compare():
    ahead, back, way = U8(50, 0, 50, 50, 50, 255, 255, 0), U8(50, 60, 70, 70, 70, 255, 80, 0), np.array([0, 0, 1, -1, 0, 0, 0, 0])
    assert F.compared(ahead, back, way).tolist() == [50, 60, 50, 70, 0, 0, 80, 0]


def test_of_two_equally_near_the_higher_value():
    P = np.array([[1000, 0, 1000, 5000], [1000, 0, 1000, 5000], [1300, 0, 1300, 5000]], np.uint32) + np.uint32(2**31); x, y = np.array([2**31 + 1010], np.uint32), np.array([2**31 + 2500], np.uint32)
    import geo; d = geo.pieces(np.array([[0, 0], [0, .01]]), np.array([0, 2]), np.array([1], np.uint16), 1e9)
    for turn in range(256):  # one of the directions fits a line to the north
        got = F.beside(x, y, np.array([turn], np.uint8), P, np.array([50, 80, 100]), np.array([25.0]), 20)
        if got[0] >= 0: assert got[0] == 1; break
    else: pytest.fail("no direction fits")


def test_figures_for_people():
    assert [S.rounded(v) for v in (1237154.4, 12393, 1733.2, 846.4, 0.2)] == [1240000, 12400, 1730, 846, 0]
    assert S.whole([1, 1, 1, 0]) == [34, 33, 33, 0] and sum(S.whole([2.29, 2.03, 10.8, 84.87])) == 100
    k = dict.fromkeys(F.COLUMNS, 0.0) | {"all": 1000.0, "both_posted": 100.0, "both_mixed": 100.0, "ours_mixed": 200.0, "theirs": 50.0, "theirs_general": 20.0, "general": 30.0, "filled": 40.0}
    e = S.entry(k, (180.0, 90.0, 135.0)); assert (e["both_km"], e["only_agency_km"], e["only_osm_km"], e["neither_km"], e["pct"], e["not_told_apart_pct"], e["same_pct"], e["within_10_pct"]) == (200, 200, 50, 550, [20, 20, 5, 55], 75, 50, 75)
    assert "same_pct" not in S.entry(k, (99.0, 90.0, 95.0))


def test_the_file():
    d = json.loads((ROOT / "website" / "osm_comparison.json").read_text(encoding="utf-8")); assert "OpenStreetMap contributors" in d["credit"] and d["license"] == "ODbL-1.0" and "world" in d["places"]
    for key, p in d["places"].items():
        for e in (p["all"], p["main"]):
            assert set(e) <= set(d["fields"]) and sum(e["pct"]) == 100 and e["roads_km"] <= d["places"]["world"]["all"]["roads_km"]
            four = sum(e[f"{n}_km"] for n in S.PARTS); assert abs(four - e["roads_km"]) <= 0.012 * e["roads_km"] + 3, key
            assert e["only_general_km"] + e["only_filled_km"] <= 1.01 * e["neither_km"] + 3 and e["osm_beside_general_km"] + e["osm_beside_filled_km"] <= 1.01 * e["only_osm_km"] + 3
