import gzip, hashlib, http.server, io, json, pathlib, random, threading, time, urllib.parse, zipfile

import pytest, yaml

from rst import convert, fetch, provenance, validate

REPO = pathlib.Path(__file__).resolve().parent.parent
HEADER = ("shapeid,stateid,county_id,route_id,begin_point,end_point,routename,route_number,route_signing,f_system,"
          "facility_type,is_restricted,year_record,sectionlength,speed_limit,aadt,aadt_d,aadt_single_unit,"
          "aadt_combination,k_factor,dir_factor,line")
LINE = '"LINESTRING (-71 41, -71 41.0144928)"'  # about 1 mile


def row(id, f_system="4", facility="2", speed="", aadt="", date="", su="", combo="", miles="1", restricted=""):
    return f"{id},44,7,R1,0,1,Main St,95,2,{f_system},{facility},{restricted},2025,{miles},{speed},{aadt},{date},{su},{combo},,,{LINE}"


@pytest.fixture(scope="module")
def con():
    return convert.connect()


@pytest.fixture
def cfg():
    return yaml.safe_load((REPO / "pipelines/us_fhwa_hpms_2025.yaml").read_text())


def run(con, cfg, tmp_path, rows, lengths=None):
    page = tmp_path / "p.csv"
    page.write_text("\n".join([HEADER, *rows]) + "\n")
    suspects = convert.convert_area(con, cfg, "US-RI", [str(page)], tmp_path, lengths or {})
    tables = {}
    for t in cfg["tables"]:
        rel = con.execute(f"select * from read_parquet('{tmp_path}/{t}/US-RI.parquet')")
        names = [d[0] for d in rel.description]
        tables[t] = {r[1]: dict(zip(names, r)) for r in rel.fetchall()}
    return tables, suspects


def test_speed_units_codes_and_flags(con, cfg, tmp_path):
    s = run(con, cfg, tmp_path, [row(1, speed="55"), row(2, speed="999"), row(3, speed="0"), row(4, speed="24"),
                                 row(5, speed="n/a"), row(6, aadt="100"), row(7, speed="85")])[0]["speed_limits"]
    assert set(s) == {"1", "2", "3", "4", "5", "7"}  # flagged rows stay, rows without a limit do not
    assert (s["1"]["speed_limit"], s["1"]["speed_limit_kmh"], s["1"]["speed_limit_unit"]) == (55, 88.5, "mph")
    assert s["1"]["flags"] == [] and s["1"]["basis"] == "unknown"
    assert (s["2"]["speed_limit"], s["2"]["speed_limit_original"], s["2"]["flags"]) == (None, "999", ["code_no_legal_limit"])
    assert (s["3"]["speed_limit"], s["3"]["speed_limit_original"], s["3"]["flags"]) == (None, "0", ["out_of_range"])
    assert (s["4"]["speed_limit"], s["4"]["flags"]) == (24, ["unusual_step"])
    assert (s["5"]["speed_limit"], s["5"]["flags"]) == (None, ["not_a_number"])
    assert s["7"]["speed_limit"] == 85


def test_common_columns(con, cfg, tmp_path):
    r = run(con, cfg, tmp_path, [row(1, speed="55", facility="6", miles="3", restricted="1")])[0]["speed_limits"]["1"]
    assert (r["county"], r["road_ref"], r["functional_class"], r["direction"]) == ("44007", "I-95", "minor_arterial", "unknown")
    assert r["length_source_m"] == pytest.approx(4828.032) and r["length_m"] == pytest.approx(1609, abs=3)
    assert set(r["flags"]) == {"non_inventory_direction", "restricted", "length_mismatch"}


def test_a_column_asked_for_later_is_empty_in_older_pages(con, cfg, tmp_path):
    """HEADER has no route_qualifier, as the pages of before 2026-12-24. With it, business and alternate routes have a number of their own."""
    assert "route_qualifier" in cfg["fetch"]["columns"].split() and "route_qualifier" not in HEADER
    assert run(con, cfg, tmp_path, [row(1, speed="55")])[0]["speed_limits"]["1"]["road_ref"] == "I-95"
    page = tmp_path / "q.csv"
    many = [("95", "2", q) for q in ("", "1", "2", "3", "9", "10")] + [("0", "2", "3"), ("1634774632", "3", "3"), ("", "4", "3"), ("7", "6", "6")]
    line = lambda i, n, s, q: row(i, speed="55").replace(",95,2,", f",{n},{s},") + f",{q}"
    page.write_text("\n".join([HEADER + ",route_qualifier", *(line(i, *m) for i, m in enumerate(many, 1))]) + "\n")
    convert.convert_area(con, cfg, "US-RI", [str(page)], tmp_path, {})
    got = dict(con.execute(f"select source_record_id::int, road_ref from read_parquet('{tmp_path}/speed_limits/US-RI.parquet')").fetchall())
    assert [got[i] for i in range(1, len(many) + 1)] == ["I-95", "I-95", "I-95 Alternate", "I-95 Business", "I-95 Truck", "I-95", "I-0", "US-1634774632", None, "7 Loop"]
    refs = {yaml.safe_load((REPO / f"pipelines/us_fhwa_hpms_{y}.yaml").read_text())["columns"]["road_ref"] for y in ("2025", "2025_attributes", "2024", "2024_attributes", "2024_traffic")}
    assert len(refs) == 1


def test_only_what_is_asked_for_may_be_missing(con, tmp_path):
    (tmp_path / "p.csv").write_text("a,B\n1,2\n")
    source = f"read_csv('{tmp_path}/p.csv', header=true, all_varchar=true)"
    assert convert.not_fetched_yet(con, {"id": "x", "fetch": {"method": "socrata", "columns": "a b c"}}, source) == ", null::varchar as c"
    assert convert.not_fetched_yet(con, {"id": "x", "fetch": {"method": "file", "columns": "c"}}, source) == "" == convert.not_fetched_yet(con, {"id": "x", "read": "select 1", "fetch": {"method": "socrata", "columns": "c"}}, source)


def test_trucks_of_massachusetts_that_are_a_copy(con, cfg, tmp_path):
    page = tmp_path / "p.csv"
    page.write_text("\n".join([HEADER, row(1, aadt="1000", su="40", combo="40"), row(2, aadt="1000", su="40", combo="30"), row(3, aadt="1000", su="0", combo="0"), row(4, aadt="1000")]) + "\n")
    for area, first in (("US-MA", (None, True, '{"aadt_combination_original":"40"}')), ("US-RI", (40, False, None))):
        convert.convert_area(con, cfg, area, [str(page)], tmp_path, {})
        got = con.execute(f"select aadt_combination, list_contains(flags, 'aadt_combination_not_believed'), extra::varchar, aadt_single_unit from read_parquet('{tmp_path}/traffic/{area}.parquet') order by source_record_id").fetchall()
        assert got == [(*first, 40), (30, False, None, 40), (0, False, None, 0), (None, False, None, None)]


def test_traffic_flags(con, cfg, tmp_path):
    t = run(con, cfg, tmp_path, [
        row(1, aadt="1000", date="2025-01-01T00:00:00.000", su="10", combo="5"), row(2, aadt="10", su="9", combo="9"),
        row(3, aadt="10", date="1900-01-01T00:00:00.000"), row(4, aadt="10", date="2012-01-01T00:00:00.000")])[0]["traffic"]
    assert t["1"]["flags"] == [] and t["1"]["aadt"] == 1000 and str(t["1"]["measured_date"]) == "2025-01-01"
    assert t["2"]["flags"] == ["measured_date_missing", "trucks_exceed_total"]
    assert t["3"]["flags"] == ["measured_date_implausible"]
    assert t["4"]["flags"] == ["measured_over_5_years_old"]


def test_class_default_needs_full_coverage_and_few_values(con, cfg, tmp_path):
    same = [row(i, f_system="7", speed="25") for i in range(19)] + [row(99, f_system="7", speed="40")] \
        + [row(100, f_system="7", speed="30")]
    mile = 1609.344
    tables, suspects = run(con, cfg, tmp_path, same, {"7": 21 * mile})
    assert suspects["speed_limits"]["suspected_class_default"]["7"] in ([25, 40], [25, 30])
    assert "suspected_class_default" in tables["speed_limits"]["0"]["flags"]
    assert run(con, cfg, tmp_path, same, {"7": 100 * mile})[1]["speed_limits"] == {}  # only a fifth covered


def test_a_flag_of_the_config_and_of_a_rule_is_given_once(con, cfg, tmp_path):
    cfg["tables"]["speed_limits"]["flags"]["suspected_class_default"] = "speed_limit = '25'"
    same = [row(i, f_system="7", speed="25") for i in range(19)] + [row(99, f_system="7", speed="40")]
    rows = run(con, cfg, tmp_path, same, {"7": 20 * 1609.344})[0]["speed_limits"]
    assert rows["0"]["flags"].count("suspected_class_default") == rows["99"]["flags"].count("suspected_class_default") == 1


def test_repeated_traffic_value(con, cfg, tmp_path):
    cfg["tables"]["traffic"] |= {"flags": {}, "repeated_value": {"min_routes": 100, "min_share": 0.01, "min_share_round": 0.2}}
    rows = [row(i, f_system="7", aadt="182").replace(",R1,", f",R{i},") for i in range(120)] \
        + [row(i, f_system="7", aadt="10").replace(",R1,", f",R{i},") for i in range(200, 320)] \
        + [row(i, f_system="7", aadt=str(i)) for i in range(1001, 1801)]
    tables, suspects = run(con, cfg, tmp_path, rows)
    assert suspects["traffic"] == {"repeated_value": {"7": [182]}}  # 10 is as common, but low counts repeat
    assert "repeated_value" in tables["traffic"]["0"]["flags"]


def test_basis_must_be_known_word(con, cfg, tmp_path):
    cfg["tables"]["speed_limits"]["basis"] = "'signed'"
    with pytest.raises(ValueError, match="basis"):
        run(con, cfg, tmp_path, [row(1, speed="55")])


def test_every_estimate_says_what_is_behind_it(con, cfg, tmp_path):
    """A config gives the flags where the publisher says it; an estimate without one gets the last."""
    old, near = {"estimate_from_count": "f_system = '6'"}, {"estimate_without_count": "f_system = '5'"}
    cfg["tables"]["traffic"] |= {"basis": "if(f_system = '4', 'counted', 'estimated')", "flags": old | near}
    rows = [row(i, f_system=str(i), aadt="900", date="2025-01-01T00:00:00.000") for i in (4, 5, 6, 7)]
    assert {i: r["flags"] for i, r in run(con, cfg, tmp_path, rows)[0]["traffic"].items()} == {"4": [], "5": ["estimate_without_count"], "6": ["estimate_from_count"], "7": ["estimate_unexplained"]}
    for wrong in (old | {"estimate_without_count": "f_system = '6'"}, {"estimate_from_count": "f_system = '4'"}):  # two at once; one on a count
        cfg["tables"]["traffic"]["flags"] = wrong
        with pytest.raises(ValueError, match="1 rows have two of"):
            run(con, cfg, tmp_path, rows)


def test_our_finding_is_no_basis(con, cfg, tmp_path):
    """That a volume was given to a group of roads is inferred (rst/grouped.py): the flag stands on a row of basis unknown, and says nothing of what is behind an estimate."""
    cfg["tables"]["traffic"] |= {"basis": "if(f_system = '6', 'estimated', 'unknown')", "flags": {"given_to_group": "f_system <> '4'"}}
    rows = [row(i, f_system=str(i), aadt="900", date="2025-01-01T00:00:00.000") for i in (4, 5, 6)]
    assert {i: (r["basis"], r["flags"]) for i, r in run(con, cfg, tmp_path, rows)[0]["traffic"].items()} == {"4": ("unknown", []), "5": ("unknown", ["given_to_group"]), "6": ("estimated", ["given_to_group", "estimate_unexplained"])}


def test_fetch_resumes_after_last_page(cfg, tmp_path, monkeypatch):
    cfg["fetch"]["page_rows"] = 2
    ids, calls = [3, 5, 8], []

    def fake_get(url, params):
        calls.append(params["$where"])
        if len(calls) == 2:
            raise OSError("cut off")
        last = int(params["$where"].split("> ")[1]) if "shapeid >" in params["$where"] else 0
        page = [i for i in ids if i > last][:2]
        return gzip.compress(("shapeid\n" + "".join(f"{i}\n" for i in page)).encode()), {"X-SODA2-Truth-Last-Modified": "x"}

    monkeypatch.setattr(fetch, "get", fake_get)
    with pytest.raises(OSError):
        fetch.socrata_area(cfg, tmp_path, "US-RI")
    s = fetch.socrata_area(cfg, tmp_path, "US-RI")
    assert (s["rows"], s["pages"], s["done"]) == (3, 2, True)
    assert calls[2].endswith("shapeid > 5")
    assert json.loads((tmp_path / "US-RI/state.json").read_text()) == s


FILE_CFG = {
    "id": "xx_file", "fetch": {"method": "file"},
    "read": "select *, ST_GeomFromText(wkt) as line from read_csv('{dir}/a.csv', header=true, all_varchar=true)",
    "columns": {"source_record_id": "id", "direction": "'one_way'", "geometry": "line"},
    "extra": {"way": "way", "surface": "surface", "lanes": "lanes::int"},
    "tables": {"speed_limits": {"where": "true", "unit": "km/h", "value": "speed", "value_sql": "replace(speed, ' km/h', '')",
                                "basis": "'posted'", "valid_range": [5, 130], "usual_values": [15],
                                "applies_when": "case when school = 'y' then 'school' end", "other_limits": True}}}


def test_file_source_keeps_both_limits_and_flags_them(con, tmp_path):
    """No publisher totals; two limits on one road, digitised with different points; a crossing road is not a conflict."""
    (tmp_path / "a.csv").write_text("\n".join([
        "id,speed,school,way,surface,lanes,wkt",
        'base,60 km/h,,North,,,"LINESTRING (145 -37, 145 -37.01)"',
        'school,40 km/h,y,North,,,"LINESTRING (145 -37.002, 145 -37.003, 145 -37.004)"',
        'crossing,15 km/h,,East,gravel,2,"LINESTRING (144.99 -37.005, 145.01 -37.005)"',
        'elsewhere,60 km/h,,,,,"LINESTRING (146 -37, 146 -37.01)"']))
    convert.convert_area(con, FILE_CFG, "XX", tmp_path, tmp_path, {})
    rel = con.execute(f"select * from read_parquet('{tmp_path}/speed_limits/XX.parquet')")
    names = [d[0] for d in rel.description]
    r = {x[1]: dict(zip(names, x)) for x in rel.fetchall()}
    assert (r["base"]["speed_limit"], r["base"]["speed_limit_original"], r["base"]["applies_when"]) == (60, "60 km/h", None)
    assert r["base"]["flags"] == ["other_limit_on_line"]
    assert (r["school"]["applies_when"], r["school"]["flags"]) == ("school", ["conditional_limit", "other_limit_on_line"])
    assert r["crossing"]["flags"] == [] and r["elsewhere"]["flags"] == []
    assert json.loads(r["crossing"]["extra"]) == {"way": "East", "surface": "gravel", "lanes": 2}  # nulls are left out
    assert json.loads(r["base"]["extra"]) == {"way": "North"} and r["elsewhere"]["extra"] is None


def test_hpms_gains_only_an_empty_extra_column(con, cfg, tmp_path):
    r = run(con, cfg, tmp_path, [row(1, speed="55")])[0]["speed_limits"]["1"]
    assert r["extra"] is None and "applies_when" not in r


def test_file_fetch_resumes_and_checks_size(tmp_path, monkeypatch):
    data, asked = b"0123456789", []

    class Reply(io.BytesIO):
        def __init__(self, body, status, size):
            super().__init__(body)
            self.status, self.headers = status, {"ETag": '"v1"', "Last-Modified": "today", "Content-Length": str(size)}

    def fake_open(req, **_):
        asked.append(req.get_header("Range"))
        return Reply(data[:4], 200, 10) if len(asked) == 1 else Reply(data[4:], 206, 6)

    monkeypatch.setattr(fetch, "opened", fake_open)
    monkeypatch.setattr(fetch.time, "sleep", lambda s: None)
    cfg = {"fetch": {"method": "file", "files": {"a.bin": "https://example.org/a.bin"}}}
    s = fetch.file_area(cfg, tmp_path, "XX")
    assert (tmp_path / "XX/a.bin").read_bytes() == data and asked == [None, "bytes=4-"]
    assert s["done"] and s["bytes"] == 10 and fetch.file_area(cfg, tmp_path, "XX") == s and len(asked) == 2


def test_offset_between_two_copies_of_a_line():
    a = '{"type":"LineString","coordinates":[[5,52],[5,52.001]]}'
    assert validate.max_offset_m(a, '{"type":"MultiLineString","coordinates":[[[5,52],[5,52.0011]]]}') == pytest.approx(11.1, abs=.1)
    assert validate.max_offset_m(a, '{"type":"LineString","coordinates":[[5,52]]}') is None


def test_offset_by_shape_does_not_mind_the_direction():
    a, b = ('{"coordinates": [[10, 60], [10.001, 60], [10.001, 60.001]]}', '{"coordinates": [[10.001, 60.001], [10.001, 60], [10, 60]]}')
    assert validate.max_offset_m(a, b) > 50 and validate.max_offset_m(a, b, True) < 0.001


class FakeWfs:
    """A GeoServer with one layer whose keys can repeat and have gaps."""

    def __init__(self, keys, lose=()):
        self.keys, self.lose, self.asked = sorted(keys), lose, []

    def get(self, url, params):
        where = params.get("cql_filter", "")
        if params.get("resultType") == "hits":
            return gzip.compress(b'<x numberMatched="%d"/>' % len(self.keys)), {}
        self.asked.append(where)
        lo = int(where.split("> ")[1].strip("'")) + 1 if "> " in where else 0
        hi = 10**9
        if "between" in where:
            lo, hi = (int(x) for x in where.split("between ")[1].split(" and "))
        found = [k for k in self.keys if lo <= k <= hi and k not in self.lose][:params["count"]]
        return gzip.compress(("id,v\n" + "".join(f"{k},x\n" for k in found)).encode()), {}


def wfs_cfg(**layer):
    return {"fetch": {"method": "wfs", "url": "https://example.org/ows", "page_rows": 3, "layers": {"a": {"type": "w:a", "key": "id"} | layer}}}


def test_wfs_reads_every_row_and_goes_on_after_the_last_page(tmp_path, monkeypatch):
    server = FakeWfs([1, 2, 5, 8, 9, 20, 21])
    monkeypatch.setattr(fetch, "get", server.get)
    s = fetch.wfs_area(wfs_cfg(), tmp_path, "XX")
    assert (s["layers"]["a"]["rows"], len(s["files"]), s["done"]) == (7, 3, True)
    assert server.asked == ["", "id > 5", "id > 20"]
    assert fetch.wfs_area(wfs_cfg(), tmp_path, "XX") == s and len(server.asked) == 3


def test_wfs_notices_lost_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch, "get", FakeWfs([1, 2, 2, 2, 3]).get)  # the third 2 falls between the pages
    with pytest.raises(fetch.SourceChanged, match="rows read"):
        fetch.wfs_area(wfs_cfg() | {"fetch": wfs_cfg()["fetch"] | {"page_rows": 2}}, tmp_path, "XX")


def test_wfs_steps_over_gaps_and_keeps_repeated_keys(tmp_path, monkeypatch):
    server = FakeWfs([1, 1, 2, 300_000_065, 300_000_066])
    monkeypatch.setattr(fetch, "get", server.get)
    s = fetch.wfs_area(wfs_cfg(step=2) | {"fetch": wfs_cfg(step=2)["fetch"] | {"page_rows": 4}}, tmp_path, "XX")
    assert (s["layers"]["a"]["rows"], s["layers"]["a"]["pages"]) == (5, 2)


def test_wfs_refuses_a_range_that_fills_a_page(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch, "get", FakeWfs([1, 1, 1, 1, 2]).get)
    with pytest.raises(RuntimeError, match="make step smaller"):
        fetch.wfs_area(wfs_cfg(step=5), tmp_path, "XX")


def test_a_table_can_set_a_common_column_of_its_own(con, tmp_path):
    (tmp_path / "a.csv").write_text('id,speed,school,way,surface,lanes,wkt\n1,60 km/h,,,,,"LINESTRING (145 -37, 145 -37.01)"\n')
    limits = FILE_CFG["tables"]["speed_limits"] | {"columns": {"direction": "'both'"}}
    convert.convert_area(con, FILE_CFG | {"tables": {"speed_limits": limits}}, "XX", tmp_path, tmp_path, {})
    assert con.execute(f"select direction from read_parquet('{tmp_path}/speed_limits/XX.parquet')").fetchall() == [("both",)]


def test_unit_can_differ_by_area(con, tmp_path):
    (tmp_path / "a.csv").write_text('id,n,wkt\n1,120.5,"LINESTRING (145 -37, 145 -37.01)"\n')
    cfg = {"id": "xx", "areas": {"XX": {"unit": "passenger car units/day"}}, "read": FILE_CFG["read"], "columns": FILE_CFG["columns"], "tables": {
        "traffic": {"where": "true", "unit": "{unit}", "value": "n", "basis": "'unknown'", "valid_range": [1, 500000]}}}
    convert.convert_area(con, cfg, "XX", tmp_path, tmp_path, {})
    assert con.execute(f"select aadt, aadt_unit from read_parquet('{tmp_path}/traffic/XX.parquet')").fetchall() == [(120.5, "passenger car units/day")]


def test_observed_speeds_are_a_table_of_their_own(con, tmp_path):
    (tmp_path / "a.csv").write_text('id,speed,wkt\n1,25,"LINESTRING (145 -37, 145 -37.01)"\n2,x,"LINESTRING (145 -37, 145 -37.01)"\n')
    cfg = {"id": "xx", "areas": {"XX": None}, "read": FILE_CFG["read"], "columns": FILE_CFG["columns"], "tables": {
        "observed_speeds": {"where": "true", "unit": "mph", "value": "speed", "basis": "'counted'", "valid_range": [1, 130]}}}
    convert.convert_area(con, cfg, "XX", tmp_path, tmp_path, {})
    rel = con.execute(f"select mean_speed_original, mean_speed_unit, mean_speed, mean_speed_kmh, flags from read_parquet('{tmp_path}/observed_speeds/XX.parquet') order by source_record_id")
    assert rel.fetchall() == [("25", "mph", 25.0, 40.2, []), ("x", "mph", None, None, ["not_a_number"])]  # 25 is no unusual step: it is not a limit


class ArcGIS:
    """Answers like a feature service with the given object ids; `edits` are the edit dates it reports, one after the other."""
    def __init__(self, ids, edits=(1000,), sort=True, fail=()):
        self.ids, self.edits, self.sort, self.fail, self.asked = ids, list(edits), sort, list(fail), []

    def __call__(self, request, **kw):
        q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlparse(request.full_url).query).items()}
        self.asked.append(q)
        if q.get("returnCountOnly"):
            reply = {"count": len(self.ids)}
        elif "where" not in q:
            edit = self.edits.pop(0) if len(self.edits) > 1 else self.edits[0]
            reply = {"objectIdField": "FID", "editingInfo": {"dataLastEditDate": edit}}
        elif self.fail:
            reply = {"error": {"code": self.fail.pop(0), "message": "no"}}
        else:
            last = int(q["where"].rsplit("FID > ", 1)[1]) if "FID > " in q["where"] else -1
            ids = [i for i in self.ids if i > last]
            ids = (sorted(ids) if self.sort else ids)[:int(q["resultRecordCount"])]
            reply = {"features": [{"properties" if q["f"] == "geojson" else "attributes": {"FID": i}} for i in ids]}
        return FakeReply(json.dumps(reply).encode())


class FakeReply(io.BytesIO):
    headers = {}


def arcgis(tmp_path, monkeypatch, server, **layer):
    monkeypatch.setattr(fetch, "opened", server)
    monkeypatch.setattr(fetch.time, "sleep", lambda s: None)
    layer = {"url": "https://example.org/FeatureServer/0", "columns": "speed", "where": "x = 'a'"} | layer
    return fetch.arcgis_area({"fetch": {"method": "arcgis", "page_rows": 2, "layers": {"a": layer}}}, tmp_path, "XX")


def ogc_server(asked, pages, counted):
    """An OGC API whose pages name the next one by a cursor."""
    def get(url, params, check=None):
        at = int(dict(params).get("cursor", 0))
        asked.append(at)
        links = [{"rel": "next", "href": f"{url}?cursor={at + 1}&limit=2"}] if at + 1 < len(pages) else []
        return gzip.compress(json.dumps({"features": pages[at], "links": links, **counted}).encode()), {}
    return get


def ogc_cfg():
    return {"fetch": {"method": "ogcapi", "page_rows": 2, "layers": {"a": {"url": "https://example.org/collections/a/items"}}}}


def test_ogcapi_follows_the_next_link_and_goes_on_where_it_stopped(tmp_path, monkeypatch):
    asked, pages = [], [[{"id": 1}, {"id": 2}], [{"id": 3}, {"id": 4}], [{"id": 5}]]
    whole = ogc_server(asked, pages, {})

    def breaks(url, params, check=None):
        if len(asked) == 1:
            raise RuntimeError("cut off")
        return whole(url, params)
    monkeypatch.setattr(fetch, "get", breaks)
    with pytest.raises(RuntimeError):
        fetch.ogcapi_area(ogc_cfg(), tmp_path, "XX")
    monkeypatch.setattr(fetch, "get", whole)
    s = fetch.ogcapi_area(ogc_cfg(), tmp_path, "XX")
    assert asked == [0, 1, 2] and (s["layers"]["a"]["rows"], len(s["files"]), s["done"]) == (5, 3, True)
    assert "no_count" in s["layers"]["a"] and fetch.ogcapi_area(ogc_cfg(), tmp_path, "XX") == s and len(asked) == 3


def test_ogcapi_notices_lost_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch, "get", ogc_server([], [[{"id": 1}, {"id": 2}], [{"id": 3}]], {"numberMatched": 4}))
    with pytest.raises(RuntimeError, match="3 rows read, the server counted 4"):
        fetch.ogcapi_area(ogc_cfg(), tmp_path, "XX")


def test_arcgis_reads_every_row_once_and_does_not_ask_again(tmp_path, monkeypatch):
    server = ArcGIS([7, 0, 3, 12, 9], fail=[500])  # an error inside a reply with status 200 is tried again
    s = arcgis(tmp_path, monkeypatch, server)
    pages = [json.loads(gzip.decompress((tmp_path / "XX" / f).read_bytes()))["features"] for f in s["files"]]
    assert [r["properties"]["FID"] for p in pages for r in p] == [0, 3, 7, 9, 12]
    assert s["done"] and s["layers"]["a"]["rows"] == 5 and s["source_modified"] == "1970-01-01T00:00:01Z"
    first = next(q for q in server.asked if "outFields" in q)
    assert first["outFields"] == "FID,speed" and first["where"] == "(x = 'a')"
    asked = len(server.asked)
    assert arcgis(tmp_path, monkeypatch, server) == s and len(server.asked) == asked


def test_arcgis_layer_of_each_area_has_an_address_of_its_own(tmp_path, monkeypatch):
    server = ArcGIS([1, 2, 3])
    monkeypatch.setattr(fetch, "opened", server)
    monkeypatch.setattr(fetch.time, "sleep", lambda s: None)
    layers = {"a": {"url": "https://example.org/ROADS_{code}_2022/FeatureServer/0", "columns": "speed"}}
    s = fetch.arcgis_area({"fetch": {"method": "arcgis", "page_rows": 2, "layers": layers}, "areas": {"US-OK": "OK"}}, tmp_path, "US-OK")
    assert s["done"] and all(f["url"].startswith("https://example.org/ROADS_OK_2022/FeatureServer/0/query?") for f in s["files"].values())
    assert layers["a"]["url"].count("{code}") == 1  # the config itself stays as it is for the next area


def test_arcgis_goes_on_where_it_stopped(tmp_path, monkeypatch):
    with pytest.raises(RuntimeError, match="HTTP 400"):  # a wrong request is not tried again
        arcgis(tmp_path, monkeypatch, stopped := ArcGIS([1, 2, 3], fail=[400]))
    assert sum("outFields" in q for q in stopped.asked) == 1
    assert arcgis(tmp_path, monkeypatch, ArcGIS([1, 2, 3]))["layers"]["a"]["rows"] == 3


def test_arcgis_reads_plain_json_from_a_server_without_geojson(tmp_path, monkeypatch):
    server = ArcGIS([1, 2, 3])
    s = arcgis(tmp_path, monkeypatch, server, params={"f": "json", "outSR": 2193})
    assert s["done"] and s["layers"]["a"]["rows"] == 3
    assert {(q["f"], q["outSR"]) for q in server.asked if "outFields" in q} == {("json", "2193")}


def test_arcgis_refuses_a_layer_that_was_changed_meanwhile(tmp_path, monkeypatch):
    for edits in [1000, 2000], [2000]:  # and does so again when it is run again
        with pytest.raises(fetch.SourceChanged, match="rows read"):
            arcgis(tmp_path, monkeypatch, ArcGIS([1, 2, 3], edits=edits))


def test_arcgis_waits_for_a_layer_that_is_being_filled(tmp_path, monkeypatch):
    with pytest.raises(RuntimeError, match="only 2 rows"):
        arcgis(tmp_path, monkeypatch, ArcGIS([1, 2]), at_least=3)
    assert arcgis(tmp_path, monkeypatch, ArcGIS([1, 2, 3]), at_least=3)["layers"]["a"]["rows"] == 3


def test_arcgis_refuses_pages_that_are_not_sorted(tmp_path, monkeypatch):
    with pytest.raises(RuntimeError, match="does not sort"):
        arcgis(tmp_path, monkeypatch, ArcGIS([5, 1, 3], sort=False))


def nvdb(tmp_path, monkeypatch, ids, count):
    asked = []

    def server(request, **kw):
        asked.append(request)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlparse(request.full_url).query).items()}
        assert request.get_header("X-client") == "road-data-pipeline" and q["tidspunkt"] == "2026-12-21"
        if "/statistikk" in request.full_url:
            return FakeReply(json.dumps({"antall": count}).encode())
        at = int(q.get("start", 0))
        page = ids[at:at + 2]
        after = {"neste": {"start": str(at + 2)}} if page else {}  # the last page with rows also names a next one
        return FakeReply(json.dumps({"objekter": page, "metadata": {"returnert": len(page), **after}}).encode())
    monkeypatch.setattr(fetch, "opened", server)
    monkeypatch.setattr(fetch.time, "sleep", lambda s: None)
    cfg = {"fetch": {"method": "nvdb", "url": "https://example.org/v", "page_rows": 2, "params": {"tidspunkt": "2026-12-21"}, "layers": {"a": 105}}}
    return fetch.nvdb_area(cfg, tmp_path, "XX"), asked


def test_nvdb_follows_the_pages_and_checks_the_count(tmp_path, monkeypatch):
    s, asked = nvdb(tmp_path, monkeypatch, list(range(5)), 5)
    assert s["done"] and s["layers"]["a"]["rows"] == 5 and len(s["files"]) == 3 and len(asked) == 5
    assert nvdb(tmp_path, monkeypatch, [], 5) == (s, [])


def test_nvdb_notices_lost_rows(tmp_path, monkeypatch):
    for attempt in range(2):
        with pytest.raises(fetch.SourceChanged, match="rows read"):
            nvdb(tmp_path, monkeypatch, list(range(5)), 6)


def test_the_plates_of_a_post_are_asked_for_by_id(tmp_path, monkeypatch):
    asked = []

    def get(url, params, headers=None):
        asked.append(params)
        ids = [int(i) for i in params["ider"].split(",") if i != "300"]  # 300 has ended
        return gzip.compress(json.dumps({"objekter": [{"id": i} for i in ids], "metadata": {"returnert": len(ids)}}).encode()), None
    monkeypatch.setattr(fetch, "get", get)
    monkeypatch.setattr(fetch.time, "sleep", lambda s: None)
    cfg = {"fetch": {"method": "nvdb", "url": "https://example.org/v", "page_rows": 2, "params": {"tidspunkt": "2026-12-22"}, "layers": {"posts": {"type": 95, "of": "signs", "gone": 1}}}}
    (tmp_path / "XX").mkdir()
    page = {"objekter": [{"relasjoner": {"foreldre": [{"type": {"id": 95}, "vegobjekter": [i]}, {"type": {"id": 7}, "vegobjekter": [9]}]}} for i in range(151, 301)] + [{}]}
    (tmp_path / "XX/signs.00001.json.gz").write_bytes(gzip.compress(json.dumps(page).encode()))
    assert fetch.nvdb_area(cfg, tmp_path, "XX")["layers"]["posts"]["rows"] == 149 and [len(a["ider"].split(",")) for a in asked] == [100, 50]
    cfg["fetch"]["layers"]["posts"].pop("gone")
    with pytest.raises(fetch.SourceChanged, match="149 rows read, 150 asked for"):
        (tmp_path / "YY").mkdir()
        (tmp_path / "YY/signs.00001.json.gz").write_bytes((tmp_path / "XX/signs.00001.json.gz").read_bytes())
        fetch.nvdb_area(cfg, tmp_path, "YY")


def test_connect_takes_threads_and_memory_from_the_environment(monkeypatch):
    monkeypatch.setenv("RST_THREADS", "2")
    monkeypatch.setenv("RST_MEMORY", "2GB")
    threads, memory = convert.connect().execute("select current_setting('threads'), current_setting('memory_limit')").fetchone()
    assert threads == 2 and memory.startswith("1.8")  # 2 GB is 1.8 GiB


def test_plain_files_beside_layers_share_the_state(tmp_path, monkeypatch):
    server, files = ArcGIS([1, 2, 3], fail=[400]), []

    def either(request, **kw):
        if "FeatureServer" in request.full_url:
            return server(request)
        files.append(request.full_url)
        reply = FakeReply(b"0123")
        reply.status, reply.headers = 200, {"Content-Length": "4", "Last-Modified": "today"}
        return reply
    monkeypatch.setattr(fetch, "opened", either)
    cfg = {"areas": {"XX": "7"}, "fetch": {"method": "arcgis", "page_rows": 2, "files": {"v{code}.xlsx": "https://example.org/{code}"},
                                           "layers": {"a": {"url": "https://example.org/FeatureServer/0"}}}}
    with pytest.raises(RuntimeError, match="HTTP 400"):
        fetch.arcgis_area(cfg, tmp_path, "XX")
    s = fetch.arcgis_area(cfg, tmp_path, "XX")  # the file is not fetched a second time
    assert files == ["https://example.org/7"] and (tmp_path / "XX/v7.xlsx").read_bytes() == b"0123"
    assert list(s["files"]) == ["v7.xlsx", "a.00001.json.gz", "a.00002.json.gz"] and s["done"]
    assert s["files"]["v7.xlsx"] == {"url": "https://example.org/7", "bytes": 4, "modified": "today", "sha256": hashlib.sha256(b"0123").hexdigest()}
    assert s["bytes"] == sum(f["bytes"] for f in s["files"].values()) and s["source_modified"] == "1970-01-01T00:00:01Z"


def test_files_of_another_day_are_not_mixed(tmp_path, monkeypatch):
    cfg = {"fetch": {"method": "file", "files": {"a": "https://example.org/a", "b": "https://example.org/b"}}}
    (tmp_path / "XX").mkdir()
    for hours, expected in (30, "another edition"), (2, "no more"):
        then = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - hours * 3600))
        (tmp_path / "XX/state.json").write_text(json.dumps({"done": False, "files": {"a": {}}, "source_modified": None,
                                                            "seconds": 0, "bytes": 0, "retrieved_at": then}))
        monkeypatch.setattr(fetch, "download", lambda *a: (_ for _ in ()).throw(RuntimeError("no more")))
        with pytest.raises(RuntimeError, match=expected):
            fetch.file_area(cfg, tmp_path, "XX")


ZIP = io.BytesIO()
with zipfile.ZipFile(ZIP, "w") as z:
    z.writestr("a.txt", bytes(5 << 20))  # stored as it is; downloads go to disk in blocks of 1 MB
ZIP = ZIP.getvalue()


@pytest.fixture
def server():
    """A real server on this machine. `replies` are used one after the other: (body, how), how being `length`, `chunked` or `closed`,
    with ` cut` after it for a connection that breaks off in the middle."""
    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self):
            if self.path == "/robots.txt":  # there is none
                return self.send_error(404)
            asked.append(self.headers.get("Range"))
            body, how = replies.pop(0)
            start = int(asked[-1][6:-1]) if asked[-1] else 0
            if start and start >= len(body):
                self.send_response(416)
                self.send_header("Content-Length", "0")
                return self.end_headers()
            body = body[start:]
            self.send_response(206 if start else 200)
            self.send_header("ETag", '"v1"')
            how, _, cut = how.partition(" ")
            if how == "length":
                self.send_header("Content-Length", str(len(body)))
            elif how == "chunked":
                self.send_header("Transfer-Encoding", "chunked")
            self.send_header("Connection", "close")
            self.end_headers()
            body = body[:len(body) // 2] if cut == "cut" else body
            self.wfile.write(b"%x\r\n%s\r\n" % (len(body), body) + (b"" if cut else b"0\r\n\r\n") if how == "chunked" else body)
            self.close_connection = True

        def log_message(self, *a):
            pass
    asked, replies = [], []
    s = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_port}/x", replies, asked
    s.shutdown()
    s.server_close()


@pytest.mark.parametrize("ways, ranges, note", [
    (["length cut", "length"], 1, None),
    (["chunked"], 0, "chunked reply, read to its last chunk"),
    (["chunked cut", "chunked"], 1, "chunked reply, read to its last chunk"),  # goes on where it stopped
    (["chunked nolast", "chunked"], 1, "chunked reply, read to its last chunk"),  # all bytes came, but not the end mark
    (["closed"], 0, "connection closed at the end; the zip file opens and is whole"),
    (["closed cut", "closed"], 0, "connection closed at the end; the zip file opens and is whole")])
def test_download_without_a_size_still_notices_a_cut(server, tmp_path, monkeypatch, ways, ranges, note):
    url, replies, asked = server
    monkeypatch.setattr(fetch.time, "sleep", lambda s: None)
    replies += [(ZIP, how) for how in ways]
    record = fetch.download(tmp_path, "a.zip", url)
    assert (tmp_path / "a.zip").read_bytes() == ZIP and record["bytes"] == len(ZIP) and record.get("no_size_given") == note
    assert not replies and sum(r is not None for r in asked) == ranges


def test_copies_of_one_file_have_dates_close_together():
    day = "Tue, 15 Dec 2026 {} GMT".format
    assert fetch.close_in_time(day("12:07:52"), day("12:08:20")) and not fetch.close_in_time(day("12:07:52"), day("14:08:20")) and not fetch.close_in_time("today", "friday") and not fetch.close_in_time(None, "today")


@pytest.mark.parametrize("changed", [False, True])
def test_download_goes_on_by_date_when_servers_of_one_name_differ(tmp_path, monkeypatch, changed):
    """Each server has an ETag of its own (INEGI, 2026). A file with another date is another file and is read from its start."""
    asked = []

    class Reply(io.BytesIO):
        def __init__(self, start, status, body):
            super().__init__(body)
            self.status, self.headers = status, {"ETag": f'"{len(asked)}"', "Last-Modified": "friday" if changed and len(asked) > 1 else "today", "Content-Length": str(len(ZIP) - start)}
            self.headers |= {"Content-Range": f"bytes {start}-{len(ZIP) - 1}/{len(ZIP)}"} if status == 206 else {}

    def fake_open(req, **_):
        start, by = int((req.get_header("Range") or "bytes=0-")[6:-1]), req.get_header("If-range")
        asked.append((start, by))
        if by:  # the tag of another server
            start = 0
        return Reply(start, 206 if start else 200, ZIP[start:] if len(asked) > (1 if changed else 5) else ZIP[start:start + (1 << 20)])

    monkeypatch.setattr(fetch, "opened", fake_open)
    monkeypatch.setattr(fetch.time, "sleep", lambda s: None)
    monkeypatch.setattr(fetch, "WORTH", 1 << 20)
    record = fetch.download(tmp_path, "a.zip", "https://example.org/a.zip")
    assert (tmp_path / "a.zip").read_bytes() == ZIP and ("pieces" in record) == (not changed)
    M = 1 << 20
    assert asked == ([(0, None), (M, '"1"')] if changed else [(0, None), (M, '"1"'), (M, None), (2 * M, None), (3 * M, None), (4 * M, None)])


def test_download_starts_again_when_nothing_is_left_to_go_on_with(server, tmp_path, monkeypatch):
    url, replies, asked = server
    monkeypatch.setattr(fetch.time, "sleep", lambda s: None)
    body = bytes(1 << 20)
    replies += [(body, "chunked nolast"), (body, "chunked"), (body, "chunked")]
    assert fetch.download(tmp_path, "a", url)["bytes"] == 1 << 20 and asked == [None, f"bytes={1 << 20}-", None]


def test_download_warns_when_a_cut_cannot_be_seen(server, tmp_path, capsys):
    url, replies, _ = server
    replies.append((b"id,speed", "closed"))
    assert fetch.download(tmp_path, "a.csv", url)["no_size_given"].startswith("NOT CHECKED") and "warning" in capsys.readouterr().out


def test_download_reads_gzip_to_the_end(tmp_path):
    whole = gzip.compress(b"abc" * 1000)
    (tmp_path / "a").write_bytes(whole)
    assert fetch.opens(tmp_path / "a") == "gzip"
    (tmp_path / "a").write_bytes(whole[:-10])
    with pytest.raises(OSError, match="cut or broken"):
        fetch.opens(tmp_path / "a")


def test_the_grid_finds_what_the_plain_question_finds(con):
    """line_overlaps() against its own definition, asked of every two pieces: crowded short lines, lines on lines, there and back, over the sides of cells, pieces of many cells, one record with two values, heights, several parts."""
    draw, lines = random.Random(3), []
    for n in range(260):
        x, y, step = 10 + draw.random() * 0.004, 60 + draw.random() * 0.002, draw.choice([0.00001, 0.0002, 0.0006, 0.004])
        line = [(x, y)]
        for _ in range(draw.randint(1, 6)):
            line.append((line[-1][0] + draw.uniform(-step, step), line[-1][1] + draw.uniform(-step, step)))
        lines.append((f"r{n}", draw.choice([30, 50]), line))
        if n % 3 == 0:  # the same road again, moved by up to 3 m, other points on it, or the other way
            off = draw.choice([0, 0.00001, 0.000019, 0.000021, 0.00003])
            again = [(a, b + off) for a, b in line] + ([(line[-1][0] + step, line[-1][1])] if n % 2 else [])
            lines.append((f"r{n}" if n % 4 == 0 else f"s{n}", draw.choice([30, 50, None]), again[::draw.choice([1, -1])]))
    wkt = lambda g: "LINESTRING(" + ", ".join(f"{x!r} {y!r}" for x, y in g) + ")"
    con.execute("create or replace table crowd (id varchar, value int, geometry geometry)")
    con.executemany("insert into crowd values (?, ?, ST_GeomFromText(?))", [(i, v, wkt(g)) for i, v, g in lines] + [("two", 50, f"MULTI{wkt(lines[0][2]).replace('(', '((', 1)}, {wkt(lines[1][2]).removeprefix('LINESTRING')})"), ("dot", 50, "POINT(10 60)")])
    plain = """with p as (select id, value, unnest(ST_Dump(geometry)).geom g from crowd where value is not null and ST_Dimension(geometry) = 1),
        t as (select id, value, unnest(range(1, ST_NPoints(g)::int)) k, g from p),
        l as (select row_number() over () s, id, value, ST_MakeLine(ST_PointN(g, k::int), ST_PointN(g, k::int + 1)) line from t where not ST_Equals(ST_PointN(g, k::int), ST_PointN(g, k::int + 1))),
        e as (select *, ST_X(ST_StartPoint(line)) x1, ST_Y(ST_StartPoint(line)) y1, ST_X(ST_EndPoint(line)) x2, ST_Y(ST_EndPoint(line)) y2 from l),
        h as (select *, ST_Point((x1 + x2) / 2, (y1 + y2) / 2) middle, atan2(y2 - y1, (x2 - x1) * cos(radians(y1))) heading from e)
        select a.id, b.id, round(min(ST_Length_Spheroid(a.line)), 6), bool_or(a.value <> b.value), bool_or(abs(cos(a.heading - b.heading)) > 0.9 and
            ((ST_X(a.middle) - b.x1) * (b.x2 - b.x1) * pow(cos(radians(b.y1)), 2) + (ST_Y(a.middle) - b.y1) * (b.y2 - b.y1)) / (pow((b.x2 - b.x1) * cos(radians(b.y1)), 2) + pow(b.y2 - b.y1, 2)) between -0.0001 and 1.0001)
        from h a cross join h b where ST_Distance(a.middle, b.line) <= 0.00002 group by a.s, a.id, b.id having bool_or(abs(cos(a.heading - b.heading)) > 0.9)"""
    want = sorted(con.execute(plain).fetchall())
    for what in ("geometry", "ST_Force3DZ(geometry, 5.0)"):
        for strip in (10**9, 100):
            convert.line_overlaps(con, f"select id, value, {what} as geometry from crowd", strip=strip)
            assert sorted(con.execute("select a, b, round(m, 6), differs, beside from line_pairs").fetchall()) == want
    assert len(want) > 1.3 * len({(a, m) for a, _, m, *_ in want}) and any(r[3] and r[0] == r[1] for r in want) and any(not r[4] for r in want)
    pairs = con.execute("select sum(m / n) / 1000 from (select min(m) m, count(*) n from line_pairs group by s)").fetchone()[0]
    con.execute("create or replace view crowd_ as select id as source_record_id, value, geometry from crowd")
    assert validate.km_once(con, "crowd_", "value") == pytest.approx(pairs, rel=1e-9)


def test_overlaps_in_strips_equal_one_pass(con):
    """Pairs at the edges of the strips are neither lost nor counted twice: lines on an edge, across it, on both sides of it, longer than a strip."""
    level = [(f"on{k}", [(10, 60.5), (10.001, 60.5)]) for k in range(6)]                         # most pieces: so the cuts lie on 60.5
    beside = [("above", [(10, 60.500009), (10.001, 60.500009)]), ("below", [(10, 60.499991), (10.001, 60.499991)])]  # 1 m to each side
    long = [("long", [(11, 60), (11, 61)]), ("long_back", [(11, 61), (11, 60)])]                 # one piece through every strip
    short = [("short", [(11, 60 + k / 20) for k in range(21)])]                                  # the same line in 20 pieces
    lines = level + beside + long + short
    con.execute("create or replace table strips (id varchar, value int, geometry geometry)")
    con.executemany("insert into strips values (?, ?, ST_GeomFromText(?))",
                    [(i, n, "LINESTRING(" + ", ".join(f"{x} {y}" for x, y in g) + ")") for n, (i, g) in enumerate(lines)])
    seen = []
    for strip in (10**9, 7, 3, 1):
        convert.line_overlaps(con, "from strips", strip=strip)
        # s is numbered anew each time, so the pairs are compared by row, length and how often they occur
        seen.append(con.execute("select a, b, round(m, 3), differs, count(*) from line_pairs group by all order by all").fetchall())
        assert con.execute("select count(*) = count(distinct (s, b)) from line_pairs").fetchone()[0]
    assert seen[1:] == seen[:1] * 3
    count = lambda a, b: sum(r[4] for r in seen[0] if r[:2] == (a, b))
    near = {i for i, _ in level + beside}
    assert all(count(a, b) == 1 for a in near for b in near)
    assert [count("short", b) for b in ("short", "long", "long_back", "on0")] == [20, 20, 20, 0]
    assert count("long", "short") == 1 and count("long", "long_back") == 1


def test_files_added_to_the_config_later_are_fetched(tmp_path, monkeypatch, capsys):
    asked = []
    monkeypatch.setattr(fetch, "download", lambda folder, name, url, cookies: (asked.append(name), (folder / name).write_text(url),
                        {"url": url, "bytes": 4, "modified": None, "sha256": "x"})[2])
    cfg = {"areas": {"XX": None}, "fetch": {"method": "file", "files": {"2022.csv": "u22"}}}
    fetch.file_area(cfg, tmp_path, "XX")
    path = tmp_path / "XX" / "state.json"
    path.write_text(json.dumps(json.loads(path.read_text()) | {"retrieved_at": "2020-01-01T00:00:00Z"}))
    cfg["fetch"]["files"]["2023.csv"] = "u23"
    with pytest.raises(SystemExit, match="2023.csv is in the config but was not fetched"):
        convert.convert(cfg | {"id": "x"}, tmp_path, tmp_path, ["XX"], tmp_path)
    s = fetch.file_area(cfg, tmp_path, "XX")
    assert asked == ["2022.csv", "2023.csv"] and "2023.csv is not there" in capsys.readouterr().out
    # The added file has a date of its own.
    assert s["files"]["2023.csv"]["retrieved_at"][:4] > "2020" and "retrieved_at" not in s["files"]["2022.csv"] and s["retrieved_at"][:4] == "2020"
    (tmp_path / "XX" / "2022.csv").unlink()  # one that is gone from the disk is fetched again, one that is there is not
    fetch.file_area(cfg, tmp_path, "XX")
    assert asked == ["2022.csv", "2023.csv", "2022.csv"]
    fetch.file_area(cfg, tmp_path, "XX")
    assert len(asked) == 3


def test_convert_refuses_a_source_without_rows(tmp_path):
    folder = tmp_path / "raw" / "XX"
    folder.mkdir(parents=True)
    (folder / "state.json").write_text(json.dumps({"done": True, "files": {"a.csv": {}}}))
    (folder / "a.csv").write_text("id,speed\n")
    cfg = {"id": "x", "fetch": {"files": {"a.csv": "u"}}, "areas": {"XX": None}, "read": "select * from read_csv('{dir}/a.csv', header=true, all_varchar=true)",
           "geometry": "none", "columns": {"source_record_id": "id"},
           "tables": {"speed_limits": {"where": "true", "unit": "km/h", "value": "speed", "basis": "'posted'", "valid_range": [5, 130]}}}
    out = tmp_path / "out"
    out.mkdir()
    with pytest.raises(ValueError, match="XX, speed_limits: no rows were read"):
        convert.convert(cfg, tmp_path / "raw", out, ["XX"], tmp_path)
    assert not list(out.rglob("*.parquet"))
    (folder / "a.csv").write_text("id,speed\n1,50\n")
    convert.convert(cfg, tmp_path / "raw", out, ["XX"], tmp_path)
    assert len(list(out.rglob("*.parquet"))) == 1


@pytest.mark.parametrize("packed", [False, True])
def test_unpack_gives_the_zip_contents_and_cleans_up(tmp_path, packed):
    folder, tmp, out = tmp_path / "raw" / "XX", tmp_path / "tmp", tmp_path / "out"
    for d in (folder, tmp, out):
        d.mkdir(parents=True)
    (folder / "state.json").write_text(json.dumps({"done": True, "files": {"a.zip": {}}}))
    with zipfile.ZipFile(folder / "a.zip", "w") as z:
        z.writestr("in/a.csv", "id,speed\n1,50\n")
    cfg = {"id": "x", "fetch": {"files": {"a.zip": "u"}}, "areas": {"XX": None}, "unpack": ["a.zip"],
           "read": "select * from read_csv('{unpacked}/in/a.csv', header=true, all_varchar=true)", "geometry": "none", "columns": {"source_record_id": "id"},
           "tables": {"speed_limits": {"where": "true", "unit": "km/h", "value": "speed", "basis": "'posted'", "valid_range": [5, 130]}}}
    if packed:
        cfg |= {"unpack_as": "gzip", "read": cfg["read"].replace("a.csv", "a.csv.gz")}
    convert.convert(cfg, tmp_path / "raw", out, ["XX"], tmp)
    assert (out / "speed_limits" / "XX.parquet").exists() and not list(tmp.glob("x_*"))
    if not packed:  # the sample can read the same folder
        cfg["sample"] = {"against": "the same file", "sql": "select id, speed, null::geometry from read_csv('{unpacked}/in/a.csv', header=true, all_varchar=true) where id in ({ids})"}
        validate.check_file_sample(cfg, tmp_path / "raw", out, ["XX"], tmp)
        assert json.loads((out / "sample_check.json").read_text())["speed_limits"]["matching"] == 1 and not list(tmp.glob("x_*"))
        with pytest.raises(ValueError, match="one area"):
            validate.check_file_sample(cfg | {"areas": {"XX": None, "YY": None}}, tmp_path / "raw", out, ["XX"], tmp)


def test_one_value_on_unsigned_roads_of_hpms_2025(con):
    """The flag's SQL in the config: 90% of a class with one kind of route sign, 20 km or more, 10 roads or more, only without an Interstate, US or state sign."""
    rule = provenance.config(REPO / "pipelines/us_fhwa_hpms_2025.yaml")["tables"]["speed_limits"]["flags"]["suspected_class_default"]
    def flagged(*rows, roads=10):
        """rows: (id, route signing, class, facility type, miles, limit); further roads of no length are added up to the number of roads"""
        rows += tuple((f"x{i}", rows[0][1], rows[0][2], "2", "0", "35") for i in range(1, roads))
        con.execute("create or replace temp table roads as select * from (values " + ", ".join(str(r).replace("None", "null") for r in rows) + ") t(id, route_signing, f_system, facility_type, sectionlength, speed_limit)")
        return {i for i, f in con.execute(f"select id, {rule} from (select *, null as routename, case when id[1] = 'x' then id else 'one' end as route_id from roads)").fetchall() if f and i[0] != "x"}
    def signed(code, cls="4"):
        return (("a", code, cls, "2", "13", "35"), ("b", code, cls, "2", "1", "60"), ("c", code, cls, "6", "9", "35"), ("d", code, cls, "6", "30", "60"),
                ("e", code, cls, "2", "90", "999"), ("f", "4", cls, "2", "90", "70"))
    for code in ("8", "1", None):
        assert flagged(*signed(code)) == {"a", "c"}  # the state's own road (f), the code 999 and the other side (6) have no vote
    assert flagged(*signed("2")) == flagged(*signed("3")) == flagged(*signed("4")) == flagged(*signed("8", "2")) == flagged(*signed("8", None)) == set()
    assert flagged(*signed("8"), roads=9) == set()
    assert flagged(("a", "8", "3", "2", "12", "35")) == set()  # 12 miles are under 20 km
    assert flagged(*signed("8"), ("g", "8", "4", "2", "1", "40")) == set()  # 13 of 15 miles


def test_one_value_in_a_county_of_hpms_2024(con):
    """The flag's SQL in the config: 90% of a class of 20 km or more in a county, one side of the road counted, not on Interstates and not in Missouri."""
    rule = provenance.config(REPO / "pipelines/us_fhwa_hpms_2024.yaml")["flags"]["suspected_class_default"]
    def flagged(area, *rows):
        """rows: (id, county, class, facility type, miles, limit)"""
        con.execute("create or replace temp table counties as select * from (values " + ", ".join(str(r).replace("None", "null") for r in rows) + ") t(id, county_id, f_system, facility_type, sectionlength, speed_limit)")
        return {i for i, f in con.execute(f"select id, {rule} from (select *, '{area}' as area from counties)").fetchall() if f}
    full = (("a", "1", "7", "2", "13", "55"), ("b", "1", "7", "2", "1", "35"), ("c", "1", "7", "6", "9", "55"), ("d", "1", "7", "6", "30", "35"))
    assert flagged("US-SD", *full) == {"a", "c"} and flagged("US-MO", *full) == set()  # the other side (6) has the flag and no vote
    third = tuple(r[:2] + ("3",) + r[3:] for r in full)
    assert flagged("US-WI", *third) == set() and flagged("US-SD", *third) == flagged("US-WI", *full) == {"a", "c"}  # Wisconsin's principal arterials are exempt
    assert flagged("US-SD", *full[:1]) == {"a"} and flagged("US-SD", ("a", "1", "7", "2", "12", "55")) == set()  # 12 miles are under 20 km
    assert flagged("US-SD", *full, ("e", "1", "7", "2", "1", "40")) == set()  # 13 of 15 miles
    assert flagged("US-SD", ("a", "1", "1", "2", "50", "75"), ("b", None, "7", "2", "50", "55"), ("c", "1", None, "2", "50", "55")) == set()
