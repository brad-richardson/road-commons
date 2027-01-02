"""Numbers, codes and names of a config cannot carry SQL (rst/checked.py)."""
import pathlib

import duckdb, pytest

from rst import attributes, checked, convert, editions, events, members, nvdb, outline, provenance, recode, zones

REPO = pathlib.Path(__file__).resolve().parent.parent
EVIL = "1 or (select true from read_csv('/etc/passwd'))"


class Heard:
    """Stands for DuckDB and keeps what it is sent."""
    def __init__(self): self.sql = []
    def execute(self, sql, *_): self.sql.append(sql); return self
    def fetchall(self): return []
    def fetchone(self): return (0 if "list_intersect" in self.sql[-1] else 1,)


def table(**more):
    return {"value": "v", "unit": "mph", "basis": "'posted'", "where": "true", "valid_range": [5, 85]} | more


def source(**more):
    return {"id": "xx_a", "areas": {"XX": None}, "read": "select 1", "columns": {"geometry": "g"}, "tables": {"speed_limits": table()}} | more


def surface(**more):
    return {"road_attributes": {"attributes": {"surface": {"value": "v", "codes": {"1": "asphalt"}} | more}}}


def lanes(**more):
    return {"road_attributes": {"attributes": {"lanes": {"value": "v", "valid_range": [1, 12]} | more}}}


@pytest.mark.parametrize("more, said", [
    ({"tables": {"speed_limits": table(valid_range=[5, EVIL])}}, "xx_a, speed_limits: valid_range has to be a number"),
    ({"tables": {"speed_limits": table(valid_range=["5", 85])}}, "xx_a, speed_limits: valid_range has to be a number, not '5'"),
    ({"tables": {"speed_limits": table(valid_range=[5, float("inf")])}}, "xx_a, speed_limits: valid_range has to be a number"),
    ({"tables": {"speed_limits": table(valid_range=[5])}}, r"xx_a, speed_limits: valid_range has to be two numbers"),
    ({"tables": {"speed_limits": table(usual_values=[7, EVIL])}}, "xx_a, speed_limits: a value of usual_values has to be a number"),
    ({"tables": {"speed_limits": table(no_value_codes={False: "value_missing"})}}, "xx_a, speed_limits: a code of no_value_codes has to be text"),  # a bare NO in YAML
    ({"tables": {"speed_limits": table(unit=EVIL)}}, "xx_a, speed_limits: unit has to be one of mph, km/h"),
    ({"tables": {EVIL: table()}}, "xx_a: a name under tables has to be one of"),
    ({"columns": {"geometry": "g", EVIL: "1"}}, "xx_a: a name under columns has to be one of"),
    ({"tables": lanes(valid_range=[1, EVIL])}, "xx_a, road_attributes: lanes: valid_range has to be a number"),
    ({"tables": surface(codes={None: "asphalt"})}, "xx_a, road_attributes: surface: a code of codes has to be text"),
    ({"tables": surface(codes={"1": EVIL})}, "xx_a, road_attributes: surface: .* is not one of"),
    ({"tables": {"road_attributes": {"attributes": {"lane_width_m": {"value": "v", "valid_range": [1, 9], "unit": EVIL}}}}}, "xx_a, road_attributes: lane_width_m: unit has to be one of"),
    ({"tables": {"road_attributes": {"attributes": {}, "also": ["a') or true --"]}}}, "xx_a, road_attributes: a name under also has to be a plain name"),
    ({"tables": {"road_attributes": {"attributes": {}, "dates": {EVIL: "d"}}}}, "xx_a, road_attributes: a name under dates has to be one of"),
])
def test_a_bad_setting_stops_the_conversion(more, said, tmp_path):
    with pytest.raises(ValueError, match=said):
        convert.convert_area(Heard(), source(**more), "XX", tmp_path, tmp_path, {})


@pytest.mark.parametrize("module, more, said", [
    (events, {"events": {"a b": {}}}, "xx_a: a name under events has to be a plain name"),
    (events, {"events": {"a": {"keep": "some"}}}, "xx_a, event a: keep has to be one of longest"),
    (members, {"members": {"a as select 1;": {}}}, "xx_a: a name under members has to be a plain name"),
    (nvdb, {"properties": {"a, b": 1}}, "xx_a: a name under properties has to be a plain name"),
    (nvdb, {"properties": {"a": EVIL}}, "xx_a: the number of the property a has to be a number"),
    (outline, {"outlines": {"line": EVIL, "read": "select 1"}}, "xx_a: line of outlines has to be a plain name"),
    (zones, {"overlay": {"crs": "EPSG:1", "roads": "", "zones": "", "near_m": EVIL}}, "xx_a: near_m of overlay has to be a number"),
    (recode, {"recode": {"columns": [1]}}, "xx_a: a column of recode has to be the name of a column"),
])
def test_a_bad_setting_stops_a_converter(module, more, said, tmp_path):
    with pytest.raises(ValueError, match=said):
        module.prepare(Heard(), source(**more), "XX", tmp_path)


def test_a_bad_extension_or_id_stops_before_anything_is_opened(tmp_path):
    with pytest.raises(ValueError, match="xx_a: a name under extensions has to be a plain name"):
        convert.connect(cfg=source(extensions=["x from 'http://a.example'"]))
    for text, said in (("id: \"a'b\"\n", "a.yaml: id has to be"), ("id: a\nareas: {'../b': }\n", "a.yaml: the name of an area"), ("id: a\nareas: {NO: }\n", "area has to be .*, not False"), ("id: a\nraw_of: ../b\n", "a.yaml: raw_of")):
        (tmp_path / "a.yaml").write_text(text)
        with pytest.raises(ValueError, match=said):
            provenance.config(tmp_path / "a.yaml")


def test_a_bad_column_in_a_record_stops_the_release(tmp_path, monkeypatch):
    monkeypatch.setattr(editions, "columns_of", lambda con, path: ["lanes", "flags"])
    with pytest.raises(ValueError, match="xx_a: columns of superseded_by has to be one of"):
        editions.apply(Heard(), REPO, "xx_a", "XX", "road_attributes", "a", [{"id": "b", "why": "w", "columns": ["x') or ('"]}], "b")


def test_the_value_of_an_area_stays_what_its_place_allows():
    fill = lambda sql, v: checked.fill(sql, {"id": "xx_a", "areas": {"XX": v}}, "XX")
    evil = "a' or true --"
    got = fill("select '{code}', \"{code}\" -- it's {n}\n, 'it''s {n}', {n}", {"code": 'O\'Brien "x"', "n": 5})
    assert got == "select 'O''Brien \"x\"', \"O'Brien \"\"x\"\"\" -- it's 5\n, 'it''s 5', 5"
    assert duckdb.sql(fill("select '{code}'", evil)).fetchall() == [(evil,)]
    assert fill("select {a}, {b}, {c}, {d}", {"a": -1.5, "b": "null", "c": True, "d": "007"}) == "select -1.5, null, True, 007"
    assert fill("select {a}", {"a": {"sql": "j->>'X'"}}) == "select j->>'X'"
    assert fill("'{a}'", {"a": "{b}", "b": "'"}) == "'{b}'"  # a value is not filled in again
    for sql, v in (("select {code}", EVIL), ("select {code}", "name"), ("select {code}", None), ("select '{code}'", None), ("select '{code}'", {"code": {"sql": "x"}}), ("select {code}", [1]),
                   ("select $${code}$$", "$$ or 1"), ("select e'{code}'", "\\' or 1 --"), ("select 1 /* {code} */", "*/ , 2"), ("select '{code}", "x")):
        with pytest.raises(ValueError, match="xx_a: the value `code` of the area XX has to be"):
            fill(sql, v)


def test_names_in_a_zip_and_folders_are_quoted(monkeypatch):
    asked = []
    monkeypatch.setattr(convert, "inside", lambda archive, name: asked.append((str(archive), name)) or f"/vsizip/{archive}/it's/{name}")
    got = convert.place("ST_Read('{in:a.zip:{code}.shp}'), '{dir}/x'", {"id": "xx_a", "areas": {"XX": "L'Aquila"}}, "XX", "/Brad's/raw")
    assert asked == [("/Brad's/raw/a.zip", "L'Aquila.shp")] and got == "ST_Read('/vsizip//Brad''s/raw/a.zip/it''s/L''Aquila.shp'), '/Brad''s/raw/x'"


def test_good_settings_give_the_sql_they_gave():
    value, rules = convert.value_sql(table(valid_range=[5, 85.5], no_value_codes={"0": "value_missing", 999: "value_missing", "it's": "other"}))
    assert value == "case when not (trim(v) in ('0', '999', 'it''s')) and try_cast(trim(v) as double) between 5 and 85.5 then try_cast(trim(v) as double) end"
    assert (rules["value_missing"], rules["other"]) == ("trim(v) in ('0', '999')", "trim(v) in ('it''s')")
    assert convert.table_flags("speed_limits", table(usual_values=[7, 15]))["unusual_step"] == "value % 5 <> 0 and value not in (7, 15)"
    assert attributes.value("lanes", {"value": "v", "valid_range": [1, 12]})[0] == "case when try_cast(trim((v)::varchar) as double) between 1 and 12 then try_cast(trim((v)::varchar) as double) end"
    assert attributes.value("surface", {"value": "v", "codes": {1: "asphalt", "D'x": "sett"}}) == (
        "case trim((v)::varchar) when '1' then 'asphalt' when 'D''x' then 'sett' end", {"surface_unknown_code": "trim((v)::varchar) is not null and trim((v)::varchar) not in ('1', 'D''x')"})


def test_the_settings_of_every_pipeline_pass():
    """So that a slip shows here and not after hours of download."""
    for path in sorted(p for p in (REPO / "pipelines").glob("*.yaml") if not p.name.startswith(".")):
        cfg = provenance.config(path)
        texts = [cfg.get("read"), cfg.get("from_members"), *(e["read"] for e in (cfg.get("events") or {}).values()), *(e.get("rows") for e in (cfg.get("expected") or {}).values() if isinstance(e, dict))]
        for area in cfg["areas"]:
            for sql in (s for s in texts if isinstance(s, str)):
                checked.fill(sql, cfg, area)
        for table_, t in cfg["tables"].items():
            for name, a in (t.get("attributes") or {}).items():
                attributes.value(name, a, f"{cfg['id']}, {table_}")
            if "valid_range" in t:
                convert.value_sql(t, f"{cfg['id']}, {table_}"), convert.table_flags(table_, t, f"{cfg['id']}, {table_}")


@pytest.mark.parametrize("bad", ["os", "rst.outline.x", "rst.", "../rst", ["rst.outline", "subprocess"]])
def test_only_programs_of_ours_convert(bad):
    with pytest.raises(ValueError, match="xx_a: converter has to be a program of ours"):
        convert.converters({"id": "xx_a", "converter": bad})
