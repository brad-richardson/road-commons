"""The site and a new edition: known problems come from the files themselves, and an unfinished edition is not taken."""
import json, pathlib, sys

import pytest, yaml

SITE = pathlib.Path(__file__).resolve().parent.parent / "website"
sys.path.insert(0, str(SITE))
import build, edition, figures, our_files  # noqa: E402

HPMS = "us_fhwa_hpms_2025"
WHOLE = yaml.safe_load((SITE.parent / "rst/release_papers.yaml").read_text(encoding="utf-8"))["whole"][HPMS]


def notes(area, old=False):
    return {"area": area, "known_faults": "Old notes." if old else " ".join(filter(None, (WHOLE["known_faults"], WHOLE["areas"].get(area))))}


def test_known_problems_are_told_apart_by_state():
    got = our_files.known_faults({HPMS: {"US-ME", "US-GA", "US-KY"}}, notes)
    assert got == {HPMS: {"": WHOLE["known_faults"], "US-KY": WHOLE["areas"]["US-KY"], "US-ME": WHOLE["areas"]["US-ME"]}}


def test_files_with_older_notes_keep_the_link(capsys):
    assert our_files.known_faults({HPMS: {"US-ME", "US-GA"}}, lambda a: notes(a, old=a == "US-GA")) == {}
    assert "1 of 2 regions" in capsys.readouterr().out
    s = {"faults": {}, "papers": "https://x/metadata.json", "ours": []}
    assert build.known_problems(s, {}) == '<a href="https://x/metadata.json">In the notes on our table</a> (JSON)'


def test_known_problems_are_folded_and_name_no_id():
    s = {"faults": {"": "A flag a_b_c <x>.", "US-ME": "Take `other_source`.", "US-AL": "Nothing."}, "papers": "", "ours": [{"area": "US-ME", "place": "Maine"}, {"area": "US-AL", "place": "Alabama"}]}
    assert build.known_problems(s, {"other_source": ("its_entry", "The other & one")}) == ('<details class="faults"><summary>For all states, and for 2 of them</summary><p>A flag <code>a_b_c</code> &lt;x&gt;.</p>'
        '<p><b>Alabama:</b> Nothing.</p><p><b>Maine:</b> Take <a href="#its_entry">The other &amp; one</a>.</p></details>')


def test_a_column_without_a_word_stops_the_build():
    assert figures.attribute_words(["surface", "lane_count", "lane_count_forward"]) == "number of lanes, surface"
    with pytest.raises(SystemExit, match="new_column"): figures.attribute_words(["new_column"])


def test_only_a_finished_edition_is_taken(tmp_path):
    folder = tmp_path / "2026-12-29"
    assert len(edition.finished(folder)) == 4
    (tmp_path / "latest").mkdir(); folder.mkdir()
    for name in ("index.csv", "README.md"): (folder / name).write_text("")
    (tmp_path / "latest/latest.json").write_text(json.dumps({"edition": "2026-12-29"}))
    checks = tmp_path / "2026-12-29.checks.csv"
    checks.write_text("check,looked_at,failures,details\nsize,3 files,0,\n")
    assert edition.finished(folder) == []
    checks.write_text("check,looked_at,failures,details\nsize,3 files,1,a.parquet\n")
    assert edition.finished(folder) == ["its own check failed: size: a.parquet"]


def test_the_page_lists_only_what_the_edition_hands_out(tmp_path):
    """Nothing with take=no, also if the page had it before (DECISIONS.md, 6), and nothing that came later, was held then or is share-alike."""
    import figures, snapshot
    (tmp_path / "list.csv").write_text("source,take,reason,group\naa,yes,,open\nbb,no,assumed,open\ncc,yes,,share-alike\ndd,no,on hold,\nee,yes,,\n")
    assert snapshot.taken(tmp_path / "list.csv") == {"aa", "ee"}
    e = {"passes": True, "replaced": "", "tables": {"traffic": {"rows": 1}}}
    snap = {"sources": {"aa": e | {"records": ["a1"]}, "late": e | {"later": True, "records": ["l1"]}, "held": e | {"passes": False}}}
    assert figures.included(snap) == ({"aa": snap["sources"]["aa"]}, {"a1"})
    snap["sources"]["bb"] = e | {"records": ["b1"]}
    assert snapshot.kept_back(snap, {"aa", "late"}) == {"bb": {"later": True}}
    snapshot.leave(snap, snapshot.kept_back(snap, {"aa"}))
    assert list(figures.included(snap)[0]) == ["aa"] and snap["sources"]["bb"]["tables"]  # what it holds stays written down


def test_every_source_on_the_page_has_a_download():
    import figures, snapshot
    on = set(figures.included(figures.snapshot())[0])
    assert on and on <= snapshot.taken() and on <= figures.our_files()["files"].keys()


@pytest.fixture
def snapshot(monkeypatch):
    import snapshot
    monkeypatch.setattr(snapshot, "RULES", {}); monkeypatch.setattr(snapshot, "MADE", {})
    return snapshot


def test_a_source_that_keeps_some_rows_is_replaced_in_part(snapshot, tmp_path):
    """Quebec: the city's own file has the streets of Montréal, and the province's file keeps the rest."""
    cfg = {"id": "old", "areas": ["A", "B"], "tables": ["speed_limits"]}

    def look(rules, go={"new": "open", "other": "open"}):
        snapshot.RULES.clear()
        snapshot.taken_over(None, cfg, lambda area: {"superseded_by": rules}, tmp_path, go, tmp_path)
        return *snapshot.replaced(cfg), snapshot.left_out("old", "speed_limits")
    new = {"id": "new", "why": "newer"}
    keep, gone = new | {"keep": "town <> 'M'", "kept": "every road outside M"}, "not coalesce((town <> 'M'), false)"
    assert look(keep) == look([keep]) == ("part", [{"else": "new", "rows": keep["kept"]}], [("A", gone), ("B", gone)])
    assert look(new) == ("whole", [], [("A", "true"), ("B", "true")]) and look([keep, new])[0] == "whole"  # one of them takes all
    assert look(new | {"areas": ["A"]}) == ("part", [{"else": "new", "areas": ["A"]}], [("A", "true")])
    assert look([keep, keep | {"id": "other", "keep": "x"}])[2][:2] == [("A", gone), ("A", "not coalesce((x), false)")]  # a row stays if every rule keeps it
    assert look(keep, go={}) == ("", [], [])  # the newer one is not released


def test_what_is_left_of_a_table_is_counted_as_the_release_has_it(snapshot, tmp_path, monkeypatch):
    """Rules that name rows or columns: the numbers are of the table that the release would write, also for a table from before road_width_m came in."""
    from rst import editions
    from rst.convert import connect
    con, out = connect(), tmp_path / "out/old"
    monkeypatch.setattr(snapshot, "REPO", tmp_path); monkeypatch.setattr(snapshot, "DATA", tmp_path); monkeypatch.setattr(snapshot.release, "known_of", lambda *a: [])
    (out / "road_attributes").mkdir(parents=True); (tmp_path / editions.KEPT).mkdir(parents=True)
    line = lambda y: f"ST_GeomFromText('LINESTRING (5 {y}, 5.01 {y})')"
    con.execute(f"""copy (select *, 'A' as area, null::varchar as applies_when, ''::varchar as direction, 700.0 as length_m, 700.0 as length_source_m from (values
        ('both', 2, 'asphalt', []::varchar[], {line(52)}), ('lanes', 3, null, [], {line(52.1)}), ('listed', 4, null, [], {line(52.2)})) t(source_record_id, lanes, surface, flags, geometry)) to '{out}/road_attributes/A.parquet'""")
    (out / "stats.json").write_text(json.dumps({"by_area": {"A": {"road_attributes": {"ok_rows": 3, "ok_km": 2.1, "ok_km_once": 2.1}}}}))
    (tmp_path / editions.KEPT / "old.csv").write_text("instead,area,table,source_record_id\nnew,A,road_attributes,listed\n")
    monkeypatch.setattr(editions, "stale", lambda *a: None)
    cfg = {"id": "old", "areas": ["A"], "tables": ["road_attributes"]}

    def count(rule):
        snapshot.RULES.clear(); snapshot.MADE.clear()
        snapshot.taken_over(con, cfg, lambda a: {"superseded_by": {"id": "new", "why": "newer"} | rule}, out, {"new": "open"}, tmp_path)
        return snapshot.totals(con, out, cfg)
    assert count({"id": "absent"})["road_attributes"] == {"rows": 3, "km": 2}
    assert count({"columns": ["lanes"]})["road_attributes"] == {"rows": 1, "km": 1}  # two rows had nothing but lanes
    assert snapshot.replaced(cfg) == ("part", [{"else": "new", "columns": ["lanes"]}])
    assert count({"columns": ["lanes"], "keep_rows": True, "kept": "x"})["road_attributes"]["rows"] == 2
    assert count({"keep_rows": True, "kept": "x"})["road_attributes"]["rows"] == 1
    monkeypatch.setattr(editions, "stale", lambda *a: "a list from another table")
    with pytest.raises(SystemExit, match="another table"): count({"keep_rows": True, "kept": "x"})


def test_lanes_that_a_release_leaves_out_are_no_row_on_the_site(snapshot, tmp_path, monkeypatch):
    from rst.convert import connect
    con, out = connect(), tmp_path / "out/one"
    monkeypatch.setattr(snapshot.release, "known_of", lambda *a: [])
    (out / "road_attributes").mkdir(parents=True)
    con.execute(f"copy (select n::varchar source_record_id, 'A' area, 4 lanes, if(n = 1, 'asphalt', null) surface, if(n < 3, ['lanes_doubtful'], []) flags from range(1, 4) t(n)) to '{out}/road_attributes/A.parquet'")
    (out / "stats.json").write_text(json.dumps({"by_area": {"A": {"road_attributes": {"ok_rows": 3, "ok_km": 3, "ok_km_once": 2, "flags": {"lanes_doubtful": {"rows": 2, "km": 2}}}}}}))
    snapshot.RULES.clear(); snapshot.MADE.clear()
    assert snapshot.totals(con, out, {"id": "one", "areas": ["A"], "tables": ["road_attributes"]}) == {"road_attributes": {"rows": 2, "km": 2}}
    # points with a length from the agency (Mexico's capacity sections): no line to count once, so the lengths stay
    (out / "stats.json").write_text(json.dumps({"by_area": {"A": {"road_attributes": {"ok_rows": 3, "ok_km": 3, "ok_km_once": 0, "ok_geom_km": 0, "flags": {}}}}}))
    assert snapshot.totals(con, out, {"id": "one", "areas": ["A"], "tables": ["road_attributes"]}) == {"road_attributes": {"rows": 3, "km": 3}}


def test_the_page_says_which_part_is_used():
    say = lambda *kept, counted=True: build.used_here({"kept": list(kept), "counted": counted}, {"new": ("new", "The new & one"), "other": ("its_entry", "Another")})
    a, b = '<a href="#new">The new &amp; one</a>', '<a href="#its_entry">Another</a>'
    assert say() == "" and say({"else": "new", "rows": "slip roads"}) == f"A part of it: slip roads. For the rest, see {a}."
    assert say({"else": None, "rows": "slip roads"}, counted=False) == "A part of it: slip roads. These roads are in none of the shares."
    assert say({"else": "new", "rows": "x"}, {"else": "other", "rows": "y"}) == f"A part of it: the roads for which other sources here have nothing. For the rest, see {a} and {b}."
    assert say({"else": "new", "columns": ["lanes", "lanes_one_direction"]}) == f"All but the number of lanes. For that, see {a}."
    assert say({"else": "new", "columns": ["lanes"], "rows": "ramps"}) == f"The number of lanes: only ramps. For the rest, see {a}."
    assert say({"else": "new", "tables": ["speed_limits"]}) == f"All but the speed limits. For those, see {a}." and say({"else": "new", "areas": ["CA-NB"]}) == f"All but one area. For that area, see {a}."
    assert say(*({"else": x, "rows": x} for x in ("new", "other", "third"))) == "A part of it: the roads for which other sources here have nothing."


def test_sources_with_keep_are_on_the_page():
    ok = figures.included(figures.snapshot())[0]
    kept = {i: e["kept"] for i, e in ok.items() if e.get("kept")}
    assert kept and all(ok[i]["replaced"] == "part" and all(k["else"] for k in ks) for i, ks in kept.items())


def test_the_page_keeps_the_ledger_of_its_edition(tmp_path):
    """areas/coverage.csv goes on; the page has the figures of the day its snapshot was made."""
    led, rows = figures.places(figures.snapshot(), figures.included(figures.snapshot())[1])
    assert rows["US"]["limits"]["km"] and {r["source"] for r in led} <= {r["source"] for r in figures.ledger()[0]}
    (tmp_path / "c.csv").write_text(figures.LEDGER.read_text(encoding="utf-8").partition("\n")[0] + "\n")
    assert figures.places(figures.snapshot(), set(), tmp_path / "c.csv")[0] == []


def test_a_limit_that_may_be_the_general_one_is_not_called_the_general_one():
    row = {"class": "default", "km": "5", "source": "x"}
    note = lambda n: figures.verdict("limits", [row | {"note": n}], {}, 0)
    assert note("55 mph, which the law gives a road (flag may_be_general_limit)") == ("not counted: may be the general rule", "Not counted as covered. Values that may be only the general limit by law are not counted.")
    assert note("80 km/h, the general limit by law")[0] == "not counted: general rule"


def test_only_a_change_of_a_listed_source_makes_the_snapshot_old(tmp_path):
    import snapshot, subprocess
    git = lambda *a: subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=x", "-c", "user.email=x@users.noreply.github.com", *a], check=True, capture_output=True, text=True).stdout.strip()
    for d in ("sources", "pipelines"): (tmp_path / d).mkdir()
    put = lambda f, t: (tmp_path / f).write_text(t)
    put("sources/a.yaml", "- {id: aa_1, license: x}\n- {id: bb, license: x}\n"); put("pipelines/bb.yaml", "id: bb\n"); put("pipelines/aa.yaml", "id: aa\n")
    git("init", "-q"); git("add", "."); git("commit", "-qm", "x"); at, on = git("rev-parse", "HEAD"), {"aa": {"records": ["aa_1"]}}
    put("sources/a.yaml", "- {id: aa_1, license: x}\n- {id: bb, license: y}\n"); put("pipelines/bb.yaml", "id: bb  # new\n")
    assert snapshot.went_on(at, on, tmp_path) == []
    assert snapshot.went_on(at, on | {"bb": {"records": ["bb"]}}, tmp_path) == ["bb"]
    put("sources/a.yaml", "- {id: aa_1, license: z}\n"); assert snapshot.went_on(at, on, tmp_path) == ["aa"]
    git("checkout", "-q", "--", "sources"); put("pipelines/aa.yaml", "id: aa  # new\n"); assert snapshot.went_on(at, on, tmp_path) == ["aa"]
