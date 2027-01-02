"""Volumes that stand on many roads of a class in a county were given to a group of roads."""
import pytest

duckdb = pytest.importorskip("duckdb")
from rst import grouped


def answers(rows):
    """{name: grouped}. rows: name, county, class, route, aadt, miles, facility type, year of count"""
    con = duckdb.connect()
    con.execute("create temp table given(id varchar, county_id varchar, f_system varchar, route_id varchar, aadt varchar, sectionlength varchar, facility_type varchar, aadt_d varchar)")
    con.executemany("insert into given values (?, ?, ?, ?, ?, ?, ?, ? || '-12-31T00:00:00.000')", rows)
    con.execute("create or replace temp view raw as select * from given")
    grouped.prepare(con, {}, "US-XX", None)
    assert con.execute("select count(*) from raw").fetchone() == (len(rows),)
    return dict(con.execute("select id, grouped from raw").fetchall())


SAME = [(f"s{i}", "1", "7", f"R{i}", "100", "1", "2", "2024") for i in range(10)]
OWN = [(f"o{i}", "1", "7", f"Q{i}", str(110 + i), "1", "2", "2024") for i in range(9)]


def test_one_value_on_ten_roads_of_a_county():
    a = answers(SAME + OWN + [("side", "1", "7", "R1", "100.0", "1", "6", "2024"), ("side2", "1", "7", "R2", "7", "1", "6", "2024"), ("none", "1", "7", "R3", None, "1", "2", "2024"),
                              ("class", "1", "6", "R4", "100", "1", "2", "2024"), ("county", "2", "7", "R5", "100", "0.1", "2", "2024")])
    assert {i for i, g in a.items() if g} == {"side", *(f"s{i}" for i in range(10))}  # the other side of a road goes with its value; a value of its own stays
    assert not any(answers(SAME[:9] + OWN).values())  # nine roads are too few


def test_the_smaller_groups_of_a_year_that_is_mostly_grouped():
    wide = [(f"w{i}", "1", "7", f"W{i}", "500", "30", "2", "2024") for i in range(10)]
    a = answers(wide + SAME + OWN + [("counted", "1", "7", "R99", "100", "1", "2", "2021")])  # 100 has only 3% of the km
    assert a["w0"] and a["s0"] and not a["o0"] and not a["counted"]
    a = answers(wide + SAME + OWN + [("long", "1", "7", "Z", "9999", "400", "2", "2024")])
    assert a["w0"] and not a["s0"]  # less than half of the year


def test_rounded_counts_do_not_stand_out():
    rounded = [(f"{v}-{i}", "1", "7", f"{v}-{i}", str(v), "1", "2", "2024") for v in (5, 10, 15, 20, 25, 30, 40, 50) for i in range(20)]
    assert not any(answers(rounded).values())
    a = answers(rounded + [(f"s{i}", "1", "7", f"S{i}", "27", "1", "2", "2024") for i in range(100)])
    assert a["s1"] and not a["25-1"]


def test_one_value_in_many_counties():
    rows = [(f"s{i}", str(i), "7", f"R{i}", "50", "1", "2", "2024") for i in range(100)] + [(f"o{i}", "1", "7", f"Q{i}", str(200 + i), "10", "2", "2024") for i in range(100)]
    assert answers(rows)["s5"] and not answers(rows)["o5"]
    assert not answers(rows[1:])["s5"]


def test_a_row_without_a_class_county_or_date():
    assert all(answers([(f"s{i}", None, None, f"R{i}", "50", "1", "2", None) for i in range(10)]).values())
