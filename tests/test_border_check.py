"""The rules of rst/border_check.py on made-up roads at a border that runs north along 5 degrees east."""
import pytest
np, shapely = pytest.importorskip("numpy"), pytest.importorskip("shapely")
from rst import border_check as b

BORDER = np.array([shapely.LineString([(5, 51.9), (5, 52.1)])])
M = 1 / 111320 / 0.6157  # one meter east at 52 degrees north


def row(area, line, value, direction="both", source=None, **k):
    return {"line": shapely.LineString(line), "area": area, "source": source or area.lower(), "ref": "", "name": "", "value": value, "year": 2021, "direction": direction, "road_type": None, "functional_class": "motorway", "basis": "counted",
            "id": f"{area}{value}"} | k


def east(x0, x1, north=0): return [(5 + x0 * M, 52 + north / 110950), (5 + x1 * M, 52 + north / 110950)]


def test_a_crossing_and_the_worst_first():
    rows = [row("AA", east(-900, 0), 8000), row("BB", east(5, 900), 20000), row("AA", east(-900, 0, 2000), 900), row("BB", east(0, 900, 2000), 1000)]
    got, _ = b.crossings(rows, BORDER, "country"); got = b.worst_first(got)
    assert [(r["value_a"], r["value_b"], r["ratio"]) for r in got] == [(8000, 20000, .4), (900, 1000, .9)] and got[0]["gap_m"] == 5


def test_two_carriageways_are_added_up_and_one_alone_says_so():
    a = row("AA", east(-900, 0), 20000)
    got, _ = b.crossings([a, row("BB", east(0, 900, 12), 9000, "forward"), row("BB", east(0, 900, -12), 11000, "forward")], BORDER, "country")
    assert len(got) == 1 and (got[0]["value_b"], got[0]["way_b"]) == (20000, "sum of 2") and got[0]["hint"] == ""
    got, _ = b.crossings([a, row("BB", east(0, 900), 9000, "forward")], BORDER, "country")
    assert (got[0]["value_b"], got[0]["way_b"], got[0]["hint"]) == (9000, "one direction", "one direction in BB only")


def test_pieces_behind_each_other_are_not_added_up():
    got, _ = b.crossings([row("AA", east(-900, 0), 20000), row("BB", east(0, 400), 9000, "forward"), row("BB", east(400, 900), 9100, "forward")], BORDER, "country")
    assert (got[0]["value_b"], got[0]["way_b"]) == (9000, "one direction")


def test_a_road_along_the_border_a_small_road_and_a_side_road_are_no_crossings():
    along = [(5 - 10 * M, 51.99), (5 - 10 * M, 52.01)], [(5 + 10 * M, 51.99), (5 + 10 * M, 52.01)]
    got, left = b.crossings([row("AA", along[0], 9000), row("BB", along[1], 3000)], BORDER, "country"); assert not got and left["along the border"] == 1
    small = [row("AA", east(-900, 0), 800, functional_class="local"), row("BB", east(0, 900), 100, functional_class=None)]
    got, left = b.crossings(small, BORDER, "country"); assert not got and left["not a main road"] == 1
    got, _ = b.crossings([row("AA", east(-900, 0), 9000), row("BB", [(5 + 20 * M, 51.99), (5 + 20 * M, 52.01)], 9000)], BORDER, "country"); assert not got
    got, _ = b.crossings([row("AA", east(-900, 0), 9000), row("BB", east(100, 900), 9000)], BORDER, "country"); assert not got  # 100 m apart


def test_hpms_2025_goes_before_2024():
    r = {"area_a": "US-AL", "area_b": "US-FL", "lon": -87.0, "lat": 31.0}
    new, old = r | {"source_a": "us_fhwa_hpms_2025", "source_b": "us_fhwa_hpms_2025"}, r | {"source_a": "us_fhwa_hpms_2024", "source_b": "us_fhwa_hpms_2025"}
    assert b.only_one_release([old, new]) == [new] and len(b.only_one_release([old, new | {"lat": 31.1}])) == 2


def test_of_two_pieces_equally_near_the_one_with_more_traffic_stands_for_the_road():
    for order in (1, -1):
        got, _ = b.crossings([row("AA", east(-900, 0), 713), *[row("BB", east(0, 900, 2), 35), row("BB", east(0, 900), 632)][::order]], BORDER, "country")
        assert [(r["value_a"], r["value_b"]) for r in got] == [(713, 632)]


def test_the_order_of_the_rows_in_the_file_does_not_matter(tmp_path):
    duckdb = pytest.importorskip("duckdb"); pytest.importorskip("pyarrow"); con = duckdb.connect(); con.execute("load spatial; set geometry_always_xy=true")
    got = []
    for n, order in enumerate(("i", "i desc", "hash(i)")):
        path = tmp_path / f"{n}.parquet"
        con.execute(f"""copy (select ST_GeomFromText('LINESTRING(5 52, 5.001 52)') as geometry, 6000 as aadt, 'vehicles/day' as aadt_unit, 2025 as year, 'both' as direction, 'measured' as basis,
            i::varchar as source_record_id, []::varchar[] as flags from range(40) t(i) order by {order}) to '{path}' (format parquet)""")
        got.append([r["id"] for r in b.load(con, [("x", "A", path)], BORDER)])
    assert len(got[0]) == 40 and got[0] == got[1] == got[2]
