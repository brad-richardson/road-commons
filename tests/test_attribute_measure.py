"""Km of road with an attribute, each road once: the rules of areas/attribute_measure.py on small roads."""
import importlib.util, pathlib, sys
import pytest

np = pytest.importorskip("numpy"); pytest.importorskip("numba"); pytest.importorskip("shapely"); pytest.importorskip("duckdb")
ROOT = pathlib.Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def M():
    """The module by its path: it has neighbours in several folders whose names other tests use too."""
    before, path = dict(sys.modules), list(sys.path)
    for n in ("attributes", "coverage", "geo", "lines", "match"): sys.modules.pop(n, None)
    spec = importlib.util.spec_from_file_location("attribute_measure", ROOT / "areas/attribute_measure.py"); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    yield m
    for n in ("attributes", "coverage", "geo", "lines", "match"):
        sys.modules.pop(n, None)
        if n in before: sys.modules[n] = before[n]
    sys.path[:] = path


LAT = 45.0
EAST, NORTH = 1 / (111320 * np.cos(np.radians(LAT))), 1 / 111195
REAL, FILLED, APART, HELD, CLASS = range(5)


def km(M, *rows):
    """The share of each row that counts. A row: (points in metres, source, order of its attribute, {ramp, sense, pairs, wide, name, ref})."""
    c = np.array([(5 + x * EAST, LAT + y * NORTH) for r in rows for x, y in r[0]]); off = np.cumsum([0, *(len(r[0]) for r in rows)]); more = lambda k, d, t: np.array([(r[3] if len(r) > 3 else {}).get(k, d) for r in rows], t)
    X, Y, U, V, m, K, _ = M.walk(c, off, 50.0); P, Q = M.pieces(c, off, np.arange(len(rows), dtype=np.int32), 1000.0)
    w = M.once(X, Y, U, V, K, P, Q, np.array([r[1] for r in rows], np.int16), np.array([[r[2]] for r in rows], np.int8), more("ramp", False, bool), more("sense", 0, np.int8), more("pairs", True, bool), more("wide", False, bool),
               more("name", 0, np.uint64), more("ref", 0, np.uint64), M.REACH, M.REACH_WIDE, M.FAR, M.ON_TOP, M.ANGLE)
    return [round(float(np.average(w[K == i, 0, 0], weights=m[K == i])), 2) for i in range(len(rows))]


ROAD = [(0, 0), (1000, 0)]
beside = lambda away, back=False: [(1000, away), (0, away)] if back else [(0, away), (1000, away)]


def test_a_second_source_counts_only_its_own_roads(M):
    assert km(M, (ROAD, 0, REAL), (beside(20), 1, REAL)) == [1, 0]
    assert km(M, (ROAD, 0, REAL), (beside(35), 1, REAL)) == [1, 1]
    assert km(M, (ROAD, 0, REAL), (beside(35), 1, REAL, {"wide": True})) == [1, 0]
    assert km(M, ([(0, 0), (500, 0)], 0, REAL), (beside(10), 1, REAL)) == [1, 0.5]
    assert km(M, (ROAD, 0, REAL), ([(500, -500), (500, 500)], 1, REAL)) == [1, 1]  # a crossing road


def test_a_real_value_goes_before_a_filled_in_one_of_any_source(M):
    assert km(M, (ROAD, 0, FILLED), (ROAD, 1, REAL)) == [0, 1]
    assert km(M, (ROAD, 0, FILLED), (ROAD, 1, FILLED)) == [1, 0]


def test_share_alike_and_held_count_beyond_the_open_real_values_only(M):
    assert km(M, (ROAD, 0, REAL), (ROAD, 1, HELD), (ROAD, 2, APART)) == [1, 0, 0]
    assert km(M, (ROAD, 0, FILLED), (ROAD, 1, HELD), (ROAD, 2, APART)) == [1, 1, 1]


def test_a_width_class_counts_where_no_open_source_has_the_width_itself(M):
    assert (M.OPEN_REAL, M.OPEN_CLASS) == (REAL, CLASS)
    assert km(M, (ROAD, 0, CLASS), (ROAD, 1, REAL)) == [0, 1]
    assert km(M, (ROAD, 0, CLASS), (ROAD, 1, CLASS)) == [1, 0]


def test_a_width_class_is_told_apart_from_a_measured_width(M, tmp_path):
    con = M.duckdb.connect(); con.execute("install spatial; load spatial; set geometry_always_xy=true"); f = str(tmp_path / "XX.parquet")
    con.execute(f"""copy (select 'XX' area, 1000.0 length_m, []::varchar[] flags, w::double carriageway_width_m, w carriageway_width_original, 1::smallint lanes, '1' lanes_original, x::json extra, ST_GeomFromText('LINESTRING (5 45, 5.01 45)') geometry
        from (values (7, '{{"width_class": "over 7 m"}}'), (null, '{{"width_class": "3.5 to 7 m", "width_from_m": 3.5, "width_to_m": 7}}'), (null, '{{"width_class": "unknown"}}'), (null, null)) t(w, x)) to '{f}' (format parquet)""")
    assert [r[0] for r in con.execute(f"select width from ({M.select(con, 'x', 'road_attributes', [f])})").fetchall()] == [1, 3, 0, 0]
    con.execute(f"copy (select * exclude (carriageway_width_m, carriageway_width_original, lanes, lanes_original), 50 speed_limit from '{f}') to '{tmp_path}/b.parquet' (format parquet)")
    assert sorted(r[0] for r in con.execute(f"select width from ({M.select(con, 'x', 'speed_limits', [f'{tmp_path}/b.parquet'])})").fetchall()) == [3, 3]


def test_a_road_drawn_twice_by_one_source_counts_once(M):
    assert km(M, (ROAD, 0, REAL), (beside(0, True), 0, REAL)) == [0.5, 0.5]
    assert km(M, (ROAD, 0, REAL), (ROAD, 0, FILLED)) == [1, 0]
    assert km(M, (ROAD, 0, REAL), ([(1000, 0), (2000, 0)], 0, REAL)) == [1, 1]  # one after the other


def test_the_two_sides_of_a_divided_road_are_one_road(M):
    one, other = {"sense": 1}, {"sense": 1, "name": 0}
    assert km(M, (ROAD, 0, REAL, one), (beside(25, True), 0, REAL, other)) == [0.5, 0.5]
    assert km(M, (ROAD, 0, REAL, one), (beside(25), 0, REAL, {"sense": -1})) == [0.5, 0.5]
    assert km(M, (ROAD, 0, REAL, one), (beside(25), 0, REAL, other)) == [1, 1]  # both the same way
    assert km(M, (ROAD, 0, REAL, {"sense": 1, "name": 7}), (beside(25, True), 0, REAL, {"sense": 1, "name": 8})) == [1, 1]  # two streets
    assert km(M, (ROAD, 0, REAL, one | {"pairs": False}), (beside(25, True), 0, REAL, other | {"pairs": False})) == [1, 1]  # the source marks the other side itself
    assert km(M, (ROAD, 0, REAL, {"sense": 3, "name": 7}), (beside(25), 0, REAL, {"sense": 3, "name": 7})) == [0.5, 0.5]
    assert km(M, (ROAD, 0, REAL, {"sense": 3}), (beside(25), 0, REAL, {"sense": 3})) == [1, 1]  # nothing says that they are one road


def test_ramps_and_roads_do_not_take_from_each_other(M):
    assert km(M, (ROAD, 0, REAL), (beside(10), 1, REAL, {"ramp": True})) == [1, 1]


def test_a_table_that_no_release_has_does_not_count(M):
    con = M.duckdb.connect(); there = lambda area: con.execute(f"select count(*) from (select '{area}' area) where true{M.lines.stays('us_fhwa_hpms_2025_attributes', 'road_attributes')}").fetchone()[0]
    assert (there("US-PR"), there("US-TX")) == (0, 1)  # Puerto Rico's lines are OpenStreetMap's


def test_the_columns_are_those_of_the_map(M):
    """coverage_map/attributes.py has the rules; OF_ROAD comes with the branch that draws road_attributes on the map."""
    if hasattr(M.A, "OF_ROAD"): assert M.OF_ROAD is M.A.OF_ROAD
    assert set(M.THEMES) <= set(M.A.ATTRIBUTES)


def test_a_table_without_lines_takes_only_what_it_has_itself(M, tmp_path):
    """Lanes of a federal road are in the table of sections already; its width is not."""
    duckdb = pytest.importorskip("duckdb"); con = duckdb.connect(); con.execute("install spatial; load spatial"); f = str(tmp_path / "XX.parquet")
    con.execute(f"""copy (select 'XX' area, 1000.0 length_source_m, 1000.0 length_m, ref road_ref, 2 lanes, '2' lanes_original, 7.0 carriageway_width_m, []::varchar[] flags, ST_GeomFromText('LINESTRING (5 45, 5.01 45)') as geometry from (values ('B 1'), ('St 1')) t(ref)) to '{f}'""")
    got = lambda taken: sorted(con.execute(f"select lanes, width from ({M.select(con, 'x', 'road_attributes', [f], taken)})").fetchall())
    assert got(()) == [(1, 1), (1, 1)]
    assert got([M.NO_LINES["de_bast_svz_2021"]]) == [(0, 1), (1, 1)]


def test_what_a_left_out_table_of_attributes_has_does_not_come_back_from_the_other_table(M, tmp_path, monkeypatch):
    """Johns Creek's limits are on the page and its attributes are not: its lanes counted all the same."""
    monkeypatch.setattr(M.lines, "DATA", tmp_path)
    for s in ("us_johns_creek_streets", "us_wood_county_wi_roads"): (tmp_path / s / "speed_limits").mkdir(parents=True); (tmp_path / s / "source.json").write_text("{}"); (tmp_path / s / "speed_limits/US-GA.parquet").touch()
    assert not (tmp_path / "us_johns_creek_streets_attributes").exists() and "us_johns_creek_streets_attributes" in M.lines.catalogue()
    assert list(M.sources()) == ["us_wood_county_wi_roads"]  # this one has no table of attributes at all


def test_farm_ways_and_paths_are_not_roads(M, tmp_path):
    """Germany's landscape model has as many km of farm ways as of roads; a road without a class still counts."""
    duckdb = pytest.importorskip("duckdb"); con = duckdb.connect(); con.execute("install spatial; load spatial"); f = str(tmp_path / "XX.parquet")
    con.execute(f"""copy (select 'XX' area, 1000.0 length_m, c::varchar functional_class, 'gravel' surface, 'gravel' surface_original, []::varchar[] flags, ST_GeomFromText('LINESTRING (5 45, 5.01 45)') as geometry
        from (values ('gemeindestrasse'), ('farm_or_forest_way'), ('walking_and_cycling'), (null)) t(c)) to '{f}'""")
    assert con.execute(f"select count(*) from ({M.select(con, 'x', 'road_attributes', [f])})").fetchone()[0] == 2


def test_a_section_drawn_as_a_point_counts_once_in_a_large_country(M, tmp_path, monkeypatch):
    """Germany's counts are points; since the country is measured in strips from west to east, those of the eastern strips were counted twice."""
    duckdb = pytest.importorskip("duckdb"); con = duckdb.connect(); con.execute("install spatial; load spatial; set geometry_always_xy=true"); f = str(tmp_path / "XX.parquet")
    con.execute(f"""copy (select 'XX' area, 1000.0 length_source_m, 1000.0 length_m, 'A 1' road_ref, 2 lanes, '2' lanes_original, []::varchar[] flags, ST_Point(5 + i / 10, 45) as geometry from range(10) t(i)) to '{f}'""")
    monkeypatch.setattr(M.lines, "files", lambda s, t: [f]); monkeypatch.setattr(M, "ROWS_AT_ONCE", 3)
    assert [(r["theme"], r["km"]) for r in M.measure(con, "XX", {"x": (["road_attributes"], "open")})] == [("lanes", 10)]


def test_sections_without_a_line_count_once_for_limits_and_traffic(M, tmp_path, monkeypatch):
    """Japan's road census gives lanes and width in `extra` of both tables: its 196,000 km stood in COVERAGE.md as 392,000."""
    con = M.duckdb.connect(); con.execute("install spatial; load spatial; set geometry_always_xy=true")
    for t, n in (("speed_limits", 9), ("traffic", 10)):
        con.execute(f"""copy (select 'XX' area, 1000.0 length_source_m, null::double length_m, []::varchar[] flags, ('{{"lanes": ' || (1 + i % 4) || '}}')::json extra from range({n}) t(i)) to '{tmp_path}/{t}.parquet' (format parquet)""")
    monkeypatch.setattr(M.lines, "files", lambda s, t: [f"{tmp_path}/{t}.parquet"]); monkeypatch.setattr(M, "unit", lambda area: "XX")
    assert [(r["theme"], r["km"]) for r in M.measure(con, "XX", {"x": (["speed_limits", "traffic"], "open")})] == [("lanes", 10)]
    monkeypatch.setattr(M, "DRAWN_COARSELY", {"x": ("XX",)}); assert M.measure(con, "XX", {"x": (["speed_limits", "traffic"], "open")}) == []


def test_the_table_agrees_with_its_file():
    """COVERAGE.md is made from areas/attributes.csv and nobody edits it by hand."""
    sys.path.insert(0, str(ROOT / "areas"))
    spec = importlib.util.spec_from_file_location("areas_coverage", ROOT / "areas/coverage.py"); c = importlib.util.module_from_spec(spec); spec.loader.exec_module(c); sys.path.remove(str(ROOT / "areas"))
    led, totals = c.load("attributes.csv"); known = {r["country"] for r in totals}
    assert {r["country"] for r in led} <= known and {r["theme"] for r in led} == set(c.ATTRIBUTES) and {r["class"] for r in led} <= {"mixed", "default", "class", "ramp", "track"} and {r["source"] for r in led if r["class"] == "track"} <= {"cz_cuzk_zabaged_roads"}
    assert c.attribute_block() in (ROOT / "COVERAGE.md").read_text()
