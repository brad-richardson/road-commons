"""Numbers about every table of an edition, and what changed since the one before."""
import json, shutil

import pytest

pytest.importorskip("shapely")
from rst import attributes, overture_form, quality, quality_pairs, release
from rst.convert import connect
from tests.test_overture import LIMIT, table as made_table
from tests.test_provenance import con, done  # noqa: F401  (fixtures)
from tests.test_release import released  # noqa: F401


@pytest.fixture
def run(released, tmp_path, monkeypatch):  # noqa: F811
    home, data = released
    monkeypatch.setenv("RST_DATA", str(data))
    monkeypatch.setattr(quality_pairs, "LEAST", 1)

    def go(*args, base="none"):
        code = quality.main([*map(str, args), "--repo", str(tmp_path / "repo"), "--base", str(tmp_path / base)])
        return code, {n: quality.read_csv((tmp_path / args[args.index("--to") + 1]) / f"{n}.csv") for n in ("metrics", "values", "index_check", "pairs", "changes")}
    return home, data, go


def test_an_edition_is_measured_from_its_files_and_from_out(run, tmp_path, capsys):
    home, data, go = run
    code, got = go(home, "--to", tmp_path / "a")
    assert code == 0 and [(r["id"], r["country"], r["rows"], r["rows_with_value"], r["dup_row_key"], r["note"]) for r in got["metrics"]] == [("aa", "xx", "2", "2", "0", ""), ("bb", "xx", "2", "2", "0", "")]
    assert got["index_check"] == [] and got["changes"] == [] and "nothing to compare with" in capsys.readouterr().out
    index = quality.read_csv(home / "index.csv")
    assert [float(r["km"]) for r in got["metrics"]] == [float(r["km"]) for r in index]
    pairs = got["pairs"]
    assert {(p["a"].split("__")[0], p["b"].split("__")[0], p["value"], p["equal"], p["ratio_median"], p["at_1"]) for p in pairs} == {("aa", "bb", "limit_kmh", "1.0", "1.0", "1.0"), ("bb", "aa", "limit_kmh", "1.0", "1.0", "1.0")}
    shutil.rmtree(home / "open")  # only the index is here: the tables are made from out/
    code, again = go(home / "index.csv", "--to", tmp_path / "b", base="a")
    assert code == 0 and again["changes"] == [] and again["index_check"] == []
    assert [{k: v for k, v in r.items() if k != "dup_row_key"} for r in again["metrics"]] == [{k: v for k, v in r.items() if k != "dup_row_key"} for r in got["metrics"]]
    code, whole = go("--converted", "--to", tmp_path / "c")
    assert code == 0 and [r["id"] for r in whole["metrics"]] == ["aa", "bb", "cc"]  # also the one that is only prepared


def test_an_index_that_says_something_else_is_found(run, tmp_path):
    home, _, go = run
    rows = quality.read_csv(home / "index.csv")
    rows[0] |= {"rows_with_value": "3", "km": "99"}
    quality.write_csv(home / "index.csv", rows)
    _, got = go(home, "--to", tmp_path / "a")
    assert {(r["id"], r["what"], r["index"], r["rows_say"]) for r in got["index_check"] if r["what"] == "rows_with_value"} == {("aa", "rows_with_value", '"3"', "2")}
    assert "km" in got["metrics"][0]["note"] and got["metrics"][1]["note"] == "" and got["changes"][0]["kind"] == "fault"


def test_a_table_that_is_nowhere_does_not_hide_the_others(run, tmp_path):
    home, data, go = run
    shutil.rmtree(home / "open/europe/xx/countrywide/aa"), shutil.rmtree(data / "out/aa")
    code, got = go(home, "--to", tmp_path / "a")
    assert code == 1 and [bool(r["note"]) for r in got["metrics"]] == [True, False] and got["changes"][0]["why"] == "not measured"


class NoOutline:
    def outside(self, part):
        return {}


def of(con, tmp_path, theme, rows):  # noqa: F811
    old = made_table(con, tmp_path / "old.parquet", theme, rows)
    return quality.measure(con, overture_form.select(con, old), {"id": "xx_test", "country": "ca", "state": "qc", "theme": theme}, NoOutline(), 2026)


def test_faults_inside_a_table(tmp_path):
    con = connect()
    both = {"paved_width_m": "7", "carriageway_width_m": "7", "surface": "'asphalt'", "shoulder_width_left_m": "1", "shoulder_width_right_m": "1", "length_m": "111.3", "year": "2030"}
    t = of(con, tmp_path, "road_attributes", [both | {"lanes": str(1 + i % 3)} for i in range(250)] + [{"surface": "'tar'", "length_m": "50"}])["table"]
    assert t["equal_columns"] == "carriageway_width_m = paved_width_m 1.00"  # both shoulders are no news
    assert t["one_value"].split("; ") == ["carriageway_width_m = 7.0", "paved_width_m = 7.0", "shoulder_width_right_m = 1.0", "shoulder_width_left_m = 1.0"]
    assert json.loads(t["words_not_allowed"]) == {"surface": {"tar": 1}} and (t["years_future"], t["length_off"], t["dup_exact"]) == (250, 1, 247)
    t = of(con, tmp_path, "speed_limits", [LIMIT, LIMIT | {"direction": "null"}, LIMIT | {"basis": "null"}])
    assert (t["table"]["null_direction"], t["table"]["null_basis"]) == (0, 1)  # the release writes `unknown`
    assert t["values"][0]["median"] == 50 and t["values"][0]["mode_share"] == 1


ROW = {"id": "us_xx_2025", "country": "us", "state": "tx", "theme": "road_attributes", "note": "", "rows": "1000", "rows_with_value": "900", "km": "500", "words_not_allowed": "", "one_value": "", "equal_columns": "",
       "dup_exact": "20", "lane_width_m.share": "0.5", "lane_width_m.median": "3.6", "lane_width_m.p99": "4.5"}


@pytest.mark.parametrize("now,want", [
    ({}, []), ({"km": "530", "dup_exact": "25", "lane_width_m.median": "3.5"}, []),
    ({"km": "400"}, [("changed", "km")]), ({"rows_with_value": "0"}, [("changed", "rows_with_value")]),
    ({"dup_exact": "200"}, [("fault", "dup_exact")]), ({"years_future": "3"}, [("fault", "years_future")]),
    ({"lane_width_m.median": "11.8"}, [("fault", "lane_width_m"), ("changed", "lane_width_m")]), ({"lane_width_m.share": "0.1"}, [("changed", "lane_width_m")]),
    ({"one_value": "lane_width_m = 3.6"}, [("fault", "")]), ({"words_not_allowed": '{"surface": {"tar": 1}}'}, [("fault", "")]), ({"note": "Error x"}, [("fault", "")]),
    ({"id": "us_yy"}, [("new", "km"), ("fault", "dup_exact"), ("gone", "km")])])
def test_what_is_new_or_changed_much(now, want):
    assert [(c["kind"], c["column"]) for c in quality.compare([ROW | now], [ROW])] == want


def test_a_source_of_a_new_year_is_held_against_the_last_one():
    assert quality.compare([ROW | {"id": "us_xx_2026"}], [ROW]) == []
    both = [ROW, ROW | {"id": "us_xx_2024", "km": "100"}]  # HPMS has three years in one edition, each held against itself
    assert quality.compare(both, both) == [] and [(c["kind"], c["id"]) for c in quality.compare(both[:1], both)] == [("gone", "us_xx_2024")]
    known = ROW | {"equal_columns": "lane_width_m = paved_width_m 0.61", "lane_width_m.median": "11.8"}
    assert quality.compare([known | {"equal_columns": "lane_width_m = paved_width_m 0.93"}], [known]) == []  # looked at once already


PAIR = {"country": "us", "theme": "road_attributes", "value": "lane_width_m", "a": "aa__us__tx__road_attributes", "b": "bb_2025__us__tx__road_attributes", "compared": "400", "equal": "0.9", "at_1": "0.9", "at_2": "0.01", "at_3.281": "0"}


def test_pairs_that_disagree():
    assert quality.compare_pairs([PAIR], [PAIR]) == [] == quality.compare_pairs([PAIR | {"b": PAIR["b"].replace("2025", "2026")}], [PAIR]) == quality.compare_pairs([PAIR], [])
    feet = PAIR | {"equal": "0.02", "at_1": "0.02", "at_3.281": "0.9"}
    (found,) = quality.compare_pairs([feet], [PAIR])
    assert found["kind"] == "pair" and "90% of b are 3.281 times a" in found["why"] and quality.compare_pairs([feet], [feet]) == []
    assert quality.compare_pairs([PAIR | {"equal": "0.7"}], [PAIR])[0]["kind"] == "changed" and quality.compare_pairs([feet | {"compared": "30"}], [PAIR]) == []


def test_agreement():
    assert quality_pairs.agree("aadt", 1000, 1090) and not quality_pairs.agree("aadt", 1000, 2000)
    assert quality_pairs.agree("limit_kmh", 88.5, 88) and not quality_pairs.agree("lane_count", 2, 3) and quality_pairs.agree("surface", "asphalt", "asphalt") and not quality_pairs.agree("lane_width_m", 3.6, 4)


def test_lines_across_and_far_away_are_no_partner(tmp_path):
    """Table a has a road to the east; b has the same road with half the lanes, a crossing road at its middle, and one 30 m beside."""
    con, line = connect(), lambda *p: "ST_GeomFromText('LINESTRING(" + ", ".join(f"{x} {y}" for x, y in p) + ")')"
    sql = {}
    for name, rows in (("a", [("4", line((0, 0), (0.01, 0)))]), ("b", [("9", line((0.005, -0.001), (0.005, 0.001))), ("2", line((0, 0.00005), (0.01, 0.00005))), ("8", line((0, 0.0003), (0.01, 0.0003)))])):
        src = made_table(con, tmp_path / f"{name}.parquet", "road_attributes", [{"lanes": n, "lanes_original": f"'{n}'", "length_m": "1000", "geometry": g, "source_id": f"'{name}'"} for n, g in rows])
        sql[name] = overture_form.select(con, src)

    class Given:
        def sql(self, r):
            return sql[r["id"]]
    index = [{"id": n, "country": "ca", "state": "qc", "theme": "road_attributes", "shape": "lines"} for n in "ab"]
    results = {quality.key(r): quality.measure(con, sql[r["id"]], r, NoOutline(), 2026) | {"stamp": "x"} for r in index}
    quality_pairs.LEAST, least = 1, quality_pairs.LEAST
    try:
        found = {(p["a"][0], p["b"][0], p["value"]): p for p in quality_pairs.run(con, Given(), index, results, tmp_path / "pairs")}
    finally:
        quality_pairs.LEAST = least
    p = found["a", "b", "lane_count"]
    assert (p["compared"], p["equal"], p["ratio_median"], p["at_0.5"], json.loads(p["differ_most"])) == (1, 0, 0.5, 1, [[4, 2, 1]]) and 5 < p["median_m_apart"] < 6


def test_the_base_is_there_and_small():
    size = sum((quality.BASE / f"{n}.csv").stat().st_size for n in ("metrics", "pairs"))
    metrics, pairs = (quality.read_csv(quality.BASE / f"{n}.csv") for n in ("metrics", "pairs"))
    assert size < 2e6 and len(metrics) > 900 and len(pairs) > 400 and set(pairs[0]) == set(quality_pairs.COLUMNS) and not [c for c in quality.OUGHT_TO_BE_NONE if c not in metrics[0] and c != "dup_row_key"]
    assert {c["why"] for c in quality.compare(metrics, metrics)} <= {"see index_check.csv"} and quality.compare_pairs(pairs, pairs) == []


def test_every_value_that_a_release_can_have_is_measured():
    assert {overture_form.RENAMED.get(a, a) for a in attributes.ATTRIBUTES} == {*quality.NUM["road_attributes"], *quality.WORD["road_attributes"]} and set(quality.NUM) == set(release.THEMES)
