"""The table road_attributes, made from a page of HPMS as it is in the config."""
import pathlib

import pytest, yaml

from rst import attributes, convert

REPO = pathlib.Path(__file__).resolve().parent.parent
LINE = '"LINESTRING (-71 41, -71 41.0144928)"'  # about 1 mile


@pytest.fixture
def cfg():
    return yaml.safe_load((REPO / "pipelines/us_fhwa_hpms_2025_attributes.yaml").read_text())


def run(cfg, tmp_path, rows, area="US-RI"):
    names = cfg["fetch"]["columns"].split()
    page = tmp_path / "p.csv"
    base = {"stateid": "44", "county_id": "7", "route_id": "R1", "f_system": "7", "facility_type": "2", "year_record": "2025", "sectionlength": "1", "line": LINE}
    page.write_text("\n".join([",".join(names), *(",".join((base | {"shapeid": str(i)} | r).get(n, "") for n in names) for i, r in enumerate(rows, 1))]) + "\n")
    con = convert.connect()
    found = convert.convert_area(con, cfg, area, [str(page)], tmp_path, {})
    path = tmp_path / f"road_attributes/{area}.parquet"
    rel = con.execute(f"select * from read_parquet('{path}')")
    return {r[1]: dict(zip([d[0] for d in rel.description], r)) for r in rel.fetchall()}, found["road_attributes"], attributes.stats(con, path, cfg["tables"]["road_attributes"]["attributes"])


def test_units_words_and_the_publishers_own_text(cfg, tmp_path):
    r = run(cfg, tmp_path, [{"through_lanes": "4", "surface_type": "7", "iri": "95", "iri_d": "2024-10-01T00:00:00.000", "lane_width": "12", "median_type": "6", "median_width": "99", "ownership": "1"}])[0]["1"]
    assert (r["lanes"], r["surface"], r["surface_original"], r["median"], r["direction"]) == (4, "asphalt", "7", "barrier", "both")
    assert r["iri_m_per_km"] == pytest.approx(1.499, abs=0.001) and (r["iri_original"], r["iri_unit"], str(r["iri_date"])) == ("95", "in/mi", "2024-10-01")
    assert (r["lane_width_m"], r["median_width_m"], r["shoulder"], r["shoulder_width_left_unit"]) == (3.658, 30.175, None, None)
    assert '"ownership":"1"' in r["extra"] and r["flags"] == []


def test_what_cannot_be_is_flagged_and_the_rest_of_the_row_stays(cfg, tmp_path):
    r = run(cfg, tmp_path, [{"through_lanes": "24", "surface_type": "12", "access_control": "3"}, {"iri": "4486"}, {"ownership": "1"}])[0]
    assert set(r) == {"1", "2"}  # a row without any of the attributes is left out
    assert (r["1"]["lanes"], r["1"]["lanes_original"], r["1"]["surface"], r["1"]["access_control"]) == (None, "24", None, "none")
    assert r["1"]["flags"] == ["lanes_out_of_range", "surface_unknown_code"] and r["2"]["flags"] == ["iri_out_of_range"]


def test_one_value_on_nearly_all_of_a_class(cfg, tmp_path):
    many = {"through_lanes": "2", "access_control": "3", "sectionlength": "10"}
    rows, found, stats = run(cfg, tmp_path, [many] * 10 + [{"through_lanes": "4", "sectionlength": "0.5"}, {"through_lanes": "4", "f_system": "4", "sectionlength": "10"},
                                                          {"through_lanes": "4", "f_system": "5"}, {"through_lanes": "6", "facility_type": "6", "sectionlength": "50"}])
    assert found == {"lanes": {"7": "2"}}  # not access control, not a single row of class 4 under 20 km, not the other side of the road
    assert "lanes_one_value" in rows["1"]["flags"] and "lanes_one_value" not in rows["11"]["flags"]
    lanes = stats["attributes"]["lanes"]
    assert (round(lanes["ok_km_once"] / 1.609344, 1), round(lanes["ok_km_not_suspect"] / 1.609344, 1), lanes["ok_rows"]) == (111.5, 11.5, 14)


def test_paved_on_a_whole_class_is_not_filled_in_where_the_same_table_has_unpaved_roads(cfg, tmp_path):
    codes = cfg["tables"]["road_attributes"]["attributes"]["surface"]["codes"]
    codes[2], codes[1] = "paved", "unpaved"  # a publisher that says no more than that
    street, track = {"surface_type": "2", "sectionlength": "10"}, {"surface_type": "1", "f_system": "6", "sectionlength": "10"}
    rows, found, _ = run(cfg, tmp_path, [street] * 3 + [track] * 3)
    assert found == {"surface": {"6": "1"}}  # unpaved on every track may be what the class means; paved on every street was seen, since the tracks are told apart
    assert "surface_one_value" not in rows["1"]["flags"] and "surface_one_value" in rows["4"]["flags"]
    assert run(cfg, tmp_path, [street] * 3 + [track])[1] == {"surface": {"7": "2"}}  # under 20 km of unpaved roads: nothing shows that the publisher tells them apart
    codes[2] = "asphalt"
    assert run(cfg, tmp_path, [street] * 3 + [track] * 3)[1] == {"surface": {"7": "2", "6": "1"}}  # one material on a whole class can still be a default


def test_a_side_with_the_lanes_of_both_sides_is_flagged(cfg, tmp_path):
    rows = run(cfg, tmp_path, [{"through_lanes": "4", "dir_through_lanes": "2", "facility_type": t} for t in "126"] + [{"through_lanes": "2", "dir_through_lanes": "2", "facility_type": "6"},
                               {"through_lanes": "4", "facility_type": "6"}, {"through_lanes": "4", "dir_through_lanes": "0", "facility_type": "6"}])[0]
    assert [r for r in rows if "lane_count_total_of_both_sides" in rows[r]["flags"]] == ["1", "3"]  # not a two-way road, not where both agree, not where the side has no number
    assert (rows["3"]["lanes"], rows["3"]["lanes_one_direction"]) == (4, 2)  # the values stay


def test_a_word_that_is_not_ours_stops_the_conversion(cfg, tmp_path):
    cfg["tables"]["road_attributes"]["attributes"]["surface"]["codes"][2] = "bitumen"
    with pytest.raises(ValueError, match="bitumen"):
        run(cfg, tmp_path, [{"through_lanes": "2"}])


def test_a_known_code_can_give_no_value(cfg, tmp_path):
    cfg["tables"]["road_attributes"]["attributes"]["surface"]["codes"][2] = None
    r = run(cfg, tmp_path, [{"surface_type": "2"}, {"surface_type": "12"}])[0]
    assert [(r[i]["surface"], r[i]["surface_original"], r[i]["flags"]) for i in "12"] == [(None, "2", []), (None, "12", ["surface_unknown_code"])]


def test_a_table_the_release_does_not_know_stays_at_home(cfg, tmp_path, monkeypatch):
    """The release would stop with an error if it got such a source; publish-check has to say so first."""
    from rst import provenance, release
    record = provenance.catalogue(REPO)["us_fhwa_hpms_2025_attributes"]
    (tmp_path / "raw").mkdir()
    says = lambda: [b for b in provenance.publish_problems(cfg, lambda area: record, [record], tmp_path / "raw", tmp_path / "out")[0] if "does not know the table road_attributes" in b]
    monkeypatch.setattr(release, "THEMES", {"traffic": "aadt"})
    assert len(says()) == 1
    monkeypatch.setattr(release, "THEMES", {"traffic": "aadt", "road_attributes": "lanes"})
    assert says() == []


def test_a_line_without_length_is_kept_and_flagged(cfg, tmp_path):
    r = run(cfg, tmp_path, [{"through_lanes": "2", "sectionlength": "0.0004", "line": '"LINESTRING (-71 41, -71 41)"'}])[0]["1"]
    assert r["lanes"] == 2 and r["flags"] == ["geometry_missing"]


def test_values_the_publishers_rule_fills_in_are_kept_apart(cfg, tmp_path):
    a = cfg["tables"]["road_attributes"]["attributes"]
    a["lanes"]["suspected_default"] = "ownership = '4'"
    a |= {"lanes_forward": {"value": "peak_lanes", "valid_range": [0, 9]}, "carriageway_width_m": {"value": "lane_width", "unit": "ft", "valid_range": [7, 99]}}
    rows, _, stats = run(cfg, tmp_path, [{"through_lanes": "2", "ownership": "4"}, {"through_lanes": "3", "peak_lanes": "2", "lane_width": "20"}, {"iri": "90", "ownership": "4"}])
    assert [rows[i]["flags"] for i in "123"] == [["lanes_suspected_default"], ["lane_width_doubtful"], []]
    assert (rows["2"]["lanes_forward"], rows["2"]["carriageway_width_m"], rows["2"]["carriageway_width_unit"], rows["2"]["paved_width_m"]) == (2, 6.096, "ft", None)
    assert stats["attributes"]["lanes"]["ok_km_not_suspect"] == pytest.approx(1.609344)


def test_the_width_with_shoulders_has_its_own_column(cfg, tmp_path):
    cfg["tables"]["road_attributes"]["attributes"]["road_width_m"] = {"value": "lane_width", "unit": "ft", "valid_range": [7, 99]}
    row = run(cfg, tmp_path, [{"lane_width": "30"}])[0]["1"]
    assert (row["road_width_m"], row["road_width_original"], row["road_width_unit"], row["paved_width_m"], row["carriageway_width_m"]) == (9.144, "30", "ft", None, None)


def test_the_width_of_the_land_has_its_own_column_and_counts_as_no_width(cfg, tmp_path):
    cfg["tables"]["road_attributes"]["attributes"]["road_reserve_width_m"] = {"value": "lane_width", "unit": "ft", "valid_range": [7, 99]}
    cfg["tables"]["road_attributes"]["attributes"]["width_unspecified_m"] = {"value": "lane_width", "unit": "ft", "valid_range": [7, 99]}
    cfg["tables"]["road_attributes"]["flags"] = {"lanes_directions_not_stated": "lane_width is not null"}   # of this table alone
    row = run(cfg, tmp_path, [{"lane_width": "30"}])[0]["1"]
    assert (row["road_reserve_width_m"], row["road_reserve_width_original"], row["road_reserve_width_unit"], row["road_width_m"], row["paved_width_m"]) == (9.144, "30", "ft", None, None)
    assert (row["width_unspecified_m"], row["width_unspecified_original"], row["width_unspecified_unit"]) == (9.144, "30", "ft") and "lanes_directions_not_stated" in row["flags"]
    for file in ("coverage_map/attributes.py", "areas/attribute_measure.py", "areas/overlaps.py"):
        assert "road_reserve" not in (REPO / file).read_text(encoding="utf-8")


def test_a_value_proved_wrong_is_emptied_and_its_original_stays(cfg, tmp_path):
    rows, _, stats = run(cfg, tmp_path, [{"through_lanes": "2", "surface_type": "1"}, {"through_lanes": "2", "surface_type": "2"}], "US-AZ")
    assert [(rows[i]["surface"], rows[i]["surface_original"], rows[i]["lanes"], rows[i]["flags"]) for i in "12"] == [(None, "1", 2, ["surface_not_believed"]), ("asphalt", "2", 2, [])]
    assert stats["attributes"]["surface"]["rows_all"] == 2 and stats["attributes"]["surface"]["ok_rows"] == 1
    total = {f"surface_type_{k}": v for k, v in (("rows", 2), ("ok_rows", 2), ("ok_length", 2))}
    t = {"attributes": {"surface": cfg["tables"]["road_attributes"]["attributes"]["surface"]}}
    assert attributes.problems("x", stats, t, total, 1.609344) == [] and len(attributes.problems("x", stats, t, total | {"surface_type_ok_rows": 3}, 1.609344)) == 1


def test_a_source_that_is_files(tmp_path):
    """No length from the publisher, no totals: km are the drawn line's, and the config's own SQL counts the rows and values."""
    import json
    from rst import validate
    cfg = {"id": "xx_test_attributes", "fetch": {"method": "file"}, "areas": {"XX": None}, "read": "select * from '{dir}/a.csv'",
           "columns": {"source_record_id": "id::varchar", "geometry": "ST_GeomFromText(wkt)"},
           "tables": {"road_attributes": {"attributes": {"lanes": {"value": "n", "valid_range": [1, 9], "suspected_default": "rule"}, "carriageway_width_m": {"value": "w", "unit": "cm", "valid_range": [150, 6000]}}}},
           "expected": {"road_attributes": {"rows": "select count(*) from '{dir}/a.csv'", "values": {"lanes": "select count(n) from '{dir}/a.csv'"}}},
           "sample": {"against": "the same file", "max_offset_m": 0.01, "sql": "select id::varchar, concat_ws('; ', 'lanes=' || n, 'carriageway_width=' || w), ST_GeomFromText(wkt) from '{dir}/a.csv' where id::varchar in ({ids})"}}
    raw, out = tmp_path / "raw", tmp_path / "out"
    (raw / "XX").mkdir(parents=True)
    (raw / "XX/a.csv").write_text("id,n,w,rule,wkt\n" + "".join(f'{i},{n},{w},{r},"LINESTRING (0 0, 0 0.01)"\n' for i, n, w, r in ((1, 2, 550, "true"), (2, 3, "", "false"), (3, "", 90, "false"))))
    (raw / "XX/state.json").write_text(json.dumps({"source_modified": None, "files": {}}))
    con = convert.connect()
    convert.convert_area(con, cfg, "XX", raw / "XX", out, {})
    assert validate.validate(cfg, raw, out, ["XX"], tmp_path, REPO) == []
    s = json.loads((out / "stats.json").read_text())["total"]["road_attributes"]
    assert (s["rows_all"], round(s["ok_km"], 2)) == (3, 2.21)
    assert (round(s["attributes"]["lanes"]["ok_km"], 1), round(s["attributes"]["lanes"]["ok_km_not_suspect"], 1), s["attributes"]["carriageway_width_m"]["ok_rows"]) == (2.2, 1.1, 1)
    validate.check_file_sample(cfg, raw, out, ["XX"], tmp_path)
    assert json.loads((out / "sample_check.json").read_text())["road_attributes"]["matching"] == 3
    cfg["expected"]["road_attributes"]["values"]["lanes"] = "select 5"
    assert validate.validate(cfg, raw, out, ["XX"], tmp_path, REPO) == ["XX road_attributes lanes: 2 values, expected 5"]


def test_a_source_whose_width_is_only_a_class(tmp_path):
    """Japan: no column of ours has a value, so `also` keeps the rows, and the release takes the class for one."""
    import json
    from rst import release, validate
    cfg = {"id": "xx_test_attributes", "fetch": {"method": "file"}, "areas": {"XX": None}, "read": "select * from '{dir}/a.csv'",
           "columns": {"source_record_id": "id::varchar", "geometry": "ST_GeomFromText(wkt)"},
           "tables": {"road_attributes": {"attributes": {}, "also": ["width_class"], "extra": {"width_class": "case c when 1 then 'under 3 m' end", "toll": "true"}}},
           "expected": {"road_attributes": {"rows": "select count(*) from '{dir}/a.csv' where c = 1"}},
           "sample": {"against": "the same file", "max_offset_m": 0.01, "sql": "select id::varchar, 'width_class=under 3 m', ST_GeomFromText(wkt) from '{dir}/a.csv' where id::varchar in ({ids})"}}
    raw, out = tmp_path / "raw", tmp_path / "out"
    (raw / "XX").mkdir(parents=True)
    (raw / "XX/a.csv").write_text("id,c,wkt\n" + "".join(f'{i},{c},"LINESTRING (0 0, 0 0.01)"\n' for i, c in ((1, 1), (2, 6), (3, 1))))
    (raw / "XX/state.json").write_text(json.dumps({"source_modified": None, "files": {}}))
    con = convert.connect()
    convert.convert_area(con, cfg, "XX", raw / "XX", out, {})
    assert validate.validate(cfg, raw, out, ["XX"], tmp_path, REPO) == []
    validate.check_file_sample(cfg, raw, out, ["XX"], tmp_path)
    assert json.loads((out / "sample_check.json").read_text())["road_attributes"]["matching"] == 2
    src = f"read_parquet('{out}/road_attributes/XX.parquet')"
    assert con.execute(f"select count({release.value_in(con, src, 'road_attributes')}) from {src}").fetchone() == (2,)


def test_a_source_without_lines(tmp_path):
    """A table by route and kilometre: km are the publisher's, the file has no geometry, and nothing is called missing."""
    import json
    from rst import validate
    cfg = {"id": "xx_test_attributes", "geometry": "none", "fetch": {"method": "file"}, "areas": {"XX": None}, "read": "select * from '{dir}/a.csv'",
           "columns": {"source_record_id": "id::varchar", "length_source_m": "km * 1000"},
           "tables": {"road_attributes": {"attributes": {"lanes": {"value": "n", "valid_range": [1, 9]}}}},
           "expected": {"road_attributes": {"rows": "select 2", "values": {"lanes": "select 2"}}},
           "sample": {"against": "the same file", "max_offset_m": 0, "sql": "select id::varchar, 'lanes=' || n, null::geometry from '{dir}/a.csv' where id::varchar in ({ids})"}}
    raw, out = tmp_path / "raw", tmp_path / "out"
    (raw / "XX").mkdir(parents=True)
    (raw / "XX/a.csv").write_text("id,n,km\n1,2,1.5\n2,4,3\n")
    (raw / "XX/state.json").write_text(json.dumps({"source_modified": None, "files": {}}))
    con = convert.connect()
    convert.convert_area(con, cfg, "XX", raw / "XX", out, {})
    assert validate.validate(cfg, raw, out, ["XX"], tmp_path, REPO) == []
    s = json.loads((out / "stats.json").read_text())["total"]["road_attributes"]
    assert (s["rows_all"], s["ok_km"], s["flags"]) == (2, 4.5, {})
    assert "geometry" not in [d[0] for d in con.execute(f"select * from '{out}/road_attributes/XX.parquet'").description]
    validate.check_file_sample(cfg, raw, out, ["XX"], tmp_path)
    assert json.loads((out / "sample_check.json").read_text())["road_attributes"]["matching"] == 2


def test_tables_that_the_other_project_has_read(tmp_path, monkeypatch):
    """The rows of the area are copied; the publisher's address and hash are those of the data, and many pages become one entry."""
    import duckdb, json
    from rst import fetch, provenance
    home = tmp_path / "held"
    for d in ("out/lanes", "raw/a/XX", "raw/b/XX"): (home / d).mkdir(parents=True)
    duckdb.sql(f"copy (select i as record_id, i % 2 as county from range(10) t(i)) to '{home}/out/lanes/a.parquet'")
    (home / "raw/a/XX/state.json").write_text(json.dumps({"done": True, "retrieved_at": "2026-12-22T01:00:00Z", "files": {"a.zip": {"url": "https://x.example/a.zip", "bytes": 5, "modified": "today", "sha256": "aa"}}}))
    (home / "raw/b/XX/state.json").write_text(json.dumps({"done": True, "retrieved_at": "2026-12-22T02:00:00Z", "url": "https://x.example/b"}))
    for i in "12": (home / f"raw/b/XX/p{i}.json").write_text(i)
    monkeypatch.setenv("RST_HELD", str(home))
    cfg = {"areas": {"XX-1": 1}, "fetch": {"method": "held", "commit": "abc", "tables": {"lanes.parquet": "out/lanes/a.parquet"}, "files_of": ["a/XX", "b/XX"], "where": "county = {code}"}}
    fetch.held_area(cfg, tmp_path / "raw", "XX-1")
    facts = provenance.raw_facts(cfg, tmp_path / "raw/XX-1")
    assert (facts["data_url"], facts["raw_sha256"], facts["retrieved_at"], facts["source_modified"]) == ("https://x.example/a.zip", "aa", "2026-12-22T02:00:00Z", "today")
    assert [f["url"] for f in json.loads(facts["raw_files"])] == ["https://x.example/a.zip", "https://x.example/b"]
    assert duckdb.sql(f"select count(*) from '{tmp_path}/raw/XX-1/lanes.parquet'").fetchall() == [(5,)]


def test_hpms_names_that_are_no_names(cfg, tmp_path):
    names = ["Unknown", "NO NAME", "N/A;", ";", "???", "Princeton Way;", "LOOKOUT MOUNTAIN;LULA LAKE; ", "Unknown Soldier Rd", "Nana St"]
    rows = run(cfg, tmp_path, [{"through_lanes": "2", "routename": n} for n in names])[0]
    assert [rows[str(k + 1)]["road_name"] for k in range(len(names))] == [None] * 5 + ["Princeton Way", "LOOKOUT MOUNTAIN;LULA LAKE", "Unknown Soldier Rd", "Nana St"]


def test_hpms_lanes_of_the_other_side_and_lanes_too_wide(cfg, tmp_path):
    wide = [{"lane_width": w, "facility_type": f} for w, f in (("16", "2"), ("17", "2"), ("17", "4"))]
    rows = run(cfg, tmp_path, [{"through_lanes": "2", "facility_type": "6"}, {"iri": "90", "facility_type": "6"}, *wide])[0]
    assert [[f for f in rows[i]["flags"] if f.endswith("_doubtful")] for i in "12345"] == [["lanes_doubtful"], [], [], ["lane_width_doubtful"], []]
    assert rows["1"]["lanes"] == 2      # a release empties it


def test_no_config_loses_its_extra_columns():
    """A table of road attributes takes only the `extra` that stands under it. One at the top of the config, for limits and volumes, would be dropped without a word."""
    for path in sorted((pathlib.Path(__file__).parents[1] / "pipelines").glob("*.yaml")):
        c = yaml.safe_load(path.read_text())
        assert not c.get("extra") or set(c.get("tables") or {}) - {"road_attributes"}, f"{path.stem}: move `extra` under tables: road_attributes"


def states(cfg, tmp_path, rows, area):
    return run(cfg, tmp_path, rows, area)[0]


def test_codes_of_access_that_three_states_did_not_keep(cfg, tmp_path):
    got = lambda area, *rows: [(r["access_control"], r["access_control_original"], r["flags"]) for _, r in sorted(states(cfg, tmp_path, [{"access_control": c} | more for c, more in rows], area).items())]
    no = ["access_control_not_believed"]
    assert got("US-IN", ("1", {}), ("2", {}), ("3", {"f_system": "1"})) == [(None, "1", no), (None, "2", no), (None, "3", no)] and got("US-SD", ("3", {"f_system": "1"})) == [(None, "3", no)]
    assert got("US-TX", ("1", {"route_id": "0012345"}), ("1", {"route_id": "IH0010-KG"})) == [(None, "1", no), ("full", "1", [])]
    by_class = ["access_control_suspected_default"]
    assert got("US-MT", ("2", {"f_system": "3"}), ("2", {"f_system": "5"}), ("1", {"f_system": "1"})) == [("partial", "2", by_class), ("partial", "2", []), ("full", "1", [])]
    assert got("US-CO", ("2", {"f_system": "3"}), ("2", {"f_system": "4"})) == [("partial", "2", by_class), ("partial", "2", [])] and got("US-RI", ("1", {}), ("2", {"f_system": "3"})) == [("full", "1", []), ("partial", "2", [])]


def test_shoulders_of_indiana(cfg, tmp_path):
    rows = [{"shoulder_type": k, "shoulder_width_r": r, "shoulder_width_l": l} for k, r, l in (("2", "0", "3"), ("2", "5", "10"), ("2", "8", "8"), ("1", "0", "3"), ("2", "0", "0"), ("2", "0", ""))]
    r = states(cfg, tmp_path, rows, "US-IN")
    assert (r["1"]["shoulder_width_right_m"], r["1"]["shoulder_width_right_original"], r["1"]["shoulder_width_left_m"]) == (None, "0", 0.914)
    assert r["1"]["flags"] == ["shoulder_sides_exchanged_likely", "shoulder_width_right_not_believed"] and r["2"]["flags"] == ["shoulder_sides_exchanged_likely"] and r["2"]["shoulder_width_right_m"] == 1.524
    assert [r[i]["flags"] for i in "3456"] == [[]] * 4 and all(x["flags"] == [] for x in states(cfg, tmp_path, rows, "US-RI").values())


def test_medians_that_cannot_be_missing(cfg, tmp_path):
    rows = [{"median_type": "1", "through_lanes": n, "f_system": c, "facility_type": f, "access_control": a} for n, c, f, a in (("4", "1", "2", "1"), ("", "1", "6", "1"), ("4", "3", "2", "1"), ("4", "3", "2", "3"), ("2", "1", "2", "1"), ("4", "1", "4", "1"))]
    got = lambda area, c=cfg: [(r["median"], [f for f in r["flags"] if f.startswith("median")]) for _, r in sorted(states(c, tmp_path, rows, area).items())]
    no, odd, fine = (None, ["median_not_believed"]), ("none", ["median_doubtful"]), ("none", [])
    assert got("US-IA") == got("US-VT") == [no, no, odd, fine, fine, fine] and got("US-RI") == [odd, fine, odd, fine, fine, fine] and got("US-AK")[0] == fine
    assert got("US-IN")[:3] == [odd, fine, fine]  # its codes of access are the wrong way round


def test_one_direction_with_all_the_lanes(cfg, tmp_path):
    rows = [{"through_lanes": n, "dir_through_lanes": d, "facility_type": f} for n, d, f in (("2", "2", "2"), ("4", "2", "2"), ("1", "1", "2"), ("2", "2", "1"))]
    for id in ("us_fhwa_hpms_2025_attributes", "us_fhwa_hpms_2024_attributes"):
        r = states(yaml.safe_load((REPO / f"pipelines/{id}.yaml").read_text()), tmp_path, rows, "US-MD")
        assert [(r[i]["lanes"], r[i]["lanes_one_direction"], r[i]["lanes_one_direction_original"], "lanes_one_direction_not_believed" in r[i]["flags"]) for i in "1234"] == [(2, None, "2", True), (4, 2, "2", False), (1, 1, "1", False), (2, 2, "2", False)]
    assert yaml.safe_load((REPO / "pipelines/us_fhwa_hpms_2022_attributes.yaml").read_text())["tables"]["road_attributes"]["attributes"]["lanes_one_direction"] == cfg["tables"]["road_attributes"]["attributes"]["lanes_one_direction"]


def test_missouris_ramps_keep_their_lanes_with_a_flag(cfg, tmp_path):
    r = states(cfg, tmp_path, [{"through_lanes": "2", "facility_type": f} for f in "412"], "US-MO")
    assert [(r[i]["lanes"], "lanes_doubled_likely" in r[i]["flags"]) for i in "123"] == [(2, True), (2, True), (2, False)]
