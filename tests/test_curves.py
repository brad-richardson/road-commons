"""True curves become straight pieces that stay on the arc."""
import math, struct

import pytest

from rst import convert, curves

HALF = [(1, 0), (0, 1), (-1, 0)]  # a half circle around 0, to the left


def wkb(kind, points, size=2):
    return struct.pack("<BII", 1, kind, len(points)) + b"".join(struct.pack(f"<{size}d", *p, *[9.0] * (size - 2)) for p in points)


def nested(kind, parts):
    return struct.pack("<BII", 1, kind, len(parts)) + b"".join(parts)


def test_an_arc_has_its_points_on_the_circle_and_the_publishers_points_stay():
    (line,), _ = curves.read(wkb(1008, HALF, 3))  # with heights
    assert line[0] == (1, 0) and line[-1] == (-1, 0) and (0, 1) in line and len(line) == 47
    assert all(math.hypot(*p) == pytest.approx(1) for p in line) and all(p[1] >= 0 for p in line)
    (back,), _ = curves.read(wkb(8, HALF[::-1]))
    assert back == [pytest.approx(p) for p in line[::-1]]
    (right,), _ = curves.read(wkb(8, [(1, 0), (math.cos(5), math.sin(5)), (0, -1)]))  # a quarter, to the right
    assert sum(math.dist(p, q) for p, q in zip(right, right[1:])) == pytest.approx(math.pi / 2, abs=0.01)


def test_a_circle_and_three_points_in_a_row():
    (round_,), _ = curves.read(wkb(8, [(1, 0), (-1, 0), (1, 0)]))
    assert sum(math.dist(a, b) for a, b in zip(round_, round_[1:])) == pytest.approx(2 * math.pi, abs=0.01)
    assert curves.read(wkb(8, [(0, 0), (1, 1), (2, 2)]))[0] == [[(0, 0), (1, 1), (2, 2)]]


def test_sql_reads_lines_with_and_without_curves():
    con = convert.connect(cfg={"read": "select straight(geom) from x"})
    compound = nested(9, [wkb(2, [(2, 0), (1, 0)]), wkb(8, HALF), wkb(2, [(-1, 0), (-2, 0)])])
    got = lambda b: con.execute("select ST_GeometryType(g)::varchar, round(ST_Length(g), 2), ST_NPoints(g) from (select straight(?::blob) g)", [b]).fetchone()
    assert got(nested(11, [compound])) == ("LINESTRING", 5.14, 49)
    assert got(nested(11, [compound, wkb(2, [(5, 5), (6, 5)])])) == ("MULTILINESTRING", 6.14, 51)
    assert got(wkb(1002, [(0, 0), (3, 4)], 3)) == ("LINESTRING", 5, 2)
    assert got(nested(5, [wkb(2, [(0, 0), (3, 4)])])) == ("LINESTRING", 5, 2)  # a collection of one line is that line
    assert got(None) == (None, None, None)
    assert "straight" not in str(convert.connect(cfg={"read": "select 1"}).execute("select function_name from duckdb_functions() where function_name like 'straight%'").fetchall())


def test_a_polygon_is_no_line():
    with pytest.raises(ValueError, match="no line: WKB type 10"):
        curves.read(struct.pack("<BII", 1, 10, 0))
