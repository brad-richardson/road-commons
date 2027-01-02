import copy, json, pathlib, re, zipfile

import pytest, yaml

import check
from rst import convert, events, provenance, validate

REPO = pathlib.Path(__file__).resolve().parent.parent
CFG = {
    "id": "xx_file", "fetch": {"method": "file"}, "areas": {"XX": None},
    "read": "select *, ST_GeomFromText(wkt) as line from read_csv('{dir}/a.csv', header=true, all_varchar=true)",
    "columns": {"source_record_id": "id", "direction": "'both'", "geometry": "line"},
    "tables": {"speed_limits": {"where": "true", "unit": "km/h", "value": "speed", "basis": "'posted'", "valid_range": [5, 130]}}}
RECORD = {
    "id": "xx_file", "name": "Limits", "publisher": "Roads Office", "region": "X", "landing_url": "https://roads.test",
    "updated": "2026-12", "coverage_notes": "all roads", "quality_notes": "it's fine", "license": {
        "name": "CC BY 4.0", "url": "https://creativecommons.org/licenses/by/4.0/", "redistribute": "yes", "evidence": "read",
        "attribution": "Roads Office's limits, CC BY 4.0", "spdx": "CC-BY-4.0", "dataset_terms_url": "https://roads.test/terms",
        "commercial_use": "yes", "derivatives": "yes", "attribution_required": "yes", "share_alike": "no",
        "other_conditions": None, "third_party": None, "read_on": "2026-12-21", "how": "page"}}


@pytest.fixture(scope="module")
def con():
    return convert.connect()


@pytest.fixture
def done(con, tmp_path):
    """A small source, converted and described as the real ones are."""
    raw, out = tmp_path / "raw", tmp_path / "out"
    (raw / "XX").mkdir(parents=True)
    (raw / "licence").mkdir()
    (raw / "XX/a.csv").write_text('id,speed,wkt\n1,50,"LINESTRING (5 52, 5 52.01)"\n2,80,"LINESTRING (6 52, 6 52.01)"\n')
    (raw / "XX/state.json").write_text(json.dumps({"done": True, "source_modified": "Mon, 21 Dec 2026 18:16:20 GMT", "files": {
        "a.csv": {"url": "https://roads.test/a.csv", "bytes": 9, "modified": None, "sha256": "ab" * 32}}}))
    (raw / "robots.json").write_text(json.dumps({"https://roads.test": {"read_at": "2026-12-22T05:00:00Z", "status": 404, "text": ""}}))
    page = raw / "licence/2026-12-21_page.html"
    page.write_text("CC BY 4.0")
    (raw / "licence/evidence.json").write_text(json.dumps([{"file": page.name, "sha256": provenance.sha256(page)}]))
    convert.convert(CFG, raw, out, ["XX"], tmp_path, lambda a: provenance.file_metadata(CFG, RECORD, REPO, raw, a))
    s = {"rows_all": 2, "ok_rows": 2, "ok_km": 2.2, "ok_km_once": 2.2}
    (out / "stats.json").write_text(json.dumps({"total": {"speed_limits": s}, "problems": []}))
    provenance.describe(CFG, RECORD, [RECORD], REPO, raw, out)
    return raw, out


def test_every_file_says_where_it_came_from(con, done):
    raw, out = done
    path = out / "speed_limits/XX.parquet"
    meta = provenance.read_metadata(con, path)
    assert all(meta.get(k) for k in provenance.KEYS)
    assert (meta["data_url"], meta["raw_sha256"]) == ("https://roads.test/a.csv", "ab" * 32)
    assert meta["attribution"] == "Roads Office's limits, CC BY 4.0" and meta["retrieved_at"].endswith("Z")
    assert json.loads(meta["geo"])["columns"]["geometry"]["crs"]["id"]["code"] == 4326
    row = con.execute(f"select licence, retrieved_on::varchar from read_parquet('{path}') limit 1").fetchone()
    assert row == ("CC-BY-4.0", meta["retrieved_at"][:10])
    doc = json.loads((out / "source.json").read_text())
    assert doc["files"][0]["sha256"] == provenance.sha256(path) and doc["files"][0]["rows"] == 2
    assert doc["licence_block"] == RECORD["license"]
    for name in ("LICENSE.txt", "README.md"):
        assert RECORD["license"]["attribution"] in (out / name).read_text()
    assert provenance.publish_problems(CFG, lambda area: RECORD, [RECORD], raw, out)[0] == []


@pytest.mark.parametrize("change, reason", [
    ({"redistribute": "non_commercial", "commercial_use": "no"}, "redistribute is 'non_commercial'"),
    ({"redistribute": "unclear"}, "redistribute is 'unclear'"),
    ({"redistribute": "no"}, "redistribute is 'no'"),
    ({"commercial_use": "unclear"}, "commercial_use is 'unclear'"),
    ({"derivatives": "no"}, "derivatives is 'no'"),
    ({"redistribute": "share_alike", "share_alike": "yes"}, "such data is not republished"),
    ({"share_alike": "yes"}, "such data is not republished"),
    ({"spdx": "ODbL-1.0", "name": "ODbL"}, "such data is not republished"),
    ({"read_on": None}, "license.read_on is empty"),
    ({"attribution": "Someone else"}, "attribution differs from the catalogue"),
    ({"hold": "an unlimited indemnity; ask first"}, "on hold: an unlimited indemnity"),
    ({"how": "first reading only, not independently checked"}, "first reading only"),
])
def test_publish_check_refuses(done, change, reason):
    raw, out = done
    record = copy.deepcopy(RECORD)
    record["license"] |= change
    bad, _ = provenance.publish_problems(CFG, lambda area: record, [record], raw, out)
    assert any(reason in b for b in bad), bad


def test_publish_check_wants_evidence_and_untouched_files(con, done):
    raw, out = done
    path = out / "speed_limits/XX.parquet"
    con.execute(f"copy (select * from read_parquet('{path}')) to '{path}.new' (format parquet)")
    pathlib.Path(f"{path}.new").replace(path)
    (raw / "licence/2026-12-21_page.html").write_text("something else")
    bad = "\n".join(provenance.publish_problems(CFG, lambda area: RECORD, [RECORD], raw, out)[0])
    assert "no metadata for source_id" in bad and "not the file source.json describes" in bad and "missing or changed" in bad


def test_the_publishers_metadata_has_to_go_with_the_data(done):
    raw, out = done
    cfg = {**CFG, "licence_evidence": {"page.html": {"pass_on": True}, "other.html": {}}}
    problems = lambda c=cfg: "\n".join(provenance.publish_problems(c, lambda area: RECORD, [RECORD], raw, out)[0])
    assert "page.html, which has to go with the data unchanged, is missing" in problems() and problems(CFG) == ""
    provenance.describe(cfg, RECORD, [RECORD], REPO, raw, out)
    assert problems() == "" and (out / "page.html").read_text() == "CC BY 4.0" and "page.html" in (out / "LICENSE.txt").read_text()
    assert not (out / "other.html").exists()
    (out / "page.html").write_text("CC BY 4.0, shortened")
    assert "page.html" in problems()
    cfg["licence_evidence"]["never_saved.xml"] = {"pass_on": True}
    assert "never_saved.xml" in problems()
    with pytest.raises(SystemExit, match="never_saved.xml"):
        provenance.describe(cfg, RECORD, [RECORD], REPO, raw, out)


def test_stamp_renews_metadata_and_keeps_rows(con, done, tmp_path):
    raw, out = done
    path = out / "speed_limits/XX.parquet"
    before, record = provenance.content(con, path), copy.deepcopy(RECORD)
    record["license"]["attribution"] = "New credit"
    provenance.stamp(CFG, lambda area: record, REPO, raw, out, ["XX"], tmp_path)
    assert provenance.content(con, path) == before and provenance.read_metadata(con, path)["attribution"] == "New credit"
    check_ = json.loads((out / "stamp_check.json").read_text())["speed_limits/XX.parquet"]
    assert check_["content_hash_before"] == check_["content_hash_after"] and check_["rows"] == 2


def test_content_hash_notices_values_and_order(con, tmp_path):
    def hashed(name, sql):
        con.execute(f"copy ({sql}) to '{tmp_path / name}' (format parquet)")
        return provenance.content(con, tmp_path / name)
    a = hashed("a", "select x from range(9) t(x) order by x")
    assert a == hashed("b", "select x from range(9) t(x) order by x")
    assert a != hashed("c", "select x from range(9) t(x) order by x desc")
    assert a != hashed("d", "select case when x = 4 then 44 else x end as x from range(9) t(x) order by t.x")


def test_evidence_stops_when_the_page_changed(tmp_path, monkeypatch):
    monkeypatch.setattr(provenance, "retrying", lambda once, label: b"<p>All rights&nbsp;reserved</p>")
    cfg = {"licence_evidence": {"p.html": {"url": "https://roads.test", "says": ["All rights reserved"]}}}
    provenance.save_evidence(cfg, tmp_path)
    assert json.loads((tmp_path / "licence/evidence.json").read_text())[0]["file"].endswith("_p.html")
    cfg["licence_evidence"]["p.html"]["says"] = ["CC BY 4.0"]
    with pytest.raises(SystemExit, match="no longer says"):
        provenance.save_evidence(cfg, tmp_path)


@pytest.fixture
def page(monkeypatch):
    """The publisher's page, which a test can change, and the clock."""
    now = {"body": b"CC BY 4.0, first text", "at": "2026-12-24T08:00:00Z"}

    def answer(once, url):
        if now["body"] is None:
            raise RuntimeError(f"HTTP 404 {url}\nb'not found'")
        return now["body"]
    monkeypatch.setattr(provenance, "retrying", answer)
    monkeypatch.setattr(provenance, "utc", lambda timestamp=None: now["at"])
    return now


TERMS = {"areas": {"XX": None}, "licence_evidence": {"p.html": {"url": "https://roads.test/terms", "says": ["CC BY 4.0"], "pass_on": True}}}


def test_readings_are_only_added(tmp_path, page, capsys):
    folder = tmp_path / "licence"
    lines = lambda: (folder / "readings.jsonl").read_text().splitlines()
    copies = lambda: {f.name: f.read_bytes() for f in folder.glob("*_*")}
    provenance.save_evidence(TERMS, tmp_path)
    page["at"] = "2026-12-24T09:00:00Z"
    provenance.save_evidence(TERMS, tmp_path)  # the same page: a second line, no second copy
    assert len(lines()) == 2 and list(copies()) == ["2026-12-24_p.html"]
    assert json.loads((folder / "evidence.json").read_text())[0]["saved_at"] == "2026-12-24T09:00:00Z"
    before, first = lines(), copies()
    page["body"] = b"CC BY 4.0, second text"  # on the same day
    provenance.save_evidence(TERMS, tmp_path)
    assert "another page than on 2026-12-24" in capsys.readouterr().out
    assert lines()[:2] == before and len(lines()) == 3 and copies().items() > first.items() and len(copies()) == 2
    good = (folder / "evidence.json").read_text()
    assert provenance.passed_on(TERMS, tmp_path)["p.html"].read_bytes() == page["body"]
    page["body"], page["at"] = b"All rights reserved", "2027-01-05T08:00:00Z"
    with pytest.raises(SystemExit, match="no longer says(?s:.*)keep the terms they were taken under"):
        provenance.save_evidence(TERMS, tmp_path)
    page["body"] = b""  # an empty answer says nothing
    with pytest.raises(SystemExit, match="no longer says"):
        provenance.save_evidence(TERMS, tmp_path)
    page["body"], page["at"] = None, "2027-01-06T08:00:00Z"
    with pytest.raises(SystemExit, match="cannot be read: HTTP 404"):
        provenance.save_evidence(TERMS, tmp_path)
    last = [json.loads(line) for line in lines()][-2:]
    assert json.loads(lines()[3])["missing"] == last[0]["missing"] == ["CC BY 4.0"] and (folder / "2027-01-05_p.html").read_bytes() == b"All rights reserved" and last[1]["error"].startswith("HTTP 404")
    assert (folder / "evidence.json").read_text() == good and len(lines()) == 6


def test_a_changed_pdf_stops_as_no_program_reads_it(tmp_path, page):
    pdf = {"areas": {"XX": None}, "licence_evidence": {"licence.pdf": {"url": "https://roads.test/l.pdf"}}}
    provenance.save_evidence(pdf, tmp_path)
    page["body"] = b"%PDF other"
    for _ in range(2):  # the second time too: nobody has read it yet
        with pytest.raises(SystemExit, match="write its new sha256"):
            provenance.save_evidence(pdf, tmp_path)
    pdf["licence_evidence"]["licence.pdf"]["sha256"] = provenance.hashlib.sha256(page["body"]).hexdigest()
    provenance.save_evidence(pdf, tmp_path)


def test_old_evidence_stays_valid_and_begins_the_list(tmp_path, page):
    folder = tmp_path / "licence"
    folder.mkdir()
    for day, body in (("2026-12-21", b"CC BY 4.0, older"), ("2026-12-22", page["body"])):
        (folder / f"{day}_p.html").write_bytes(body)
    (folder / "evidence.json").write_text(json.dumps([{"file": "2026-12-22_p.html", "url": "https://roads.test/terms", "saved_at": "2026-12-22T10:00:00Z", "sha256": provenance.sha256(folder / "2026-12-22_p.html"), "says": ["CC BY 4.0"]}]))
    assert provenance.passed_on(TERMS, tmp_path)["p.html"].name == "2026-12-22_p.html"
    provenance.save_evidence(TERMS, tmp_path)
    seen = provenance.readings(folder)
    assert [(r["read_at"][:10], r["file"]) for r in seen] == [("2026-12-21", "2026-12-21_p.html"), ("2026-12-22", "2026-12-22_p.html"), ("2026-12-24", "2026-12-22_p.html")]
    assert len(list(folder.glob("*_p.html"))) == 2
    (folder / "2026-12-22_p.html").write_bytes(b"damaged")  # the copy is no longer what was read: a new one, and the damaged one stays to be looked at
    provenance.save_evidence(TERMS, tmp_path)
    assert (folder / "2026-12-22_p.html").read_bytes() == b"damaged" and (folder / "2026-12-24_p.html").read_bytes() == page["body"]


def test_old_data_keep_their_terms_and_new_data_wait(tmp_path, page):
    def taken(at):
        (tmp_path / "XX").mkdir(exist_ok=True)
        (tmp_path / "XX/state.json").write_text(json.dumps({"retrieved_at": at}))
    provenance.save_evidence(TERMS, tmp_path)
    taken("2026-12-24T12:00:00Z")
    assert provenance.terms_since(TERMS, tmp_path) == ([], [])
    page["body"], page["at"] = b"All rights reserved", "2027-01-05T08:00:00Z"
    with pytest.raises(SystemExit):
        provenance.save_evidence(TERMS, tmp_path)
    bad, notes = provenance.terms_since(TERMS, tmp_path)
    assert not bad and "keep the terms of 2026-12-24" in notes[0]
    taken("2027-01-04T12:00:00Z")
    bad, notes = provenance.terms_since(TERMS, tmp_path)
    assert "read the terms again" in bad[0] and not notes


def test_a_person_can_save_a_page_that_is_closed_to_scripts(tmp_path, monkeypatch):
    """The words are tested as on any page, the day is the person's and not the run's, and no host is asked."""
    monkeypatch.setattr(provenance, "retrying", lambda *a: pytest.fail("the publisher was asked"))
    saved, page = tmp_path / "by_hand/record.xml", "https://roads.test/record"
    entry = {"by_hand": page, "file": saved.as_uri(), "read_on": "2026-12-23", "says": ["licence/CC_BY_4_0"]}
    cfg = {"areas": {"XX": None}, "licence_evidence": {"record.xml": entry}}
    with pytest.raises(SystemExit, match="cannot be read: 0 files match"):
        provenance.save_evidence(cfg, tmp_path)
    saved.parent.mkdir(); saved.write_text("<LicenseDocument about='licence/CC_BY_4_0'/>")
    for _ in range(2): provenance.save_evidence(cfg, tmp_path)
    good = [r for r in provenance.readings(tmp_path / "licence") if not r.get("error")]
    assert len(good) == 1 and (good[0]["url"], good[0]["read_at"], good[0]["read_by"]) == (page, "2026-12-23T00:00:00Z", "a person")
    evidence = json.loads((tmp_path / "licence/evidence.json").read_text())
    assert evidence[0]["saved_at"][:10] == "2026-12-23" and str(tmp_path) not in json.dumps(evidence)
    assert "a person read and saved it on 2026-12-23" in " ".join(provenance.terms_since(cfg, tmp_path)[1])
    entry["says"] = ["All rights reserved"]
    with pytest.raises(SystemExit, match="no longer says"):
        provenance.save_evidence(cfg, tmp_path)


def test_the_publishers_metadata_can_come_out_of_the_download(tmp_path, monkeypatch):
    """INEGI's metadata lies in the zip of the data, for the map of 2020 in one zip for each state."""
    monkeypatch.setattr(provenance, "retrying", lambda *a: pytest.fail("the publisher was asked"))
    for area, code in (("X-A", "01"), ("X-B", "02")):
        (tmp_path / area).mkdir()
        with zipfile.ZipFile(tmp_path / area / "map.zip", "w") as z:
            z.writestr(f"meta/{code}.txt", f"state {code}, credit: Office".encode("latin-1"))
            z.writestr("meta/all.txt", "credit: Office")
        (tmp_path / area / "state.json").write_text(json.dumps({"files": {"map.zip": {"url": f"https://roads.test/{code}.zip"}}}))
    cfg = {"areas": {"X-A": {"code": "01"}, "X-B": {"code": "02"}}, "licence_evidence": {
        "{code}.txt": {"in_raw": "{area}/map.zip#meta/{code}.txt", "says": ["credit: Office"], "pass_on": True}, "all.txt": {"in_raw": "X-A/map.zip#meta/all.txt", "pass_on": True}}}
    provenance.save_evidence(cfg, tmp_path)
    saved = json.loads((tmp_path / "licence/evidence.json").read_text())
    assert [e["url"] for e in saved] == ["https://roads.test/01.zip#meta/01.txt", "https://roads.test/02.zip#meta/02.txt", "https://roads.test/01.zip#meta/all.txt"]
    assert set(provenance.passed_on(cfg, tmp_path)) == {"01.txt", "02.txt", "all.txt"}  # beside our own tables, which stand together
    found = provenance.passed_on(cfg, tmp_path, "X-B")
    assert set(found) == {"02.txt", "all.txt"} and found["02.txt"].read_text() == "state 02, credit: Office"
    cfg["licence_evidence"]["all.txt"]["says"] = ["no credit"]
    with pytest.raises(SystemExit, match="01.zip#meta/all.txt no longer says"):
        provenance.save_evidence(cfg, tmp_path)


def test_a_full_run_reads_the_pages_before_the_download_and_its_files_after(tmp_path, page):
    cfg = {"areas": {"XX": None}, "licence_evidence": {"p.html": {"url": "https://roads.test/terms", "says": ["CC BY 4.0"]}, "meta.txt": {"in_raw": "XX/map.zip#meta.txt", "says": ["credit"], "pass_on": True}}}
    names = lambda: [provenance.name_of(e) for e in json.loads((tmp_path / "licence/evidence.json").read_text())]
    provenance.save_evidence(cfg, tmp_path, "pages")  # nothing is downloaded yet
    assert names() == ["p.html"] and provenance.passed_on(cfg, tmp_path) == {"meta.txt": None}
    (tmp_path / "XX").mkdir()
    with zipfile.ZipFile(tmp_path / "XX/map.zip", "w") as z:
        z.writestr("meta.txt", "credit: Office")
    (tmp_path / "XX/state.json").write_text(json.dumps({"files": {"map.zip": {"url": "https://roads.test/map.zip"}}}))
    page["body"] = None  # the page is not asked a second time
    provenance.save_evidence(cfg, tmp_path, "download")
    assert names() == ["p.html", "meta.txt"] and provenance.passed_on(cfg, tmp_path)["meta.txt"].read_text() == "credit: Office"
    page["body"] = b"CC BY 4.0"
    provenance.save_evidence(cfg, tmp_path, "pages")  # the next run keeps what is known of the download
    assert names() == ["p.html", "meta.txt"]


def test_catalogue_wants_a_full_licence_only_for_converted_sources():
    assert check.licence_errors(RECORD["license"], True) == []
    short = {"name": "x", "redistribute": "unclear"}
    assert check.licence_errors(short, False) == [] and "license.spdx is missing" in check.licence_errors(short, True)
    assert check.licence_errors({"redistribute": "non_commercial", "commercial_use": "yes"}, False)


def test_events_cover_parts_of_a_section(con, tmp_path):
    """Measures may run backwards; lanes change halfway; two routes share the road; a bridge covers a piece."""
    (tmp_path / "e.csv").write_text("el,f,t,kind,v\nA,0,60,lanes,2\nA,100,60,lanes,4\nA,0,100,route,7\nA,0,100,route,17\n"
                                    "A,20,30,bridge,Big\nB,0,100,lanes,1\n")
    con.execute("""create or replace temp view raw as select * from (values ('1', 'A', 0.0, 80.0), ('2', 'A', 80.0, 100.0),
        ('3', 'C', 0.0, 10.0)) t(event_id, element, lo, hi)""")
    e = {"read": "select * from read_csv('{dir}/e.csv')", "element": "el", "from": "f", "to": "t", "value": "v"}
    events.prepare(con, {"events": {
        "lanes": {**e, "where": "kind = 'lanes'"}, "routes": {**e, "where": "kind = 'route'", "keep": "all"},
        "bridges": {**e, "where": "kind = 'bridge'", "keep": "parts"}}}, "XX", tmp_path)
    rows = {r[0]: r[1:] for r in con.execute("select event_id, lanes, lanes_parts, routes, bridges from raw").fetchall()}
    assert rows["1"][0] == "2" and [json.loads(p) for p in rows["1"][1]] == [[0, 60, "2"], [60, 80, "4"]]
    assert sorted(rows["1"][2]) == ["17", "7"] and json.loads(rows["1"][3][0]) == [20, 30, "Big"]
    assert rows["2"][:2] == ("4", None) and rows["3"] == (None, None, None, None)


def test_class_default_when_the_rows_are_the_network(con, done):
    rule = {"network": "rows", "classes": ["r"], "min_coverage": 0.9, "top_values": 1, "min_share": 0.9}
    con.execute("""create or replace temp table rows_ as select 'r' functional_class_original, 100.0 length_source_m,
        null::geometry geometry, case when i < {0} then 50 end as value from range(100) t(i)""".replace("{0}", "95"))
    assert convert.suspected_class_defaults(con, rule, {}) == {"r": [50]}
    con.execute("update rows_ set value = null where rowid < 20")
    assert convert.suspected_class_defaults(con, rule, {}) == {}


def test_offset_by_shape_when_points_differ():
    a = '{"type":"LineString","coordinates":[[5,52],[5,52.0005],[5,52.001]]}'
    b = '{"type":"LineString","coordinates":[[5,52],[5,52.001]]}'
    assert validate.max_offset_m(a, b) is None and validate.max_offset_m(a, b, True) == pytest.approx(0, abs=1e-6)
    far = '{"type":"LineString","coordinates":[[5,52],[5,52.002]]}'
    assert validate.max_offset_m(a, far, True) == pytest.approx(111.2, abs=.1)


def test_table_without_lines(tmp_path):
    """No geometry column, lengths from the publisher, extra attributes and flags of one table only."""
    raw, out = tmp_path / "raw", tmp_path / "out"
    (raw / "XX").mkdir(parents=True)
    out.mkdir()
    (raw / "XX/a.csv").write_text("id,speed,km,note\n2,50,1.5,b\n1,,2.0,a\n3,x,1.0,c\n")
    (raw / "XX/state.json").write_text(json.dumps({"done": True, "source_modified": None, "files": {
        "a.csv": {"url": "https://roads.test/a.csv", "bytes": 9, "modified": None, "sha256": "ab" * 32}}}))
    cfg = {**CFG, "geometry": "none", "read": "select * from read_csv('{dir}/a.csv', header=true, all_varchar=true, nullstr='')",
           "columns": {"source_record_id": "id", "length_source_m": "km::double * 1000"}, "extra": {"n": "note"},
           "tables": {"speed_limits": {**CFG["tables"]["speed_limits"], "extra": {"m": "upper(note)"}, "flags": {"value_missing": "speed is null"}}},
           "expected": {"speed_limits": {"rows": "select 3"}},
           "sample": {"against": "a copy", "max_offset_m": 0, "sql": {
               "speed_limits": "select id, speed, null::geometry from read_csv('{dir}/a.csv', header=true, all_varchar=true, nullstr='') where id in ({ids})"}}}
    convert.convert(cfg, raw, out, ["XX"], tmp_path, lambda a: provenance.file_metadata(cfg, RECORD, REPO, raw, a))
    c = convert.connect()
    path = f"read_parquet('{out}/speed_limits/XX.parquet')"
    assert "geometry" not in [r[0] for r in c.execute(f"describe select * from {path}").fetchall()]
    assert c.execute(f"select source_record_id, flags, extra::varchar from {path}").fetchall() == [
        ("1", ["value_missing"], '{"n":"a","m":"A"}'), ("2", [], '{"n":"b","m":"B"}'), ("3", ["not_a_number"], '{"n":"c","m":"C"}')]
    assert validate.validate(cfg, raw, out, ["XX"], tmp_path, REPO) == []
    assert json.loads((out / "stats.json").read_text())["total"]["speed_limits"]["ok_km"] == 1.5
    validate.check_file_sample(cfg, raw, out, ["XX"], tmp_path, seed=1)
    assert json.loads((out / "sample_check.json").read_text())["speed_limits"]["matching"] == 3
    provenance.stamp(cfg, lambda area: RECORD, REPO, raw, out, ["XX"], tmp_path)


def test_areas_with_records_of_their_own(con, done, tmp_path):
    """One config for several catalogue records: each file carries its area's record, the papers describe them together."""
    raw, _ = done
    cfg = CFG | {"id": "all_files", "collection": {"name": "All files"}, "areas": {"XX": {"record": "xx_file"}}}
    record, records = provenance.records_of(cfg, {"xx_file": RECORD})
    assert (record["id"], record["name"], record["publisher"]) == ("all_files", "All files", "Roads Office") and records == [RECORD]
    out = tmp_path / "together"
    convert.convert(cfg, raw, out, ["XX"], tmp_path, lambda a: provenance.file_metadata(cfg, records[0], REPO, raw, a))
    path = out / "speed_limits/XX.parquet"
    assert provenance.read_metadata(con, path)["source_id"] == "xx_file"
    assert con.execute(f"select distinct source_id from read_parquet('{path}')").fetchall() == [("xx_file",)]


def test_a_second_table_of_the_same_files_has_no_downloads_of_its_own(tmp_path):
    (tmp_path / "roads.yaml").write_text("id: roads\nfetch: {method: file, files: {a.zip: 'https://x.example/a.zip'}}\nlicence_evidence: {terms.html: {url: 'https://x.example/terms'}}\nareas: {XX: }\n")
    (tmp_path / "ways.yaml").write_text("id: ways\nraw_of: roads\nareas: {XX: }\n")
    roads, ways = provenance.config(tmp_path / "roads.yaml"), provenance.config(tmp_path / "ways.yaml")
    assert (ways["fetch"], ways["licence_evidence"], ways["id"]) == (roads["fetch"], roads["licence_evidence"], "ways")
    assert provenance.raw_folder(ways, tmp_path) == provenance.raw_folder(roads, tmp_path) == tmp_path / "raw/roads"
    (tmp_path / "ways.yaml").write_text("id: ways\nraw_of: roads\nfetch: {method: file}\nareas: {XX: }\n")
    with pytest.raises(ValueError, match="belong in the config of roads"):
        provenance.config(tmp_path / "ways.yaml")


def test_the_date_of_a_file_stands_once(tmp_path, monkeypatch):
    """basemap.de has the day in the name of its files; 11 configs read it from rst/file_dates.yaml, and the records give the same address."""
    (tmp_path / "dates.yaml").write_text("some_office: 2027-02-01\n"); (tmp_path / "a.yaml").write_text("id: a\nfetch: {files: {a.zip: 'https://x.org/a_${some_office}.zip'}}\n")
    monkeypatch.setattr(provenance, "FILE_DATES", tmp_path / "dates.yaml")
    assert provenance.config(tmp_path / "a.yaml")["fetch"]["files"] == {"a.zip": "https://x.org/a_2027-02-01.zip"}
    (tmp_path / "b.yaml").write_text("id: b\nx: ${other}\n")
    with pytest.raises(KeyError): provenance.config(tmp_path / "b.yaml")
    monkeypatch.undo()
    records, seen = provenance.catalogue(REPO), 0
    for path in sorted((REPO / "pipelines").glob("[!.]*.yaml")):
        if "basemap.de/dienste/opendata/basisviews/" not in path.read_text(): continue
        assert "${basemap_de}.gpkg" in path.read_text() and not re.search(r"_\d{4}-\d\d-\d\d\.gpkg", path.read_text()), path
        (address,), seen = provenance.config(path)["fetch"]["files"].values(), seen + 1
        assert re.search(r"_\d{4}-\d\d-\d\d\.gpkg$", address) and address == records[path.stem]["data_url"], path
    assert seen == 11


def test_a_config_names_no_folder_of_one_computer(tmp_path, monkeypatch):
    (tmp_path / "a.yaml").write_text("# done\nid: a\nfiles: {a.zip: \"file://$RST_DATA/raw/a/*.zip\"}\nsql: \"from read_csv('$RST_DATA/raw/a.csv')\"\nheld: $RST_HELD/out/b.parquet\n")
    monkeypatch.setenv("RST_DATA", "/a disk/data")
    monkeypatch.setenv("RST_HELD", "/other")
    assert provenance.config(tmp_path / "a.yaml") == {"id": "a", "files": {"a.zip": "file:///a%20disk/data/raw/a/*.zip"}, "sql": "from read_csv('/a disk/data/raw/a.csv')", "held": "/other/out/b.parquet", "prepared": False}
    for path in (REPO / "pipelines").glob("[!.]*.yaml"):
        assert not re.search(r"/Volumes/|/Users/|(?<![a-z])/home/\w|/private/", path.read_text()), path
