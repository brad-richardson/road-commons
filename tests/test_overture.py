"""The released form with Overture's columns: what it says, what it leaves unsaid, and that nothing is lost on the way back."""
import datetime as dt, re

import pytest

from rst import overture_check, overture_form as overture, release
from rst.convert import COMMON, TABLES, connect, lit


@pytest.mark.parametrize("words,want", [
    ("06:00-19:00", "06:00-19:00"), ("outside 06:00-19:00", "19:00-06:00"), ("22:00 - 06:00", "22:00-06:00"),
    ("07:00 - 18:00, Montag bis Freitag", "Mo-Fr 07:00-18:00"), ("playground zone, 07:30 to 21:00", "07:30-21:00"),
    ("07:00-17:00 Monday to Friday, September to June", "Sep-Jun Mo-Fr 07:00-17:00"),
    ("outside 07:00-17:00 Monday to Friday, September to June", "24/7; Sep-Jun Mo-Fr 07:00-17:00 off"),
    ("07:45-09:00, 11:00-13:00 and 15:00-16:00 Monday to Friday, September to June", "Sep-Jun Mo-Fr 07:45-09:00,11:00-13:00,15:00-16:00"),
    ("15 June to 15 September", "Jun 15-Sep 15"), ("from 12-01 to 03-31", "Dec 01-Mar 31"),
    ("winter, from about the end of October to the end of March; dates are set every year", None), ("school zone times; not given", None),
    ("rush-hour lane open", None), ("07:30-17:00 on school days", None), ("outside 07:30-17:00 on school days", None), ("until 2026-12-31", None),
    ("until 2026-12-24, at certain times; see the order", None), ("08:00-20:00; not on Sundays and holidays", None), ("goods vehicles", None)])
def test_during(words, want):
    assert overture.during(words) == want


def test_outside_is_the_rest_of_the_time():
    hours = pytest.importorskip("opening_hours")
    for words in ("06:00-19:00", "07:00-17:00 Monday to Friday, September to June", "15 June to 15 September", "22:00-06:00"):
        inside, outside = (hours.OpeningHours(overture.during(w)) for w in (words, f"outside {words}"))
        for day in range(0, 365, 5):
            for hour in range(0, 24):
                t = dt.datetime(2026, 1, 1, 0, 30) + dt.timedelta(days=day, hours=hour)
                assert inside.is_open(t) != outside.is_open(t), (words, t)


def test_vehicles():
    assert overture.vehicles("all_vehicles") == (None, None)
    assert overture.vehicles("motor traffic, class 5") == (["motor_vehicle"], None)
    assert overture.vehicles("all_vehicles except towing moped") == (["car"], None)
    assert overture.vehicles("only: heavyGoodsVehicle lessThanOrEqualTo 3.5 maximumPermitted") == (None, "vehicles")
    assert overture.vehicles("motor_vehicles towing moped; not_stated except other") == (None, "vehicles")


def table(con, path, name, rows):
    """A file of ours with these rows; what a row does not name is null."""
    types = {**COMMON, **TABLES[name], **({"applies_when": "varchar"} if name == "speed_limits" else {}), "flags": "varchar[]", "extra": "json", "licence": "varchar", "retrieved_on": "date"}
    base = {"source_id": "'xx_test'", "area": "'CA-QC'", "direction": "'both'", "flags": "[]", "licence": "'CC0-1.0'", "retrieved_on": "'2026-12-21'", "geometry": "ST_GeomFromText('LINESTRING(0 0, 0.001 0)')"}
    line = lambda i, r: "select " + ", ".join(f"({({**base, 'source_record_id': lit(i)} | r).get(c, 'null')})::{t} as {c}" for c, t in {**types, "geometry": "geometry"}.items())
    con.execute("set preserve_insertion_order=true")
    con.execute(f"copy ({' union all by name '.join(line(i, r) for i, r in enumerate(rows))} order by source_record_id::int) to {lit(path)} (format parquet)")
    return f"read_parquet({lit(path)})"


LIMIT = {"speed_limit_original": "'50'", "speed_limit_unit": "'km/h'", "speed_limit": "50", "speed_limit_kmh": "50", "basis": "'posted'"}
MPH = LIMIT | {"speed_limit_original": "'25'", "speed_limit_unit": "'mph'", "speed_limit": "25", "speed_limit_kmh": "40.2"}
LIMITS = [LIMIT | {"road_name": "'Main St'", "road_ref": "'20;132'"}, MPH | {"direction": "'backward'"}, MPH | {"direction": "'one_way'", "road_type": "'ramp'"},
          LIMIT | {"applies_when": "'outside 06:00-19:00'", "flags": "['conditional_limit']"}, LIMIT | {"applies_when": "'school zone times; not given'", "flags": "['conditional_limit']"},
          LIMIT | {"applies_when": "'variable limit; times not given'"}, LIMIT | {"flags": "['other_vehicles_only']"},
          LIMIT | {"speed_limit_original": "'999'", "speed_limit": "null", "speed_limit_kmh": "null", "flags": "['code_no_legal_limit']"},
          LIMIT | {"extra": """'{"vehicles": "cars", "lorry_limit": "40"}'"""},
          LIMIT | {"basis": "'statutory_default'", "extra": """'{"lorry_limit": "40"}'"""}, LIMIT | {"basis": "'estimated'"}, LIMIT | {"basis": "'unknown'"},
          LIMIT | {"basis": "'unknown'", "flags": "['suspected_class_default']"}, LIMIT | {"flags": "['unusual_step', 'source_error_likely']"},
          LIMIT | {"basis": "'statutory_default'", "applies_when": "'rush-hour lane open'"}, LIMIT | {"basis": "null", "flags": "['differs_from_general_limit']"}]


def test_a_second_limit_stands_alone_only_where_the_row_is_not_in_doubt(tmp_path):
    """Several limits for cars leave `speed_limit` empty; the one for lorries may still be told, but not as a general rule or a doubtful one. `extra` keeps it always."""
    con, new = connect(), tmp_path / "new.parquet"
    alone = LIMIT | {"speed_limit": "null", "speed_limit_kmh": "null", "extra": """'{"lorry_limit": "70"}'""", "basis": "'unknown'"}
    rows = [alone | {"flags": "['several_limits']"}, alone | {"flags": "['several_limits', 'vehicle_class_unclear']"}, alone | {"basis": "'statutory_default'"}, alone | {"basis": "'estimated'"},
            *(alone | {"flags": f"['several_limits', '{f}']"} for f in overture.NOT_SET_HERE)]
    overture.write(con, overture.select(con, table(con, tmp_path / "old.parquet", "speed_limits", rows)), new, {})
    said = con.execute(f"select list_transform(speed_limits, lambda r: (r.max_speed.value, r.\"when\".mode[1])), extra->>'lorry_limit' from read_parquet({lit(new)}) order by sources[1].record_id::int").fetchall()
    assert [bool(s) for s, _ in said] == [True, True] + [False] * (2 + len(overture.NOT_SET_HERE)) and {x for _, x in said} == {"70"}
    assert release.doubted(con, new) == 0


def test_the_release_check_sees_a_doubtful_limit_in_overtures_column(tmp_path):
    con, file = connect(), tmp_path / "t.parquet"
    row = lambda basis, flags, filled=True: f"select {basis}::varchar as basis, {flags}::varchar[] as quality_flags, {'[1]' if filled else 'null::int[]'} as speed_limits"
    wrong = [row("'statutory_default'", "[]"), row("'estimated'", "[]"), *(row("'posted'", [f]) for f in overture.NOT_SET_HERE)]
    fine = [row("'posted'", "[]"), row("'unknown'", "['several_limits']"), row("'statutory_default'", "[]", False), row("'posted'", "['source_error_likely']", False)]
    con.execute(f"copy ({' union all '.join(wrong + fine)}) to {lit(file)} (format parquet)")
    assert release.doubted(con, file) == len(wrong)


@pytest.fixture
def limits(tmp_path):
    con = connect()
    old, new = tmp_path / "old.parquet", tmp_path / "new.parquet"
    overture.write(con, overture.select(con, table(con, old, "speed_limits", LIMITS)), new, {})
    return con, old, new


def test_limits(limits):
    con, _, new = limits
    rows = con.execute(f"select speed_limits, not_in_overture_form, speed_limit from read_parquet({lit(new)})").fetchall()
    first = rows[0][0][0]
    assert first["max_speed"] == {"value": 50, "unit": "km/h"} and first["when"] is None and first["between"] is None
    assert rows[1][0][0]["max_speed"] == {"value": 25, "unit": "mph"} and rows[1][0][0]["when"]["heading"] == "backward"
    assert rows[2][0][0]["when"] is None                                              # one way, not known which: the column `direction` has it
    assert rows[3][0][0]["when"]["during"] == "19:00-06:00"
    assert rows[4] == (None, "condition", 50)                                         # never as if it held all day
    assert rows[5][0][0]["is_max_speed_variable"] is True
    assert rows[6] == (None, "vehicles", 50) and rows[7] == (None, None, None)
    assert [(r["max_speed"]["value"], r["when"]["mode"]) for r in rows[8][0]] == [(50, ["car"]), (40, ["hgv"])]


def test_only_a_limit_set_for_this_road_becomes_a_rule(limits):
    con, _, new = limits
    src = f"read_parquet({lit(new)})"
    rows = con.execute(f"select speed_limits is not null, not_in_overture_form, speed_limit from {src}").fetchall()[9:]
    assert rows == [(False, "general_limit", 50), (False, "estimated", 50), (True, None, 50), (False, "suspected_default", 50), (False, "doubtful", 50),
                    (False, "condition", 50), (True, None, 50)]  # what Overture cannot say comes first; a flag that says nothing against the value does no harm
    assert con.execute(f"select count(*) from {src} where speed_limit is not null and (speed_limits is null) <> (not_in_overture_form is not null)").fetchone() == (0,)
    assert {w for w, in con.execute(f"select distinct not_in_overture_form from {src} where not_in_overture_form is not null").fetchall()} | {"value", "general_limit_likely", "may_be_general_limit"} == set(overture.WHY)


def test_nothing_looks_matched(limits):
    con, _, new = limits
    src = f"read_parquet({lit(new)})"
    assert not {"class", "connectors", "theme", "type", "subtype", "version"} & set(overture.columns_of(con, src))
    assert con.execute(f"select count(id) from {src}").fetchone() == (0,)
    assert con.execute(f"select names.primary, list_transform(routes, lambda r: r.ref), country, region from {src} limit 1").fetchone() == ("Main St", ["20", "132"], "CA", "CA-QC")


def test_way_back(limits):
    con, old, new = limits
    assert overture_check.lost(con, old, new) == {"rows": len(LIMITS)}
    assert overture_check.type_errors(con, new) == {}


def test_flat_view(limits):
    con, _, new = limits
    rows = con.execute("select record_id, rule, max_speed, mode from (" + overture.FLAT_VIEW.format(table=f"read_parquet({lit(new)})") + ") order by record_id, rule").fetchall()
    assert len(rows) == len(LIMITS) + 1 and ("4", 0, 50, None) in rows and ("8", 2, 40, "hgv") in rows and ("9", 0, 50, None) in rows


def test_overtures_own_model(limits):
    pytest.importorskip("overture.schema.transportation")
    con, _, new = limits
    assert overture_check.model_errors(con, new) == (len(LIMITS), {})


def test_attributes(tmp_path):
    con = connect()
    old, new = tmp_path / "old.parquet", tmp_path / "new.parquet"
    row = {"source_id": "'ca_on_orn_attributes'", "road_type": "'two_way'"}
    src = table(con, old, "road_attributes", [row | {"lanes": "4", "lanes_original": "'4'", "surface": "'asphalt'", "paved_width_m": "7.5", "route_from": "100", "route_to": "200",
        "extra": """'{"structures": "[[120.0,150.0,\\"Bridge\\"]]"}'"""}, row | {"surface": "'other'", "surface_original": "'9'"}])
    overture.write(con, overture.select(con, src), new, {})
    got = con.execute(f"select road_surface, surface, road_flags, width_rules, lane_count from read_parquet({lit(new)})").fetchall()
    assert got[0] == ([{"value": "asphalt", "between": None}], "asphalt", [{"values": ["is_bridge"], "between": [0.2, 0.5]}], [{"value": 7.5, "between": None}], 4)
    assert got[1][:4] == (None, "other", None, None)
    assert overture_check.lost(con, old, new) == {"rows": 2}


def test_a_line_without_length_is_no_shape(tmp_path):
    con = connect()
    old, new = tmp_path / "old.parquet", tmp_path / "new.parquet"
    src = table(con, old, "road_attributes", [{"lanes": "2", "lanes_original": "'2'", "geometry": "ST_GeomFromText('LINESTRING(1 1, 1 1)')", "flags": "['geometry_missing']"}, {"surface": "'asphalt'"}])
    overture.write(con, overture.select(con, src), new, {})
    assert con.execute(f"select geometry is null, typeof(geometry) from read_parquet({lit(new)})").fetchall() == [(True, "GEOMETRY('EPSG:4326')"), (False, "GEOMETRY('EPSG:4326')")]
    assert overture_check.lost(con, old, new) == {"rows": 2}


def test_a_direction_that_no_column_gives_is_unknown(tmp_path):
    con = connect()
    old, new = tmp_path / "old.parquet", tmp_path / "new.parquet"
    overture.write(con, overture.select(con, table(con, old, "speed_limits", [LIMIT | {"direction": "null"}, LIMIT])), new, {})
    assert con.execute(f"select direction, speed_limits[1].\"when\" from read_parquet({lit(new)})").fetchall() == [("unknown", None), ("both", None)]
    assert overture_check.lost(con, old, new) == {"rows": 2}


def test_the_total_of_both_sides_is_not_this_sides_number(tmp_path):
    con = connect()
    old, new = tmp_path / "old.parquet", tmp_path / "new.parquet"
    side = {"lanes": "4", "lanes_original": "'4.0'", "lanes_one_direction": "2", "lanes_one_direction_original": "'2'"}
    overture.write(con, overture.select(con, table(con, old, "road_attributes", [side, side | {"flags": f"['{overture.TOTAL}']"}])), new, {})
    assert con.execute(f"select lane_count, lane_count_original, lane_count_one_direction from read_parquet({lit(new)})").fetchall() == [(4, "4.0", 2), (None, "4.0", 2)]
    assert overture_check.lost(con, old, new) == {"rows": 2}


def test_a_one_way_line_takes_the_lanes_of_its_only_direction(tmp_path):
    con = connect()
    old, new = tmp_path / "old.parquet", tmp_path / "new.parquet"
    ahead, back = {"lanes_forward": "3", "lanes_forward_original": "'3'"}, {"lanes_backward": "2", "lanes_backward_original": "'2'"}
    rows = {(3, 0): ahead | {"direction": "'forward'", "road_type": "'one_way'"}, (2, 1): back | {"direction": "'backward'", "road_type": "'ramp'"}, (3, 2): ahead | {"road_type": "'one_way'"}, (2, 3): back | {"direction": "'backward'"},
            (None, 4): ahead | back | {"direction": "'forward'", "road_type": "'one_way'"},  # two numbers are never added up
            (None, 5): ahead | {"direction": "'forward'", "road_type": "'two_way'"}, (None, 6): back | {"direction": "'backward'", "road_type": "'non_inventory_direction'"},  # drawn once: the other direction is not known
            (None, 7): ahead | {"direction": "'forward'", "road_type": "'one_way'", "flags": f"['{overture.TOTAL}']"}, (None, 8): ahead | {"road_type": "'two_way'"}, (None, 9): ahead | {"direction": "'unknown'"},
            (None, 10): ahead | {"direction": "'forward'", "lanes_original": "'99'", "flags": "['lanes_out_of_range']"}, (None, 11): {"lanes_forward": "0", "lanes_forward_original": "'0'", "direction": "'forward'"},
            (4, 12): ahead | {"lanes": "4", "lanes_original": "'4'", "direction": "'forward'"}}
    overture.write(con, overture.select(con, table(con, old, "road_attributes", list(rows.values()))), new, {})
    assert [n for n, in con.execute(f"select lane_count from read_parquet({lit(new)}) order by sources[1].record_id::int").fetchall()] == [n for n, _ in rows]
    assert overture_check.lost(con, old, new) == {"rows": len(rows)}  # and the way back leaves `lanes` empty again
    from rst import release
    con.execute(f"create table flat as select * replace (1000 as length_m, case when source_record_id = '0' then ['lanes_forward_one_value'] else flags end as flags) from read_parquet({lit(old)})")
    has = release.attribute_km(con, "flat", "length_m")[0]["lane_count"]  # the index counts the same rows, and the warning goes with the number
    assert (has["rows"], has["km_not_suspected"]) == (5, 4)


def test_every_flag_that_sounds_like_a_default_or_an_error_is_ruled_on():
    from rst import release
    fine = {"differs_from_general_limit"}  # it says the contrary
    elsewhere = {"place_doubtful", "measured_date_implausible", "lane_count_doubtful", "surface_doubtful", "lane_width_doubtful"}  # about the place and the date, not the value; about lanes and surface, which have rules of their own (NO_LANE_COUNT, NO_SURFACE); about the width of one lane, which has no column of Overture's
    elsewhere |= {"paved_width_doubtful"}  # about a width: kept out of width_rules, test_a_doubtful_width_stays_plain
    elsewhere |= {"path_likely"}  # Sweden's widths without a speed limit: about the kind of way, not about the width, which is the publisher's
    elsewhere |= {"value_doubtful"}  # only in restrictions and clearances, which have no Overture form yet (limits.py). When they get one, such a number must stay out of access_restrictions
    elsewhere |= {"heavy_share_filled_in_likely"}  # about the share of lorries, not the volume; Overture has no column for either
    elsewhere |= {"section_of_other_road_likely"}  # only in controls, which have no Overture form (controls.py)
    elsewhere |= {"median_doubtful", "lane_count_doubled_likely", "shoulder_sides_exchanged_likely"}  # about one value of road_attributes that has no column of Overture's; the number of lanes stays, with the flag
    alike = {f for f in release.meanings(release.REPO) if "<" not in f and re.search("default|likely|doubt|suspect|general|error|implausible", f)}
    assert alike - fine - elsewhere - set(overture.NOT_SET_HERE) == set(), "put the flag into NOT_SET_HERE, or here with the reason"
    assert set(overture.NOT_SET_HERE.values()) <= set(overture.WHY) and set(overture.FILLED_IN) <= {k.removeprefix("<name>_") for k in release.OF_ONE_VALUE}


@pytest.mark.parametrize("flag", overture.NOT_SET_HERE)
def test_a_flag_on_the_list_keeps_the_limit_out(flag, tmp_path):
    con = connect()
    src = table(con, tmp_path / "a.parquet", "speed_limits", [LIMIT | {"basis": b, "flags": f"['unusual_step', '{flag}']"} for b in ("'unknown'", "'posted'")])
    assert con.execute(f"select speed_limits, not_in_overture_form, speed_limit from ({overture.select(con, src)})").fetchall() == [(None, overture.NOT_SET_HERE[flag], 50)] * 2


def test_a_surface_that_was_probably_filled_in_stays_plain(tmp_path):
    con = connect()
    src = table(con, tmp_path / "a.parquet", "road_attributes", [{"surface": "'asphalt'", "paved_width_m": "7", "flags": f} for f in ("['lanes_one_value']", "['surface_one_value', 'paved_width_suspected_default']")])
    assert con.execute(f"select road_surface is not null, width_rules is not null, surface, paved_width_m from ({overture.select(con, src)})").fetchall() == [(True, True, "asphalt", 7), (False, False, "asphalt", 7)]


def test_the_width_from_edge_to_edge_goes_before_the_paved_one(tmp_path):
    con = connect()
    src = table(con, tmp_path / "a.parquet", "road_attributes", [{"road_width_m": w, "paved_width_m": "7", "carriageway_width_m": "6", "flags": f} for w, f in (("9", "[]"), ("null", "[]"), ("9", "['road_width_suspected_default']"))])
    assert [r[0] and r[0][0]["value"] for r in con.execute(f"select width_rules from ({overture.select(con, src)})").fetchall()] == [9, 7, 7]
    src = table(con, tmp_path / "b.parquet", "road_attributes", [{"carriageway_width_m": "6"}])
    assert con.execute(f"select width_rules from ({overture.select(con, src)})").fetchall() == [(None,)]  # without its shoulders it is not Overture's width


def test_the_width_of_the_land_is_never_overtures_width(tmp_path):
    con = connect()
    src = table(con, tmp_path / "b.parquet", "road_attributes", [{"width_unspecified_m": "6", "lanes": "2", "flags": "['lanes_directions_not_stated']"}])
    assert con.execute(f"select width_rules, width_unspecified_m, lane_count, quality_flags from ({overture.select(con, src)})").fetchall() == [(None, 6, 2, ["lane_count_directions_not_stated"])]  # as published, beside Overture's columns
    src = table(con, tmp_path / "a.parquet", "road_attributes", [{"road_reserve_width_m": "20.12"}, {"road_reserve_width_m": "20.12", "paved_width_m": "7"}])
    assert con.execute(f"select width_rules[1].value, road_reserve_width_m from ({overture.select(con, src)}) order by paved_width_m nulls first").fetchall() == [(None, 20.12), (7, 20.12)]


def test_a_doubtful_width_stays_plain(tmp_path):
    con = connect()
    src = table(con, tmp_path / "a.parquet", "road_attributes", [{"paved_width_m": "6", "flags": "['paved_width_doubtful']"}, {"paved_width_m": "7", "flags": "['lanes_doubtful']"}])
    assert con.execute(f"select width_rules[1].value, paved_width_m from ({overture.select(con, src)}) order by 2").fetchall() == [(None, 6), (7, 7)]


def test_doubtful_lanes_and_two_kinds_of_surface_stay_plain(tmp_path):
    con = connect()
    old, new = tmp_path / "old.parquet", tmp_path / "new.parquet"
    flags = ("surface_layers_disagree", "surface_from_the_road_type", "lanes_doubtful", "surface_doubtful")
    src = table(con, old, "road_attributes", [{"surface": "'asphalt'", "lanes": "10", "lanes_original": "'10'", "flags": f"['{f}']"} for f in flags])
    overture.write(con, overture.select(con, src), new, {})
    assert con.execute(f"select road_surface[1].value, surface, lane_count, lane_count_original from read_parquet({lit(new)}) order by sources[1].record_id").fetchall() == [
        (None, "asphalt", 10, "10"), (None, "asphalt", 10, "10"), ("asphalt", "asphalt", None, "10"), (None, "asphalt", 10, "10")]
    assert overture_check.lost(con, old, new) == {"rows": 4}


def test_a_join_stops_the_writing(tmp_path):
    con = connect()
    con.execute("create temp table a as select 1 as x")
    with pytest.raises(ValueError, match="another order"):
        overture.write(con, "select a.x from a join a b using (x)", tmp_path / "a.parquet", {})


def test_texts_name_the_new_columns():
    assert overture.in_new_names("see `lanes` and `road_name`, `basis` stays, lanes too") == "see `lane_count` and `names.primary`, `basis` stays, lanes too" and overture.in_new_names(None) is None


def test_no_join_so_the_rows_keep_their_order(tmp_path):
    con = connect()
    for name, rows in (("speed_limits", LIMITS), ("road_attributes", [{"surface": "'asphalt'"}])):
        src = table(con, tmp_path / f"{name}.parquet", name, rows)
        assert "JOIN" not in con.execute("explain " + overture.select(con, src)).fetchall()[0][1].upper()


def test_a_file_that_is_too_large_is_packed_tighter(tmp_path):
    con = overture.connect()
    sql = "select i, md5((i % 5000)::varchar) || md5((i % 700)::varchar) as text from range(40000) t(i)"
    sizes = {}
    for name, largest in (("as always", None), ("fits", 10**9), ("too large", 1)):
        overture.write(con, sql, tmp_path / name, {"source_id": "xx"}, largest)
        sizes[name] = (tmp_path / name).stat().st_size
        assert con.execute(f"select * from read_parquet({lit(tmp_path / name)})").fetchall() == con.execute(sql).fetchall()
    assert sizes["too large"] < sizes["as always"] == sizes["fits"]


def test_every_flag_goes_out_under_the_name_of_its_column_and_comes_back():
    from rst import attributes, release
    con = connect()
    ours = [f"{b}_{e}" for b in map(attributes.base, attributes.ATTRIBUTES) for e in ("one_value", "suspected_default", "out_of_range", "unknown_code", "not_believed")]
    ours += ["lanes_doubtful", "lanes_directions_not_stated", "lanes_change_along_stretch", "lanes_doubled_likely", "aadt_combination_not_believed", overture.TOTAL, "given_to_group"]
    out, back = con.execute(f"select {overture.flags_out('x')}, {overture.flags_back(overture.flags_out('x'))} from (select {ours} as x)").fetchone()
    assert out == [overture.flag(f) for f in ours] and back == ours and not [f for f in out if f.startswith("lanes_")] and "lane_count_total_of_both_sides" in out
    assert con.execute(f"select {overture.flags_out('null::varchar[]')}, {overture.flags_back('null::varchar[]')}").fetchone() == (None, None)
    assert not [f for f in release.meanings(release.REPO) if f.startswith("lanes_")] and overture.flag("lanes_effective_date") == "lanes_effective_date"  # a key of `extra`, no flag
