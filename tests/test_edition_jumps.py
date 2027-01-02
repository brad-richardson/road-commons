"""The test that stops a release when a table jumps against the edition before."""
import csv

import pytest

from rst import edition_jumps as jumps
from rst.convert import connect

ROWS = """select i::varchar as source_record_id, 'both' as direction, 'km/h' as speed_limit_unit, [30.0, 50.0, 50.0, 80.0][i % 4 + 1]::double as speed_limit, 'unknown' as basis, 2025 as year,
    'vehicles/day' as aadt_unit, (100 + 37 * i)::double as aadt, 500.0::double as length_m, null::double as length_source_m, ST_GeomFromText('LINESTRING (' || i || ' 1, ' || i || ' 1.005)') as geometry from range(150) t(i)"""


@pytest.fixture(scope="module")
def con():
    con = connect()
    con.execute(f"create table old as {ROWS}")
    return con


def signs(con, change="*", rest="", theme="speed_limits"):
    return {s for s, _ in jumps.compare(con, "old", f"(select {change} from old {rest})", theme, 2028)}


def test_planted_faults_are_found(con):
    limits = {
        "rows, km": "* from old union all select *", "km": "* replace (length_m / 1.609 as length_m)", "unit": "* replace ('mph' as speed_limit_unit)",
        "empty, values": "* replace (if(source_record_id::int % 4 = 1, null, speed_limit) as speed_limit)", "values, same_line": "* replace (round(speed_limit * 1.609) as speed_limit)",
        "basis": "* replace ('posted' as basis)", "year": "* replace (year - 1 as year)", "same_line": "* replace ([50.0, 30.0, 80.0, 50.0][source_record_id::int % 4 + 1] as speed_limit)"}  # as many of each value as before, on other roads
    for want, change in limits.items():
        assert signs(con, change) == set(want.split(", ")), change
    assert signs(con, "* replace (null::int as year)") == signs(con, "* replace (2031 as year)") == {"year"}
    assert signs(con, "*", "where source_record_id::int < 90") == {"km"}  # rows of lines may be cut anew: they stop only at twice as many or half
    volumes = lambda change: signs(con, change, theme="traffic")
    assert volumes("* replace (aadt / 2 as aadt)") == {"level", "values"} and volumes("* replace (if(source_record_id::int % 5 = 0, 1234, aadt) as aadt)") >= {"values"}
    assert volumes("* replace (aadt * 9 as aadt)") == {"level", "values", "same_line"}


def test_an_ordinary_update_is_quiet(con):
    assert signs(con) == signs(con, "* replace (if(source_record_id::int % 40 = 0, 60, speed_limit) as speed_limit, year + 1 as year)") == set()
    assert signs(con, "*", "where source_record_id::int < 135") == signs(con, "* replace (aadt * 1.04 as aadt)", theme="traffic") == set()
    assert signs(con, "*", "where source_record_id::int % 40 > 0 union all select * from old where source_record_id::int < 6") == set()


def test_points_have_no_km(con):
    con.execute("create or replace temp view points as select * replace (0.0 as length_m) from old")
    found = lambda rest: {s for s, _ in jumps.compare(con, "points", f"(select * from points {rest})", "traffic", 2028)}
    assert found("where source_record_id::int < 90") == {"rows"} and found("where source_record_id::int < 140") == set()


def test_the_new_names_of_columns_and_attributes(con):
    con.execute("create or replace temp view roads as select * exclude (basis), (1 + source_record_id::int % 3)::smallint as lanes, if(source_record_id::int % 2 = 0, 'paved', 'gravel') as surface, null::double as iri_m_per_km from old")
    found = lambda change: dict(jumps.compare(con, "roads", f"(select {change} from roads)", "road_attributes", 2028))
    assert found("* rename (lanes as lane_count)") == {} and found("* replace ('paved' as surface)").keys() == {"values", "same_line"}
    assert found("* exclude surface")["gone"].startswith("surface: 150 rows")


@pytest.fixture
def edition(con, tmp_path):
    """edition(changes of the new table by source, known): what is said about an edition of three tables that all have another fingerprint."""
    def table(edition_, source, sql, state="countrywide"):
        path = f"{edition_}/open/{source}-{state}.parquet"
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        con.execute(f"copy ({sql}) to '{tmp_path / path}' (format parquet)")
        return {"path": path, "url": f"https://nobody.invalid/{path}", "id": source, "country": "xx", "state": state, "theme": "speed_limits", "fingerprint": edition_, "rows_with_value": "150", "km": "75.0"}

    def run(new={}, now=None, **known):
        old = [table("2027-01", s, "from old") for s in ("aa", "bb")]
        now = [table("2027-02", s, new.get(s, "from old")) for s in ("aa", "bb")] if now is None else now
        return jumps.problems(con, tmp_path, now, old, "2027-02", known)
    run.table, run.folder = table, tmp_path
    return run


TWICE = {"aa": "from old union all from old"}
FINE = {"edition": "2027-02", "source": "aa", "area": "XX", "theme": "speed_limits", "signs": ["rows", "km"], "reason": "the city added its other half"}


def test_a_jump_stops_until_it_is_accepted(edition):
    assert edition() == ([], [])
    bad, fine = edition(TWICE)
    assert [b.split(":")[0] for b in bad] == ["aa XX speed_limits, km", "aa XX speed_limits, rows"] and fine == []
    bad, fine = edition(TWICE, edition_jumps=[FINE])
    assert bad == [] and len(fine) == 2 and fine[0].endswith("accepted: the city added its other half")
    assert len(edition(TWICE, edition_jumps=[FINE | {"signs": ["rows"]}])[0]) == 1  # only what was looked at
    assert len(edition(TWICE, edition_jumps=[FINE | {"edition": "2027-01"}])[0]) == 2  # and only for that edition


def test_the_list_of_accepted_jumps_is_kept_clean(edition):
    assert "does not jump in rows; take it out" in edition(edition_jumps=[FINE | {"signs": ["rows"]}])[0][0]
    bad = edition(TWICE, edition_jumps=[FINE | {"reason": ""}])[0]
    assert "no reason" in bad[0] and len(bad) == 3
    assert "no sign called row" in edition(TWICE, edition_jumps=[FINE | {"signs": ["row", "rows", "km"]}])[0][0]


def test_what_is_gone(edition):
    aa = edition.table("2027-02", "aa", "from old")
    assert [b[:26] for b in edition(now=[aa])[0]] == ["bb XX speed_limits, gone: "]
    assert edition(now=[aa], leave_out=[{"source": "bb", "area": "XX", "theme": "speed_limits", "reason": "x"}]) == ([], [])  # said there
    assert edition(now=[aa], withdrawn=[{"path": "2027-01/open/bb-countrywide.parquet"}]) == ([], [])
    parts = [edition.table("2027-02", "bb", "from old", s) | {"km": "38.0"} for s in ("01", "02")]
    assert edition(now=[aa, *parts]) == ([], [])  # laid out by county from now on
    assert len(edition(now=[aa, parts[0]])[0]) == 1


def test_rows_that_stay_home_and_files_that_cannot_be_read(edition):
    half = {"aa": "from old where source_record_id::int < 70"}
    assert edition(half)[0] and edition(half, leave_out=[{"source": "aa", "area": "XX", "theme": "speed_limits", "rows": "source_record_id::int >= 70", "reason": "x"}]) == ([], [])
    form = "(select * exclude (source_record_id), [{'record_id': source_record_id}] as sources from old)"  # the older table has the released names, the rule those of our own tables
    old = [edition.table("2027-01", "aa", f"from {form}") | {"schema_version": "2.0"}]
    now = [edition.table("2027-02", "aa", f"from {form} where sources[1].record_id::int < 70") | {"schema_version": "2.2"}]
    rule = {"source": "aa", "area": "XX", "theme": "speed_limits", "rows": "source_record_id::int >= 70", "reason": "x"}
    assert jumps.problems(connect(), edition.folder, now, old, "2027-02", {"leave_out": [rule]}) == ([], []) and jumps.problems(connect(), edition.folder, now, old, "2027-02", {})[0]
    old = [edition.table("2027-01", "aa", "from old") | {"url": str(edition.folder / "nothing.parquet"), "path": "2026-01/open/aa.parquet"}]
    (text,), _ = jumps.problems(connect(), edition.folder, [edition.table("2027-02", "aa", "from old")], old, "2027-02", {})
    assert text.startswith("aa XX speed_limits, unread: 2026-01/open/aa.parquet: ")


def test_the_index_beside_an_edition(tmp_path):
    jumps.before_path(tmp_path, "2027-02").write_text("dataset,type,km\naa,traffic,1\n")
    assert [(r["id"], r["theme"], r["km"]) for r in jumps.read(tmp_path / "2027-02.previous.csv")] == [("aa", "traffic", "1")]
    jumps.before_path(tmp_path, "2027-02").write_text("id,theme,km\naa,traffic,1\n")  # up to 2026-12-26.0
    assert [(r["id"], r["theme"], r["km"]) for r in jumps.read(tmp_path / "2027-02.previous.csv")] == [("aa", "traffic", "1")]


def test_two_values_that_moved_as_much_stand_in_one_order():
    one, two = {"rows": 1000, "km": 0, "km_source": 0, "units": ["km/h"], "last": None, "year": None, "no_year": 0, "basis": {}, "empty": 0, "exact": {}}, {"50.0": 1.0, "60.0": 0.0}
    said = set()
    for keys in (("50.0", "60.0"), ("60.0", "50.0")):
        now = {"50.0": 0.6, "60.0": 0.4}
        said.add(str(jumps.signs(one | {"kinds": {k: two[k] for k in keys}}, one | {"kinds": {k: now[k] for k in reversed(keys)}}, "speed_limits")))
    assert len(said) == 1 and "50.0 100%, 60.0 0% before" in said.pop()
