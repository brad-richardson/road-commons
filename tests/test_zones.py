"""Zones laid over roads, with made-up squares in metres."""
import pytest

from rst import convert, zones


@pytest.fixture(scope="module")
def con():
    return convert.connect()


def lay(con, roads, areas, **options):
    con.execute("create or replace temp table zone_roads (road varchar, line geometry)")
    con.executemany("insert into zone_roads values (?, ST_GeomFromText(?))", list(roads.items()))
    con.execute("create or replace temp table zone_areas (zone varchar, value int, area geometry)")
    con.executemany("insert into zone_areas values (?, ?, ST_GeomFromText(?))", [(z, v, a) for z, (v, a) in areas.items()])
    zones.overlay(con, **options)
    rows = con.execute("select road, zone, round(from_m)::int, round(to_m)::int, whole, along_border, ST_AsText(line), ST_Length(line) from zone_pieces order by road, from_m, zone").fetchall()
    return rows, dict(con.execute("select road, round(gap_m)::int from zone_gaps").fetchall())


def box(x0, y0, x1, y1):
    return f"POLYGON(({x0} {y0}, {x1} {y0}, {x1} {y1}, {x0} {y1}, {x0} {y0}))"


TOWN, COUNTRY = (50, box(0, 0, 1000, 1000)), (100, box(1000, 0, 3000, 1000))


def test_a_road_is_cut_at_the_border_and_keeps_its_direction(con):
    rows, gaps = lay(con, {"in": "LINESTRING(100 500, 300 500, 300 700)", "across": "LINESTRING(1400 500, 800 500)", "out": "LINESTRING(2900 500, 3100 500)",
                           "none": "LINESTRING(5000 0, 5000 10)"}, {"town": TOWN, "country": COUNTRY})
    assert [r[:6] for r in rows] == [("across", "country", 0, 400, False, False), ("across", "town", 400, 600, False, False),
                                     ("in", "town", 0, 400, True, False), ("out", "country", 0, 100, False, False)]
    assert rows[1][6] == "LINESTRING (1000 500, 800 500)" and rows[2][6] == "LINESTRING (100 500, 300 500, 300 700)"
    assert gaps == {"in": 0, "across": 0, "out": 100, "none": 10}


def test_a_road_along_a_border_is_marked(con):
    roads = {"edge": "LINESTRING(996 100, 996 900)", "on": "LINESTRING(1000 100, 1000 900)", "far": "LINESTRING(900 100, 900 900)"}
    rows, _ = lay(con, roads, {"town": TOWN, "country": COUNTRY})
    assert {r[:2]: r[5] for r in rows} == {("edge", "town"): True, ("far", "town"): False, ("on", "town"): True, ("on", "country"): True}
    rows, _ = lay(con, roads, {"town": TOWN, "next town": (50, COUNTRY[1])})  # the same limit on both sides
    assert not any(r[5] for r in rows)


def test_zones_with_many_corners_do_not_cut_roads(con):
    top = ", ".join(f"{3000 - k * 1.5} {1000 + (k % 2) * 5}" for k in range(2001))
    roads = {"long": "LINESTRING(10 10, 2900 990)", "leaves": "LINESTRING(100 500, 100 1500, 200 1500, 200 500)"}
    rows, gaps = lay(con, roads, {"z": (80, f"POLYGON((0 0, 3000 0, {top}, 0 0))")}, vertices=16)
    assert [r[:2] + (r[4],) for r in rows] == [("leaves", "z", False), ("leaves", "z", False), ("long", "z", True)]
    assert gaps["long"] == 0 and 1085 < gaps["leaves"] < 1105


def test_lines_that_meet_themselves_keep_their_length(con):
    rows, gaps = lay(con, {"ring": "LINESTRING(900 500, 1100 500, 1100 600, 900 600, 900 500)", "eight": "LINESTRING(900 100, 1100 200, 1100 100, 900 200)"},
                     {"town": TOWN, "country": COUNTRY})
    metres = {}
    for r in rows:
        metres[r[:2]] = metres.get(r[:2], 0) + r[7]
    assert {k: round(v) for k, v in metres.items()} == {("ring", "town"): 300, ("ring", "country"): 300, ("eight", "town"): 224, ("eight", "country"): 324}
    assert gaps == {"ring": 0, "eight": 0}
    assert [r[1:4] for r in rows if r[0] == "ring"] == [("town", 0, 100), ("country", 100, 400), ("town", 400, 600)]


def test_a_road_that_ends_in_a_loop(con):
    loop = "LINESTRING(500 500, 900 500, 1100 500, 1100 600, 900 600, 900 500)"  # meets its own middle
    rows, gaps = lay(con, {"loop": loop}, {"town": TOWN})
    assert round(sum(r[7] for r in rows)) == 700 and gaps == {"loop": 300}
    rows, gaps = lay(con, {"loop": loop}, {"town": TOWN, "country": COUNTRY})
    assert round(sum(r[7] for r in rows)) == 1000 and gaps == {"loop": 0}


def test_zones_that_overlap_give_a_row_each(con):
    rows, _ = lay(con, {"r": "LINESTRING(100 500, 900 500)"}, {"town": TOWN, "school": (30, box(400, 0, 500, 1000))})
    assert [r[1:5] for r in rows] == [("town", 0, 800, True), ("school", 300, 400, False)]
    _, gaps = lay(con, {"r": "LINESTRING(100 500, 1100 500)"}, {"town": TOWN, "school": (30, box(400, 0, 500, 1000))})
    assert gaps == {"r": 100}  # what two zones cover counts once
