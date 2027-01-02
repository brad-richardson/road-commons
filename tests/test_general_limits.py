"""The general limits of the US states by kind of road: rst/us_general_limits.csv and the test of a row of HPMS against it."""
import csv, gzip, pathlib

import duckdb, pytest, yaml

from rst import convert, general_limits as G, provenance, release

REPO = pathlib.Path(__file__).resolve().parents[1]


def test_table_is_current_and_every_rule_stands_in_defaults():
    assert G.FILE.read_text(encoding="utf-8") == G.text()
    with open(G.LAWS, newline="", encoding="utf-8") as f: laws = {(r["division"], r["limit"], r["section"], r["url"]) for r in csv.DictReader(f)}
    before = {(s, limit) for (s, _, _), (limit, _) in G.BEFORE.items()}
    for r in G.rows():
        assert r["section"] and r["url"].startswith("http") and r["read_on"] and set(r["classes"].split()) <= set(G.ALL.split()) and r["unit"] == "mph"
        assert (r["state"], r["limit"], r["section"], r["url"]) in laws or r["until"] and (r["state"], r["limit"]) in before


ROAD = dict.fromkeys(G.FACTS) | {"year_record": "2024"}


@pytest.mark.parametrize("state, limit, facts, may", [
    ("US-OK", 55, {"f_system": "5"}, True),  # a county road, as far as we know
    ("US-OK", 55, {"f_system": "5", "route_signing": "4"}, False), ("US-OK", 55, {"f_system": "5", "ownership": "1"}, False), ("US-OK", 65, {"f_system": "5"}, False),
    ("US-LA", 70, {"f_system": "1"}, True), ("US-LA", 55, {"f_system": "1"}, False), ("US-LA", 65, {"f_system": "3"}, True), ("US-LA", 65, {"f_system": "3", "median_type": "1"}, False),
    ("US-NC", 35, {"f_system": "3"}, True), ("US-NC", 25, {"f_system": "7"}, False), ("US-NC", 25, {"f_system": "7", "year_record": "2026"}, True),  # 25 is the law since December 2026
    ("US-IA", 55, {"f_system": "4"}, True), ("US-IA", 60, {"f_system": "4"}, False), ("US-IA", 60, {"f_system": "4", "year_record": "2027"}, True), ("US-IA", 55, {"f_system": "4", "year_record": "2027"}, False),
    ("US-MN", 70, {"f_system": "1", "urban_id": "99999"}, True), ("US-MN", 70, {"f_system": "1", "urban_id": "57628"}, False), ("US-MN", 65, {"f_system": "1", "urban_id": "57628"}, True),
    ("US-NY", 25, {"f_system": "7", "stateid": "36", "county_id": "61"}, True), ("US-NY", 25, {"f_system": "7", "stateid": "36", "county_id": "1"}, False),
    ("US-WY", 70, {"f_system": "3", "ownership": "2"}, False), ("US-WY", 70, {"f_system": "3", "route_signing": "6"}, False), ("US-WY", 70, {"f_system": "3"}, True),
    ("US-AL", 35, {"f_system": "7", "surface_type": "6"}, False), ("US-AL", 35, {"f_system": "7", "surface_type": "1"}, True), ("US-PR", 55, {"f_system": "3"}, False)])
def test_a_fact_rules_out_and_a_gap_does_not(state, limit, facts, may):
    con = duckdb.connect()
    row = ROAD | facts | {"speed_limit": str(limit)}
    con.execute("create table r as select " + ", ".join(f"{'null' if v is None else repr(v)}::varchar as {k}" for k, v in row.items()))
    assert con.execute(f"select {G.general(state)} from r").fetchone()[0] is may


def test_converter_adds_the_column_and_keeps_every_row():
    con = duckdb.connect()
    con.execute("create view raw as select * from (values ('a', '5', null, '55', '40'), ('b', '5', '4', '55', '40'), ('c', '5', null, '55', null), ('d', null, null, null, '40')) t(objectid, f_system, route_signing, speed_limit, stateid)")
    G.prepare(con, {}, "US-OK", None)
    assert con.execute("select objectid, may_be_general from raw order by 1").fetchall() == [("a", True), ("b", False), ("c", True), ("d", False)]


def of_live(monkeypatch, mode, name):
    monkeypatch.setattr(G, "LIVE", mode)
    return provenance.config(REPO / f"pipelines/{name}.yaml")


@pytest.mark.parametrize("name, before", [("us_fhwa_hpms_2025", ["rst.grouped"]), ("us_fhwa_hpms_2024", [])])
def test_the_switch_puts_the_flag_and_the_second_converter_into_the_config_or_leaves_no_trace(monkeypatch, name, before):
    off, on = of_live(monkeypatch, "off", name), of_live(monkeypatch, "beside", name)
    asked = yaml.safe_load((REPO / f"pipelines/{name}.yaml").read_text())
    assert asked.pop("general_flag") and off == asked | {"prepared": False}
    assert [m.__name__ for m in convert.converters(off)] == before and [m.__name__ for m in convert.converters(on)] == [*before, "rst.general_limits"]
    assert on["tables"]["speed_limits"]["flags"].pop("may_be_general_limit") == "may_be_general" and "may_be_general" not in str(on["tables"].get("traffic"))
    if not off["tables"]["speed_limits"].get("flags"): on["tables"]["speed_limits"].pop("flags")
    assert on.pop("general_facts") == f"{name}_attributes" and on.pop("converter") and on == {k: v for k, v in off.items() if k != "converter"}


def test_hpms_2022_has_the_flag_whatever_the_switch_says(monkeypatch):
    a, b = (of_live(monkeypatch, mode, "us_fhwa_hpms_2022") for mode in ("off", "left_out"))
    assert a == b and a["converter"] == "rst.general_limits"
    with pytest.raises(ValueError): of_live(monkeypatch, "yes", "us_fhwa_hpms_2025")


def test_after_another_converter_with_facts_from_a_second_download(tmp_path):
    con = duckdb.connect()
    con.execute("create view as_published as select * from (values ('a', '5', '65', '1'), ('b', '5', '65', '1'), ('c', '5', '65', '1'), ('c', '5', '65', '1')) t(shapeid, f_system, speed_limit, stateid)")
    con.execute("create view raw as select *, 1 as grouped from as_published")  # as rst.grouped leaves it
    folder = tmp_path / "us_fhwa_hpms_2025_attributes/US-AL"
    folder.mkdir(parents=True)
    (folder / "state.json").write_text('{"done": true, "pages": 1}')
    with gzip.open(folder / "p00001.csv.gz", "wt") as f: f.write("shapeid,f_system,through_lanes\na,5,2\nb,5,4\n")
    cfg, pages = {"general_facts": "us_fhwa_hpms_2025_attributes"}, [str(tmp_path / "us_fhwa_hpms_2025/US-AL/p00001.csv.gz")]
    G.prepare(con, cfg, "US-AL", pages)
    assert con.execute("select shapeid, may_be_general, grouped from raw order by 1").fetchall() == [("a", False, 1), ("b", True, 1), ("c", True, 1), ("c", True, 1)]  # 65 is the law with four lanes; c is not in the second download
    (folder / "state.json").write_text('{"done": false, "pages": 1}')
    with pytest.raises(SystemExit): G.facts_file(cfg, "US-AL", pages)


def test_the_sentence_and_the_text_on_the_flag(monkeypatch):
    monkeypatch.setattr(G, "LIVE", "off")
    assert G.sentence(388_772) == ""
    text = release.meanings(REPO)["may_be_general_limit"]
    assert "but not this flag" in text
    monkeypatch.setattr(G, "LIVE", "beside")
    said = G.sentence(388_772)
    assert "about 389,000 km" in said and len(said.split()) < 30 and G.sentence(0) == ""
    assert "2022" not in (now := release.meanings(REPO)["may_be_general_limit"]) and "but not this flag" not in now and "general_limit_likely" in now
