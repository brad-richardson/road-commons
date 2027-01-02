"""The two tests of coverage_map/osm_copies.py on made-up roads: a copy is found, a line drawn on its own is not."""
import pathlib, sys
import pytest

for m in ("numpy", "numba", "shapely", "pyarrow"): pytest.importorskip(m)
import numpy as np, shapely
sys.path.insert(0, str(pathlib.Path(__file__).parents[1] / "coverage_map"))
import geo, osm_copies as oc


def roads(n=40, seed=1, bend=0.15):
    r = np.random.default_rng(seed); at = r.uniform((8, 47), (8.5, 47.5), (n, 2)); way = r.uniform(0, 2 * np.pi, n)
    turn = way[:, None] + np.cumsum(r.normal(0, bend, (n, 12)), 1); step = 0.0012 * np.stack([np.cos(turn), np.sin(turn)], 2)
    return [np.round(a + np.cumsum(s, 0), 7) for a, s in zip(at, step)]


def near(lines):
    c = np.concatenate(lines); off = np.r_[0, np.cumsum([len(a) for a in lines])].astype(np.int64); x, y, d, *_ = geo.walk(c, off, 50.0, 12.0)
    k = (x.astype(np.int64) >> oc.CELL) * 2**32 + (y.astype(np.int64) >> oc.CELL); o = np.argsort(k, kind="stable"); cells, first = np.unique(k[o], return_index=True)
    return x[o].astype(float), y[o].astype(float), d[o], cells, np.r_[first, len(k)].astype(np.int64)


def equal(g, lines):
    k = np.unique(oc.key7(np.concatenate(lines))); c = shapely.get_coordinates(g); return oc.equal(k, c, oc.key7), oc.equal(oc.coarser(k), c, oc.key6)


def both(lines, osm):
    g = np.array([shapely.linestrings(a) for a in lines], dtype=object); return {**oc.row_points(g, near(osm)), **oc.row_vertices(g, *equal(g, osm))}


def test_a_copy_is_found_by_both_tests():
    osm = roads(); r = both(osm, osm)
    assert r["lines_7_pct"] == 100 and r["point_lines_3cm_pct"] == 100 and r["points"] > 400 and r["seven_decimals_equal_pct"] == 100


def test_a_line_of_its_own_is_not():
    osm = roads(); move = np.random.default_rng(2); r = both([a + move.normal(0, 1.5e-5, a.shape) for a in osm], osm)
    assert r["lines_6_pct"] == 0 and r["point_lines_10cm_pct"] == 0 and r["point_lines"] > 30


def test_a_copy_rounded_to_six_decimals_is_the_second_figure():
    osm = roads(); r = both([np.round(a, 6) for a in osm], osm); assert r["lines_7_pct"] < 20 and r["lines_6_pct"] == 100 and r["point_lines_10cm_pct"] == 100


def test_a_copy_with_other_vertices_is_found_by_the_points():
    osm = roads(); r = both([shapely.get_coordinates(shapely.segmentize(shapely.linestrings(a), 0.0005))[1:-1] for a in osm], osm); assert r["point_lines_3cm_pct"] == 100


def test_decimals():
    assert oc.decimals(np.array([[8.5, 47.25], [8.1234567, 47.0], [8.123456, 47.1], [8.123456789, 47.1]])).tolist() == [2, 7, 6, 9]


def test_the_sample_is_spread():
    r = np.random.default_rng(3); c = np.concatenate([r.normal(0, 0.001, (5000, 2)), r.uniform(-1, 1, (300, 2))]); k = oc.spread(c, 200, r)
    assert len(set(k)) == 200 and (np.abs(c[k]).max(1) > 0.01).mean() > 0.8


def test_a_copy_through_another_datum_shows_as_a_step():
    osm = roads(bend=0.4); r = both([a + (1.5e-5, 5e-6) for a in osm], osm); assert r["lines_6_pct"] == 0 and r["point_lines_3cm_pct"] < 20 and r["stepped_lines_3cm_pct"] == 100 and r["shift_pct"] > 80 and abs(float(r["shift_m"].split()[0]) - 1.13) < 0.05
    move = np.random.default_rng(2); assert (both([a + move.normal(0, 1.5e-5, a.shape) for a in osm], osm)["shift_pct"] or 0) < 10


def test_the_net_and_the_rounding_tell_who_copied():
    fine = [a + np.random.default_rng(7).uniform(-5e-8, 5e-8, a.shape) for a in roads()]; theirs = both(fine, [np.round(a, 7) for a in fine]); ours = both(roads(), roads())
    assert theirs["on_net_pct"] < 10 and theirs["on_net_equal_pct"] < 10 and ours["on_net_pct"] == 100
    r = both(fine, [np.round(a, 6) for a in fine]); assert r["match_cm"] > 1 and r["match_rounded_6_cm"] < 0.8


def test_a_line_written_with_7_decimals_is_found_even_after_a_step():
    osm = [shapely.linestrings(a) for a in roads()]; step = [shapely.linestrings(a + (1.23456789e-5, 7.654321e-6)) for a in roads()]; fine = [shapely.linestrings(a + np.random.default_rng(i).uniform(-5e-8, 5e-8, a.shape)) for i, a in enumerate(roads())]; six = [shapely.linestrings(np.round(a, 6) + 3.3e-6) for a in roads()]
    hit = oc.drawn_on_net(np.array(osm + step + fine + six, dtype=object))[0]; assert hit[:80].all() and not hit[80:].any()


def test_the_command_finds_a_copy_and_keeps_a_verdict_only_while_it_fits():
    import osm_check
    osm = roads(bend=0.4); at = near(osm); lines = lambda f: np.array([shapely.linestrings(f(a)) for a in osm], dtype=object); move = np.random.default_rng(2)
    own = lines(lambda a: a + move.normal(0, 1.5e-5, a.shape)); moved = lines(lambda a: a + (1.5e-5, 5e-6)); say = lambda *a: osm_check.judge(*a)[0]
    assert say(lines(lambda a: a), at)["finding"] == say(moved, at)["finding"] == "yes"
    assert say(own, at)["finding"] == "no" and say(own[:5], at)["finding"] == "too few"
    few = say(own, at, moved[:12], [1.0] * 12); assert few["finding"] == "yes" and few["of_them_on_road"] == 12 and few["of_them_on_road_km"] == 12  # the sample does not show the step, the lines written with 7 decimals do
    assert say(own, at, own[:12], [1.0] * 12)["finding"] == "no" and say(own, at, lines(lambda a: a)[:1], [155.0])["finding"] == "yes"
    old = {"verdict": "shared", "reason": "x", "on_road_pct": "4", "on_road_without_step_pct": "", "of_them_on_road_km": "0"}; new = {"finding": "yes", "on_road_pct": 5.0, "on_road_without_step_pct": "", "of_them_on_road_km": 0.0}
    assert [osm_check.keep(new | n, old)["verdict"] for n in ({}, {"on_road_pct": 40.0}, {"of_them_on_road_km": 80.0}, {"finding": "no"})] == ["shared", "", "", ""]
