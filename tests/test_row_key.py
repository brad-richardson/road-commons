import pytest

from rst import convert, row_key

M = 1 / 111320   # one meter in degrees, on the equator


def rows(con, name, *given):
    """(record, route, from, to, direction, applies_when, value, x1, x2, y) as a line along the equator, in meters."""
    con.execute(f"create or replace temp table {name}_in (source_record_id varchar, route_id varchar, route_from double, route_to double, direction varchar, applies_when varchar, value double, geometry geometry, year integer)")
    for *r, x1, x2, y in given:
        con.execute(f"insert into {name}_in select ?, ?, ?, ?, ?, ?, ?, ST_GeomFromText('LINESTRING({x1 * M:.9f} {y * M:.9f}, {x2 * M:.9f} {y * M:.9f})'), 2024", r)
    row_key.mint(con, f"select * from {name}_in", name, "xx")
    return dict(con.execute(f"select source_record_id, row_key from {name}").fetchall())


def both(old, new):
    con = convert.connect()
    a, b = rows(con, "old", *old), rows(con, "new", *new)
    row_key.carry(con, "old", "new")
    b = dict(con.execute("select source_record_id, row_key from new").fetchall())
    return a, b, {k: (c, h) for k, c, h, *_ in row_key.changes(con, "old", "new").fetchall()}


A = ("1", "R1", 0, 1, "both", None, 50)


def test_a_key_does_not_depend_on_the_record_number_the_value_or_the_order():
    a, b, said = both([(*A, 0, 1000, 0), ("2", "R1", 1, 2, "both", None, 80, 1000, 2000, 0)], [("7", "R1", 1, 2, "both", None, 80, 1000, 2000, 0), ("8", "R1", 0, 1, "both", None, 30, 0, 1000, 0)])
    assert (b["8"], b["7"]) == (a["1"], a["2"]) and len(a["1"]) == 16
    assert said == {a["1"]: ("changed", "same"), a["2"]: ("unchanged", "same")}


def test_direction_and_condition_are_part_of_what_a_row_says():
    con = convert.connect()
    keys = rows(con, "t", (*A, 0, 1000, 0), ("2", "R1", 0, 1, "forward", None, 50, 0, 1000, 0), ("3", "R1", 0, 1, "both", "winter", 50, 0, 1000, 0), ("4", None, None, None, "both", None, 50, 0, 1000, 0))
    assert len(set(keys.values())) == 4


def test_no_direction_and_unknown_are_the_same_to_a_key():
    """A released table says `unknown` where the table in out/ is empty, and the next edition compares the two."""
    empty, said = (*A[:4], None, *A[5:]), (*A[:4], "unknown", *A[5:])
    for x1, how in ((0, ("unchanged", "same")), (3, ("moved", "reference"))):
        a, b, found = both([(*said, 0, 1000, 0)], [(*empty, x1, 1000, 0)])
        assert a == b and found == {a["1"]: how}


def test_a_direction_that_is_withdrawn_keeps_the_key():
    """Only from a word to `unknown`, and only by the publisher's own record id: a direction that was ours and is taken back is no other stretch."""
    unknown = (*A[:4], "unknown", *A[5:])
    a, b, said = both([(*A, 0, 1000, 0), ("2", "R1", 1, 2, "forward", None, 80, 1000, 2000, 0)], [(*unknown, 0, 1000, 0), ("2", "R1", 1, 2, "unknown", None, 80, 1000, 2000, 0)])
    assert a == b and said == {a["1"]: ("moved", "direction"), a["2"]: ("moved", "direction")}
    for old, new in (([(*A, 0, 1000, 0)], [("7", *unknown[1:], 0, 1000, 0)]),      # another record
                     ([(*A, 0, 1000, 0)], [(*unknown, 5000, 6000, 0)]),             # the same number on another stretch
                     ([(*unknown, 0, 1000, 0)], [(*A, 0, 1000, 0)]),                # a direction that is new says more than before
                     ([(*A[:4], "forward", *A[5:], 0, 1000, 0), (*A[:4], "backward", *A[5:], 0, 1000, 0)], [(*unknown, 0, 1000, 0)])):  # two rows were one
        a, b, _ = both(old, new)
        assert not set(a.values()) & set(b.values())


def test_a_withdrawn_direction_keeps_the_key_without_a_line():
    """Spain's widths in Castile and León and Croatia's counts are tables without lines; in the edition of 2026-12-25 they lost every key."""
    def one(name, *given):
        con.execute(f"create or replace temp table {name}_in (source_record_id varchar, route_id varchar, route_from double, route_to double, direction varchar, applies_when varchar, value double, geometry geometry, year integer)")
        for r in given: con.execute(f"insert into {name}_in values (?, ?, ?, ?, ?, ?, ?, null, 2024)", r)
        row_key.mint(con, f"select * from {name}_in", name, "xx"); return dict(con.execute(f"select source_record_id, row_key from {name}").fetchall())
    keys = lambda: dict(con.execute("select source_record_id, row_key from new").fetchall())
    con = convert.connect()
    a = one("old", A, ("2", "R1", 1, 2, "both", None, 80)); one("new", (*A[:4], "unknown", *A[5:]), ("2", "R1", 1, 2, "unknown", None, 80)); row_key.carry(con, "old", "new")
    assert keys() == a
    for old, new in ((A, ("1", "R1", 5, 6, "unknown", None, 50)), ((*A[:4], "unknown", *A[5:]), A), (A, ("7", *A[1:4], "unknown", *A[5:]))):  # another stretch, a word that is new, another record
        a = one("old", old); one("new", new); row_key.carry(con, "old", "new")
        assert not set(a.values()) & set(keys().values())


def test_a_direction_that_is_only_one_way_now_keeps_the_key():
    """`one_way` says less than `forward`: the publisher has one direction there and does not say which. `both` was corrected to it in Kentucky."""
    to = lambda d: (*A[:4], d, *A[5:], 0, 1000, 0)
    for was in ("forward", "backward", "both"):
        a, b, said = both([to(was)], [to("one_way")])
        assert a == b and said == {a["1"]: ("moved", "direction")}
    for old, new in (([to("one_way")], [to("forward")]), ([to("one_way")], [to("both")]), ([to("forward")], [to("backward")]), ([to("forward"), to("backward")], [to("one_way")])):
        a, b, _ = both(old, new)
        assert not set(a.values()) & set(b.values())


def test_a_line_drawn_anew_keeps_its_key():
    a, b, said = both([(*A, 0, 1000, 0)], [("9", "R1", 0, 1, "both", None, 50, 3, 1002, 4)])
    assert b["9"] == a["1"] and said == {a["1"]: ("moved", "reference")}


def test_a_renamed_route_on_the_same_line_keeps_its_key():
    a, b, said = both([(*A, 0, 1000, 0)], [("1", "R9", 5, 6, "both", None, 50, 3, 1002, 4)])
    assert b["1"] == a["1"] and said == {a["1"]: ("moved", "drawing")}


def test_the_same_reference_on_another_stretch_gets_a_new_key():
    a, b, said = both([(*A, 0, 1000, 0)], [(*A, 600, 1600, 0)])      # measured anew: the reference now lies 600 m further
    assert b["1"] != a["1"] and sorted(said.values()) == [("added", None), ("removed", None)]


def test_lines_shorter_than_the_precision_are_not_all_the_same():
    a, b, _ = both([(*A, 0, 0.3, 0)], [(*A, 600, 600.3, 0)])
    assert b["1"] != a["1"]


def test_a_split_stretch_ends_its_key():
    a, b, said = both([(*A, 0, 1000, 0)], [("1", "R1", 0, 0.5, "both", None, 50, 0, 500, 0), ("2", "R1", 0.5, 1, "both", None, 30, 500, 1000, 0)])
    assert a["1"] not in b.values() and sorted(c for c, _ in said.values()) == ["added", "added", "removed"]


def test_two_ways_round_a_roundabout_are_two_stretches():
    con = convert.connect()
    for name, middle in (("old", 100), ("new", -100)):
        rows(con, name, ("1", None, None, None, "both", None, 50, 0, 1, 0))
        row_key.mint(con, f"select * replace (ST_GeomFromText('LINESTRING(0 0, {50 * M:.9f} {middle * M:.9f}, {100 * M:.9f} 0)') as geometry) from {name}_in", name, "xx")
    row_key.carry(con, "old", "new")
    assert con.execute("select count(*) from carried").fetchone() == (0,)


def test_two_candidates_are_no_candidate():
    a, b, _ = both([("1", None, None, None, "both", None, 50, 0, 1000, 0)], [("1", None, None, None, "both", None, 50, 0, 1000, 3), ("2", None, None, None, "both", None, 80, 0, 1000, -3)])
    assert a["1"] not in b.values()


def test_a_line_drawn_the_other_way_is_another_row():
    a, b, _ = both([("1", None, None, None, "forward", None, 50, 0, 1000, 0)], [("1", None, None, None, "forward", None, 50, 1000, 0, 0)])
    assert b["1"] != a["1"]


def test_rows_that_say_the_same_are_numbered_and_never_dropped():
    con = convert.connect()
    keys = rows(con, "t", (*A, 0, 1000, 0), ("2", *A[1:], 0, 1000, 0), ("3", *A[1:6], 80, 0, 1000, 0))
    assert len(set(keys.values())) == 3


def test_joined_text_cannot_make_two_rows_one():
    con = convert.connect()
    keys = rows(con, "t", ("1", 'a","b', None, None, "both", None, 1, 0, 9, 0), ("2", "a", None, None, "both", None, 1, 0, 9, 0), ("3", "null", None, None, "both", None, 1, 0, 9, 0), ("4", None, None, None, "both", None, 1, 0, 9, 0))
    assert len(set(keys.values())) == 4


def test_a_key_carried_once_is_carried_on():
    con = convert.connect()
    first = rows(con, "one", (*A, 0, 1000, 0))["1"]
    rows(con, "two", (*A, 0, 1000, 8))
    row_key.carry(con, "one", "two")
    rows(con, "three", (*A, 0, 1000, 16))
    row_key.carry(con, "two", "three")
    assert con.execute("select row_key from three").fetchall() == [(first,)]


def test_a_key_twice_stops_the_run(monkeypatch):
    monkeypatch.setattr(row_key, "DIGITS", 0)
    with pytest.raises(ValueError, match="two rows"):
        rows(convert.connect(), "t", (*A, 0, 1000, 0), ("2", "R2", 0, 1, "both", None, 50, 0, 1000, 0))


def test_two_files_are_compared(tmp_path):
    con = convert.connect()
    for name, line, limit in (("old", (0, 1000), 50), ("new", (3, 1002), 30)):
        rows(con, name, (*A[:6], limit, *line, 0))
        con.execute(f"copy (select 'xx' as source_id, * exclude (value), value as speed_limit from {name}_in) to '{tmp_path}/{name}.parquet' (format parquet)")
    assert row_key.main(tmp_path / "old.parquet", tmp_path / "new.parquet", tmp_path / "c.csv") == [("moved", "reference", 1)]
    assert (tmp_path / "c.csv").read_text().splitlines()[1].endswith(",moved,reference,50.0,30.0,1,1")


def test_the_name_of_a_source_without_its_year():
    assert {row_key.family(s) for s in ("us_fhwa_hpms_2024", "us_fhwa_hpms_2025", "us_fhwa_hpms_2024_traffic")} == {"us_fhwa_hpms"}
    assert row_key.family("sk_ttsk_scitanie_2015") == row_key.family("sk_ttsk_scitanie_2022_2023") == "sk_ttsk_scitanie" and row_key.family("no_nvdb_fartsgrense") == "no_nvdb_fartsgrense"


def test_keyed_rows_keep_their_order_and_columns():
    con = convert.connect()
    con.execute("""create temp table t as select i::varchar as source_record_id, 'xx_a_2024' as source_id, null::varchar as route_id, null::double as route_from, null::double as route_to, 'both' as direction,
        2024 as year, 50 as speed_limit, ST_Point((i * 7919 % 100003) / 1000, 1) as geometry from range(200000) r(i)""")
    sql = row_key.keyed(con, "t", "k", "xx_a_2024", "speed_limit")
    con.execute(f"create temp table u as select * from {sql}")
    assert [c for c, *_ in con.execute("describe u").fetchall()] == [*(c for c, *_ in con.execute("describe t").fetchall()), "row_key"]
    assert con.execute("select count(*) from (select rowid as n, source_record_id from u) where n <> source_record_id::bigint").fetchone() == (0,)


def three_editions(*editions):
    """Keys by record of each edition, each taken over from the one before."""
    con, out = convert.connect(), []
    for given in editions:
        rows(con, "new", *given)
        if out:
            row_key.carry(con, "old", "new")
        out.append(dict(con.execute("select source_record_id, row_key from new").fetchall()))
        con.execute("create or replace temp table old as select * from new")
    return out


def test_a_key_that_is_gone_comes_back_only_for_the_same_words_and_line():
    a, gone, back = three_editions([(*A, 0, 1000, 0), ("2", "R2", 0, 1, "both", None, 50, 0, 1000, 500)], [("2", "R2", 0, 1, "both", None, 50, 0, 1000, 500)], [(*A, 0, 1000, 0), ("2", "R2", 0, 1, "both", None, 50, 0, 1000, 500)])
    assert "1" not in gone and back == a
    _, _, back = three_editions([(*A, 0, 1000, 0), ("2", "R2", 0, 1, "both", None, 50, 0, 1000, 500)], [("2", "R2", 0, 1, "both", None, 50, 0, 1000, 500)], [(*A, 3, 1002, 4), ("2", "R2", 0, 1, "both", None, 50, 0, 1000, 500)])
    assert back["1"] not in a.values() and back["2"] == a["2"]  # nobody compares with older editions, so it is a new one


def test_a_new_row_never_gets_a_key_in_use():
    """The key of row 1 went on with its line, 8 m a time; then somebody draws a second line where the first one was."""
    a, b, c = three_editions([(*A, 0, 1000, 0)], [(*A, 0, 1000, 8)], [(*A, 0, 1000, 8), ("9", "R1", 0, 1, "both", None, 80, 0, 1000, 0)])
    assert a["1"] == b["1"] == c["1"] and c["9"] != c["1"] and len(c["9"]) == 16


def test_a_line_from_a_point_to_the_same_point_keeps_the_key_that_it_was_given():
    """It goes out without a shape, so the edition before has nothing that its key could be made from again: one road in New York lost its key between two editions of the same file."""
    con, stub = convert.connect(), lambda n, to=1: (n, "R" + n, 0, to, "both", None, 50, 5, 5, 0)
    rows(con, "old", stub("1"), stub("2")); con.execute("update old set geometry = null, row_key = 'given' || source_record_id")
    con.execute("update old set minted = 'other' || n, statement = 'other' || n")  # what mint() makes of the released row
    rows(con, "new", stub("1"), stub("2", to=2), stub("3")); row_key.carry(con, "old", "new")
    now = dict(con.execute("select source_record_id, row_key from new").fetchall())
    assert now["1"] == "given1" and not {now["2"], now["3"]} & {"given1", "given2"}  # 2 is another stretch now


def test_rows_without_a_line_keep_a_key_only_by_their_record():
    """Japan's census: a route has several sections and no lines, so their keys are numbered by value; a new count must not swap them."""
    con = convert.connect()
    def edition(name, *given):
        con.execute(f"create or replace temp table {name}_in as select r::varchar as source_record_id, 'R1' as route_id, null::double as route_from, null::double as route_to, 'both' as direction, null::varchar as applies_when, v::double as value, l::double as length_source_m, null::geometry as geometry, 2021 as year from (values {', '.join(map(str, given))}) t(r, v, l)")
        row_key.mint(con, f"from {name}_in", name, "xx")
    edition("old", (1, 100, 50), (2, 200, 60), (3, 300, 70)), edition("new", (1, 250, 50), (2, 200, 60), (3, 150, 99), (4, 10, 70))
    before = dict(con.execute("select source_record_id, row_key from old").fetchall())
    row_key.carry(con, "old", "new")
    now = dict(con.execute("select source_record_id, row_key from new").fetchall())
    assert (now["1"], now["2"]) == (before["1"], before["2"]) and not {now["3"], now["4"]} & set(before.values()) and len(set(now.values())) == 4
