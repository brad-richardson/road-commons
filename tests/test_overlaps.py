"""Do two tables on the same road say the same: areas/overlaps.py on small tables."""
import importlib.util, pathlib, sys
import pytest

np = pytest.importorskip("numpy"); pytest.importorskip("numba"); pytest.importorskip("shapely"); duckdb = pytest.importorskip("duckdb")
ROOT = pathlib.Path(__file__).resolve().parent.parent
NAMES = ("attribute_measure", "attributes", "coverage", "geo", "lines", "match")
LAT = 45.0
EAST, NORTH = 1 / (111320 * np.cos(np.radians(LAT))), 1 / 111195


@pytest.fixture(scope="module")
def O():
    """The module by its path: it has neighbors in several folders whose names other tests use too."""
    before, path = dict(sys.modules), list(sys.path)
    for n in NAMES: sys.modules.pop(n, None)
    spec = importlib.util.spec_from_file_location("overlaps", ROOT / "areas/overlaps.py"); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    yield m
    for n in NAMES:
        sys.modules.pop(n, None)
        if n in before: sys.modules[n] = before[n]
    sys.path[:] = path


@pytest.fixture
def held(O, tmp_path, monkeypatch):
    """held(a's rows, b's rows, table, columns): {(attribute of a, of b): what compare says}. A row: (metres north of the road, direction, *values)."""
    con = duckdb.connect(); con.execute("load spatial")

    def run(a, b, table, columns):
        sides = []
        for name, rows in (("a", a), ("b", b)):
            f = tmp_path / f"{name}.parquet"; line = lambda y: f"ST_GeomFromText('LINESTRING(5 {LAT + y * NORTH}, {5 + 5000 * EAST} {LAT + y * NORTH})')"
            con.execute("copy (" + " union all ".join(f"select '{name}{i}' source_record_id, {line(r[0])} geometry, {r[1]!r} direction, null::varchar road_type, null::varchar functional_class, 2025 as year, [{', '.join(map(repr, r[2]))}]::varchar[] flags, "
                        + ", ".join(f"{'null' if v is None else repr(v)}::{t} {c}" for (c, t), v in zip(columns, r[3:], strict=True)) for i, r in enumerate(rows)) + f") to '{f}'")
            monkeypatch.setattr(O.lines, "files", lambda *_, f=f: [str(f)]); monkeypatch.setattr(O.M, "unit", lambda _: "XX"); sides.append(O.load(con, name, table, "XX"))
        return {x[:2]: x for x in O.compare(*sides, table)}
    return run


SURFACE = [("surface", "varchar"), ("lanes", "smallint"), ("lanes_one_direction", "smallint"), ("paved_width_m", "float")]
LIMIT = [("speed_limit", "double"), ("speed_limit_unit", "varchar"), ("speed_limit_kmh", "double"), ("basis", "varchar")]
COUNT = [("aadt", "double"), ("basis", "varchar")]
share = lambda x, k: round(x[k] / x[3], 2)
SHARED, NEAR, EQUAL, NEARLY, KM_REAL, EQUAL_REAL, RATIO = 3, 4, 5, 6, 7, 8, 10


def test_surface_and_width(held):
    got = held([(0, "both", [], "asphalt", 2, None, 6.0)], [(5, "both", [], "paved", 3, None, 6.8)], "road_attributes", SURFACE)
    s, w, l = got["surface", "surface"], got["paved_width_m", "paved_width_m"], got["lanes", "lanes"]
    assert 4900 < s[SHARED] < 5100 and share(s, EQUAL) == 1 and share(s, NEAR) == 1
    assert (share(w, EQUAL), share(w, NEARLY)) == (0, 1) and (share(l, EQUAL), l[RATIO]) == (0, 1.5)
    assert ("lanes", "lanes_one_direction") not in got  # b has none


def test_a_road_too_far_away_is_no_pair_and_one_beside_the_road_is_seen_as_such(held):
    assert held([(0, "both", [], "asphalt", 2, None, 6.0)], [(60, "both", [], "gravel", 2, None, 6.0)], "road_attributes", SURFACE) == {}
    s = held([(0, "both", [], "asphalt", 2, None, 6.0)], [(18, "both", [], "gravel", 2, None, 6.0)], "road_attributes", SURFACE)["surface", "surface"]
    assert (share(s, NEAR), share(s, EQUAL)) == (0, 0)


def test_a_default_counts_as_shared_but_not_as_real(held):
    row = lambda v, *flags, basis="posted": (0, "both", list(flags), v, "km/h", v, basis)
    x = held([row(50.0)], [row(50.0, "suspected_class_default")], "speed_limits", LIMIT)["limit", "limit"]
    assert share(x, EQUAL) == 1 and x[KM_REAL] == 0
    x = held([row(50.0)], [row(60.0)], "speed_limits", LIMIT)["limit", "limit"]
    assert (share(x, EQUAL), share(x, NEARLY)) == (0, 1) and x[KM_REAL] == x[SHARED] and x[EQUAL_REAL] == 0


def test_one_direction_is_doubled_against_both_and_the_other_side_does_not_count(held):
    row = lambda y, way, v: (y, way, [], v, "counted")
    x = held([row(0, "both", 10000.0)], [row(4, "forward", 5000.0)], "traffic", COUNT)["volume", "volume"]
    assert share(x, EQUAL) == 1 and x[RATIO] == 1
    x = held([row(0, "forward", 5000.0)], [row(4, "forward", 5000.0)], "traffic", COUNT)["volume", "volume"]
    assert share(x, EQUAL) == 1
    assert held([row(0, "forward", 5000.0)], [row(4, "backward", 5000.0)], "traffic", COUNT) == {}
