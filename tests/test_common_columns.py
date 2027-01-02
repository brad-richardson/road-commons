"""The share of heavy vehicles and the year of the count in released volumes: what fills them, what leaves them empty, and what the papers say."""
import re

import pytest, yaml

from rst import common_columns as common, overture_check, overture_form, release
from rst.convert import connect
from tests.test_overture import table

ENTRIES = common.entries()
KEYS = {"percent", "number", "when", "definition", "words", "read_at", "note", "estimated", "filled_in", "none"}


@pytest.fixture
def con():
    return connect()


def filled(con, monkeypatch, entry, rows, tmp_path):
    """[(share, year, flags)] of rows of a source with this entry."""
    monkeypatch.setattr(common, "entries", lambda: {"xx_test": entry})
    src = table(con, tmp_path / "t.parquet", "traffic", rows)
    c = common.columns("xx_test")
    return con.execute(f"select {c['heavy_share_pct']}, {c['count_year']}, {common.flags('xx_test')} from {src} order by source_record_id::int").fetchall()


def row(aadt="1000", basis="counted", extra="{}", **more):
    return {"aadt": aadt, "basis": f"'{basis}'", "extra": f"'{extra}'"} | more


def test_the_list_is_whole():
    for source, e in ENTRIES.items():
        assert set(e) <= {"heavy_share", "count_year"} and e, source
        h, y = e.get("heavy_share", {}), e.get("count_year", {})
        assert set(h) <= KEYS and len({"percent", "number", "none"} & set(h)) == bool(h), source
        assert set(y) <= {"from", "when", "none"} and len({"from", "none"} & set(y)) == bool(y), source
        assert bool(h.get("definition")) == bool(h.get("read_at")) and not (h.get("definition") and not h.get("words")), f"{source}: a definition needs the publisher's words and where they stand"
        assert (release.REPO / f"pipelines/{source}.yaml").exists(), source


def test_every_source_with_volumes_has_an_entry():
    has = {p.stem for p in (release.REPO / "pipelines").glob("*.yaml") if "traffic" in ((yaml.safe_load(p.read_text()) or {}).get("tables") or {})}
    assert has and has - set(ENTRIES) == set(), "say in rst/common_columns.yaml where the share of heavy vehicles and the year of the count come from, or why there is none"


def test_share(con, monkeypatch, tmp_path):
    x = lambda v: '{"hv": "%s"}' % v
    got = filled(con, monkeypatch, {"heavy_share": {"percent": "extra.hv"}},
                 [row(extra=x(7.126)), row(extra=x(100.1)), row(extra=x(-1)), row(extra=x(0)), row("999", extra=x(0)), row(extra=x("n/a")), row(), row("null", extra=x(5)), row(extra=x(100))], tmp_path)
    assert [g[0] for g in got] == [7.13, None, None, None, 0, None, None, 5, 100]  # never cut to fit; a 0 on a busy road is "not counted"
    assert {g[1] for g in got} == {None}


def test_share_from_a_number(con, monkeypatch, tmp_path):
    x = lambda v, year: '{"hv": "%s", "hv_year": "%s"}' % (v, year)
    got = filled(con, monkeypatch, {"heavy_share": {"number": "extra.hv", "when": "extra.hv_year = year"}},
                 [row(extra=x(50, 2024), year="2024"), row(extra=x(50, 2019), year="2024"), row("0", extra=x(50, 2024), year="2024"), row("null", extra=x(50, 2024), year="2024"), row(extra=x(1001, 2024), year="2024"), row(extra=x(50, ""), year="2024")], tmp_path)
    assert [g[0] for g in got] == [5, None, None, None, None, None]


def test_flags_say_how_sure_the_share_is(con, monkeypatch, tmp_path):
    x = lambda v, e="no": '{"hv": "%s", "e": "%s"}' % (v, e)
    got = filled(con, monkeypatch, {"heavy_share": {"percent": "extra.hv", "estimated": "extra->>'e' = 'yes'", "filled_in": [10]}},
                 [row(extra=x(7)), row(basis="estimated", extra=x(7)), row(basis="unknown", extra=x(7)), row(extra=x(7, "yes")), row(basis="estimated", extra=x(10)), row(basis="estimated", extra=x(700)), row(basis="unknown", extra=x(7), flags="['ferry']")], tmp_path)
    assert [g[2] for g in got] == [[], ["heavy_share_estimated"], ["heavy_share_may_be_estimated"], ["heavy_share_estimated"], ["heavy_share_filled_in_likely"], [], ["ferry", "heavy_share_may_be_estimated"]]
    assert set(common.FLAGS) <= set(release.meanings(release.REPO))


def test_count_year(con, monkeypatch, tmp_path):
    rows = [row(year="2024", measured_date="'2021-05-04'", extra='{"y": "2019"}'), row(basis="estimated", year="2024", measured_date="'1900-01-01'", flags="['measured_date_implausible']", extra='{"y": "0"}')]
    years = lambda e: [g[1] for g in filled(con, monkeypatch, {"count_year": e}, rows, tmp_path)]
    assert years({"from": "extra.y"}) == [2019, None]
    assert years({"from": "year"}) == [2024, None]  # an estimate has no year of a count
    assert years({"from": "measured_date"}) == [2021, None]
    assert years({"none": "nobody says"}) == [None, None]


def test_released_and_back(con, tmp_path):
    """The release adds both columns behind the lorries, keeps the old names in `extra`, and the way back gives the table in out/ as it was."""
    new = tmp_path / "new.parquet"
    old = table(con, tmp_path / "old.parquet", "traffic", [row(basis="unknown", aadt_single_unit="60", aadt_combination="40", year="2025", source_id="'us_fhwa_hpms_2025'", area="'US-IN'"), row(basis="estimated", source_id="'us_fhwa_hpms_2025'", area="'US-IN'")])
    con.execute(f"copy ({overture_form.select(con, old)}) to '{new}' (format parquet)")
    names = list(overture_form.columns_of(con, f"read_parquet('{new}')"))
    assert names[names.index("aadt_combination_trucks") + 1:][:2] == list(common.NEW)
    assert con.execute(f"select heavy_share_pct, count_year, quality_flags from '{new}'").fetchall() == [(10, None, ["heavy_share_may_be_estimated"]), (None, None, [])]
    assert con.execute(f"select aadt_single_unit_trucks, aadt_combination_trucks from '{new}'").fetchall() == [(60, 40), (None, None)]
    assert overture_check.lost(con, tmp_path / "old.parquet", new) == {"rows": 2}


def test_a_source_without_an_entry_still_gets_the_columns():
    assert common.columns("xx_nobody") == {"heavy_share_pct": "(null)::double", "count_year": "(null)::integer"} and common.flags("xx_nobody") == "flags" and common.paper("xx_nobody") == ""


def test_papers():
    for source, e in ENTRIES.items():
        h, said = e.get("heavy_share", {}), common.paper(source)
        assert bool(said) == bool({"percent", "number"} & set(h)), source
        if said:
            assert (common.NOT_STATED in said) != bool(h.get("definition")), source
            assert not h.get("definition") or h["words"] in said and h["read_at"] in said, source
            assert ".." not in said.replace("...", "") and not re.search(release.WORKING, re.sub(r"https?://\S+", "", said)), (source, said)
    assert "Do not compare the shares of two publishers without their definitions" in (release.REPO / "rst/release_fields.md").read_text()
