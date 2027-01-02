"""Lanes on the other side of divided roads: the total of both, one number everywhere, or the side's own."""
import duckdb, pytest

from rst import opposite_lanes


@pytest.fixture
def table(tmp_path):
    con = duckdb.connect()
    con.execute("install spatial; load spatial")

    def make(side, n=200, low=4):
        """n stretches of 4 or 6 lanes in all, one above the other, and 20 m beside each the other side with side(total) lanes."""
        lines = []
        for k in range(n):
            total, lat = low + k % 2 * 2, 40 + k / 100
            lines += [f"('two_way', {total}, 0.0, {lat})", f"('non_inventory_direction', {side(total) or 'null'}, 0.00023, {lat})"]
        path = tmp_path / "road_attributes.parquet"
        con.execute(f"""copy (select road_type, n::smallint lane_count, 'interstate' functional_class, [{{'ref': 'I-1'}}] routes, ST_GeomFromText(format('LINESTRING ({{}} {{}}, {{}} {{}})', x, y, x, y + .005)) geometry
            from (values {', '.join(lines)}) t(road_type, n, x, y)) to '{path}' (format parquet)""")
        return opposite_lanes.problems(con, path)
    return make


def test_the_sides_own_number_is_good(table):
    assert table(lambda total: total // 2) == []


def test_the_total_of_both_sides_is_found(table):
    (text,) = table(lambda total: total)
    assert "total of both sides on 100% of 200" in text


def test_one_number_everywhere_is_found_though_it_is_half_of_four(table):
    (text,) = table(lambda total: 2)
    assert "half of it on 50%" in text


def test_one_number_everywhere_is_found_on_small_roads_too(table):
    (text,) = table(lambda total: 2, n=300, low=2)          # totals of 2 and 4
    assert "where that is 2 or 3 it is the same on 100% of 150" in text


def test_too_few_to_compare_is_not_good_and_no_number_is(table):
    assert "only 20 stretches" in table(lambda total: total // 2, n=20)[0]
    assert table(lambda total: None) == []
