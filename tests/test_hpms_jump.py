"""The test that stops a release of HPMS when volumes on small roads appear all at once, as Puerto Rico's did in 2025."""
import csv, json

import pytest, yaml

from rst import hpms_jump as jump, provenance
from rst.convert import connect

SOURCE = "us_fhwa_hpms_2031"


@pytest.fixture
def look(tmp_path):
    """look(local rows, date of the large roads, extra lists of release_known.yaml): what is said about a state with 1,000 km of local roads, of which 100 km had a volume the year before."""
    con, file = connect(), tmp_path / "jump.csv"
    file.write_text("release,state,class,rows,values,km\n2030,US-XX,local,100,90,100.0\n2030,US-XX,minor_arterial,100,90,100.0\n")
    (tmp_path / "rst").mkdir()
    (tmp_path / "totals.json").write_text(json.dumps({"rows": [{"area": "US-XX", "class": "7", "length": 1000 / 1.609344}]}))

    def run(km=900, grouped="false", day="date '2031-01-01'", large="2010 + i % 20", source=SOURCE, **known):
        (tmp_path / "rst/release_known.yaml").write_text(yaml.safe_dump(known))
        con.execute(f"""copy (select 'US-XX' as area, 'local' as functional_class, 50 + i as aadt, {day} as measured_date, 1000.0 as length_source_m, if({grouped}, ['given_to_group'], []::varchar[]) as flags from range({km}) t(i)
            union all select 'US-XX', 'interstate', 9000 + i, make_date({large}, 1, 1), 1000.0, [] from range(100) t(i)
            union all select 'US-XX', 'minor_arterial', 900 + i, make_date(2010 + i % 20, 1, 1), 1000.0, [] from range(100) t(i)) to '{tmp_path}/US-XX.parquet' (format parquet)""")
        return jump.problems(source, [tmp_path / "US-XX.parquet"], con, tmp_path / "totals.json", tmp_path, file)
    return run


def test_all_signs_stop_it(look):
    (text,), notes = look()
    assert "US-XX local: volumes on 900 km, 100 km the year before; 100% of the km have a value of their own, 100% have one date (5% of the large roads do), and 90%" in text and notes == []
    assert look(km=700)[0]  # not nearly all roads, but one day, which the large roads do not have
    assert look(large="2031")[0]  # one date for every road says nothing, but nearly all roads have a volume at once


def test_fewer_signs_are_a_remark(look):
    for case in (dict(grouped="i % 3 > 0"), dict(km=700, large="2031"), dict(km=700, day="make_date(2010 + i::int % 20, 1, 1)")):
        bad, (note,) = look(**case)
        assert bad == [] and "not with all signs" in note
    assert look(km=250) == look(km=550) == ([], [])  # less than three times as much, or less than 500 km more


def test_left_out_or_explained_rows_do_not_stop_it(look):
    rule = {"source": SOURCE, "area": "US-XX", "theme": "traffic", "rows": "functional_class = 'local'", "name": "x", "reason": "x"}
    assert look(leave_out=[rule]) == ([], [])
    assert look(leave_out=[rule | {"theme": "speed_limits"}])[0]
    bad, (note,) = look(volume_jumps=[{"source": SOURCE, "area": "US-XX", "class": "local", "reason": "the state's own counts, by its letter"}])
    assert bad == [] and "explained" in note


def test_only_a_release_with_a_year_before_is_compared(look):
    assert look(source="us_fhwa_hpms_2030") == look(source="uk_dft_aadf") == ([], [])  # the oldest one, and no HPMS
    assert "no numbers of HPMS 2032" in look(source="us_fhwa_hpms_2033")[0][0]


def test_puerto_rico_would_have_been_found():
    """With the numbers of the two releases, and what was left out for it."""
    old, whole = jump.before(2024), {("US-PR", "local"): 27826.0}
    row = {"state": "US-PR", "class": "local", "rows": 207190, "values": 5471, "km": 27825.5, "single": 0.97, "one_day": 0.96, "large_one_day": 0.2}
    assert [c for *_, c in jump.findings([row], old, whole)] == [True]
    assert "area = 'US-PR'" in jump.left_out("us_fhwa_hpms_2025")
    kept = {(r["state"], r["class"]) for r in csv.DictReader(jump.FILE.open()) if r["release"] == "2025"}
    assert ("US-PR", "local") not in kept  # so that they are found again next year


def test_publish_check_asks_it(monkeypatch, tmp_path):
    monkeypatch.setattr(jump, "problems", lambda source, *_: ([f"jump in {source}"], ["remark"]))
    cfg = {"id": SOURCE, "tables": {"traffic": {}}, "areas": [], "fetch": {"url": "https://example.org"}}
    monkeypatch.setattr(provenance.robots, "problems", lambda *_: ([], []))
    bad, notes = provenance.publish_problems(cfg, None, [], tmp_path, tmp_path)
    assert f"jump in {SOURCE}" in bad and "remark" in notes
