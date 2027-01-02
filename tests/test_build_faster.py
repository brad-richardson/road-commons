"""An edition built and checked by several processes is the one that a single one makes, byte for byte; what would stop a build is named in one go; and what needs no judgment is mended (rst/mend.py)."""
import importlib.util, json, multiprocessing, shutil

import pytest, yaml

from rst import editions, mend, provenance, public_names, release
from tests.in_processes import begin, begin_badly
from tests.test_provenance import CFG, REPO, con, done  # noqa: F401  (fixtures)
from tests.test_release import released, three, with_known  # noqa: F401  (fixtures)

spec = importlib.util.spec_from_file_location("same_edition", REPO / "handback/on-linux/same_edition.py")
same_edition = importlib.util.module_from_spec(spec)
spec.loader.exec_module(same_edition)


@pytest.fixture(autouse=True)
def in_other_processes_too(monkeypatch):
    monkeypatch.setattr(release, "at_work", begin)


def change(data, source, i, old, new):
    """Another text in the publisher's file of a source, converted again."""
    raw = data / f"raw/{i}/XX/a.csv"
    text = raw.read_text()
    assert old in text
    raw.write_text(text.replace(old, new, 1))
    state = json.loads((data / f"raw/{i}/XX/state.json").read_text())
    state["files"]["a.csv"] |= {"bytes": raw.stat().st_size, "sha256": provenance.sha256(raw)}
    (data / f"raw/{i}/XX/state.json").write_text(json.dumps(state))
    source(i)


def in_folder(home):
    return {p.relative_to(home).as_posix(): p.read_bytes() for p in home.rglob("*") if p.is_file()}


def test_one_worker_and_several_make_the_same_edition(three, tmp_path, capsys):
    """Two editions, with a table that is split, rows that stay at home, a rule between sources, one that is gone, changed values and keys that are carried on."""
    rel, repo, data, source = three
    for i in ("dd", "ee", "ff"):
        shutil.copytree(data / "raw/aa", data / f"raw/{i}"), shutil.copytree(data / "out/aa", data / f"out/{i}"), source(i)
    shutil.rmtree(rel)
    release.build(rel, "2026-12", repo, data, report="x", workers=1)
    change(data, source, "aa", ",50,", ",60,"), change(data, source, "ee", "LINESTRING (6 52", "LINESTRING (6.00001 52")
    records = {r["id"]: r for r in yaml.safe_load((repo / "sources/a.yaml").read_text())}
    records["ff"] |= {"superseded_by": {"id": "aa", "why": "newer", "keep": "speed_limit = 50", "kept": "the slow ones"}}
    (repo / "sources/a.yaml").write_text(yaml.safe_dump(list(records.values())))
    (repo / "pipelines/dd.yaml").unlink()
    known = with_known(repo, split=[{"source": "cc", "area": "XX", "by": "if(speed_limit = 50, '01', '02')", "note": "In two parts."}],
                       leave_out=[{"source": "bb", "area": "XX", "theme": "speed_limits", "rows": "speed_limit = 80", "name": "fast roads", "reason": "wrong at the publisher"}],
                       edition_jumps=[{"edition": "2027-01", "source": "dd", "area": "XX", "theme": "speed_limits", "signs": ["gone"], "reason": "the publisher closed it"}])
    several = tmp_path / "several"
    shutil.copytree(rel, several)
    capsys.readouterr()
    for home, n in ((rel, 1), (several, 3)):
        release.build(home, "2027-01", repo, data, "x", previous=home / "2026-12/index.csv", workers=n)
        said = capsys.readouterr().out
        assert [f"{k} of 5, after" in said for k in range(1, 6)] == [True] * 5 and all(f"{i}, " in said for i in ("aa", "bb", "cc", "ee", "ff"))
    one, more = in_folder(rel), in_folder(several)
    assert one == more and len(one) > 40  # tables, papers, index, changes.csv, row_changes.parquet, the lists beside the edition: nothing in them is a time of ours
    assert {r["change"] for r in public_names.read(rel / "2027-01/changes.csv")} == {"new", "changed", "gone"} and "2027-01/row_changes.parquet" in one
    found = [release.check(home / "2027-01", known=known, workers=n) for home, n in ((rel, 1), (several, 3))]
    assert found[0] == found[1] and [n for n, _, f in found[0] if f and "country" not in n] == []
    assert in_folder(rel) == in_folder(several) and same_edition.main(rel / "2027-01", several / "2027-01") is False
    assert not multiprocessing.active_children()


def test_several_workers_find_the_same_faults(three, tmp_path):
    """Each question that a job answers about a table, with a table that answers it badly."""
    rel, repo, data, _ = three
    con_ = release.connect()
    path = rel / "2026-12/open/europe/xx/countrywide/aa/speed_limits.parquet"
    con_.execute(f"create table t as select * replace ('x' as id, 'mail someone@roads.test' as county, 'YY' as country, if(row_number() over () = 1, null, geometry) as geometry, first_value(row_key) over () as row_key) from read_parquet('{path}')")
    meta = ", ".join(f"{k}: '{v.replace(chr(39), chr(39) * 2)}'" for k, v in provenance.read_metadata(con_, path).items() if k != "geo")
    con_.execute(f"copy t to '{path}' (format parquet, kv_metadata {{{meta}}})")
    rows = list(public_names.read(rel / "2026-12/index.csv"))
    for r in rows:
        if r["id"] == "aa":
            r |= {"bytes": path.stat().st_size, "sha256": provenance.sha256(path)}
    release.write(rel / "2026-12/index.csv", release.as_csv(rows, release.INDEX))
    found = [release.check(rel / "2026-12", workers=n) for n in (1, 3)]
    bad = {n for n, _, f in found[0] if f}
    assert found[0] == found[1] and {"no email address in the rows", "rows name the source and area of the index", "every row has a row_key of its own", "shapes are there and valid",
                                     "no row claims an id of Overture's, and a limit is in speed_limits or has the reason why not"} <= bad
    path.write_bytes(path.read_bytes()[:-50])
    found = [release.check(rel / "2026-12", workers=n) for n in (1, 3)]
    assert found[0] == found[1] and found[0][-1][0] == "the rest of the checks"


def test_an_error_in_one_process_stops_the_build(three, monkeypatch, capfd):
    rel, repo, data, _ = three
    monkeypatch.setattr(release, "at_work", begin_badly)
    with pytest.raises(SystemExit, match="^bb XX: ValueError: this went wrong$"):
        release.build(rel, "2026-13", repo, data, "x", previous=rel / "2026-12/index.csv", workers=3)
    assert not multiprocessing.active_children() and "Traceback" in capfd.readouterr().err
    assert (rel / "2026-13/index.csv").read_text() == "" and not (rel / "2026-13/README.md").exists() and json.loads((rel / "latest/latest.json").read_text())["release"] == "2026-12"


@pytest.mark.parametrize("n", [1, 3])
def test_all_that_would_stop_a_build_is_named_at_once(three, n):
    """Five faults of five kinds; before 2026-12-25 each run named one. The edition that lies there stays as it was."""
    rel, repo, data, _ = three
    before = in_folder(rel)
    (repo / "rst/release_papers.yaml").write_text(yaml.safe_dump({"sentences": {"aa": {"a sentence that is gone": "x"}}}))
    with_known(repo, leave_out=[{"source": "aa", "area": "XX", "theme": "speed_limits", "rows": "speed_limit = 1", "name": "x", "reason": "y"}], split=[{"source": "bb", "area": "XX", "by": "null::varchar", "note": "x"}],
               withdrawn=[{"path": "2026-11/x.parquet", "withdrawn_on": "2026-12-01", "reason": "x"}])
    stats = json.loads((data / "out/cc/stats.json").read_text())
    (data / "out/cc/stats.json").write_text(json.dumps(stats | {"by_area": {}}))
    with pytest.raises(SystemExit) as e:
        release.build(rel, "2026-12", repo, data, "x", workers=n)
    said = str(e.value).splitlines()
    assert len(said) == 5 and [any(x in s for s in said) for x in ("no longer in its notes", "2026-11/x.parquet", "that fit no row", "belong to no state", "cc, XX: KeyError")] == [True] * 5
    assert in_folder(rel) == before


# ---- lists of rows that are older than their tables

@pytest.fixture
def listed(three):
    """A rule of aa for which a list says which rows stay beside bb; the list is that of the tables now."""
    rel, repo, data, source = three
    records = {r["id"]: r for r in yaml.safe_load((repo / "sources/a.yaml").read_text())}
    records["aa"] |= {"superseded_by": {"id": "bb", "why": "newer", "keep_rows": True, "kept": "what bb lacks"}}
    (repo / "sources/a.yaml").write_text(yaml.safe_dump(list(records.values())))
    con_, calls = release.connect(), []

    def measure(repo_, data_, s, to, ids=("1",), km=1.1):
        calls.append(s)
        key = lambda i: editions.key(con_, data_ / f"out/{i}/speed_limits/XX.parquet", {}, "speed_limits")
        line = dict(zip(("source", "instead", "area", "table", "against", "rows", "key", "rows_against", "key_against", "rows_looked_at", "rows_kept", "km_looked_at", "km_kept", "km_lost", "km_twice"),
                        (s, "bb", "XX", "speed_limits", "bb/speed_limits/XX.parquet", *key("aa"), *key("bb"), 2, len(ids), 2.2, km, 0, 0)))
        to.mkdir(parents=True, exist_ok=True)
        (to / f"{s}.csv").write_text("instead,area,table,source_record_id\n" + "".join(f"bb,XX,speed_limits,{i}\n" for i in ids))
        (to / "keys.csv").write_text(release.as_csv([line], list(line)))
    measure(repo, data, "aa", repo / editions.KEPT)
    calls.clear()
    batch = repo / "batch.csv"
    batch.write_text("source,take,reason,terms_read_again_on\naa,yes,,\nbb,yes,,\ncc,no,later,\n")
    with_known(repo, edition_jumps=[{"edition": "2027-01", "source": "cc", "area": "XX", "theme": "speed_limits", "signs": ["gone"], "reason": "the publisher closed it"}])  # `ready` asks why it is gone
    return rel, repo, data, source, batch, measure, calls


def test_a_list_that_fits_is_left_alone(listed):
    rel, repo, data, _, batch, measure, calls = listed
    rows, mended, wrong = release.ready(rel, "2027-01", repo, data, batch, batch, rel / "2026-12/index.csv", 1, measure)
    assert (mended, wrong, calls) == ([], [], []) and {r["source"]: r["take"] for r in rows} == {"aa": "yes", "bb": "yes", "cc": "no"}


def test_a_stale_list_is_measured_again(listed):
    rel, repo, data, source, batch, measure, calls = listed
    change(data, source, "bb", "6 52.01", "6 52.02")
    with pytest.raises(SystemExit, match="aa: XX.parquet of bb is not the table that the list of rows"):
        release.build(rel, "2027-01", repo, data, "x", release.chosen(batch), previous=rel / "2026-12/index.csv")
    _, mended, wrong = release.ready(rel, "2027-01", repo, data, batch, batch, rel / "2026-12/index.csv", 1, lambda *a: measure(*a, ids=("1", "2"), km=2.2))
    assert wrong == [] and calls == ["aa"] and mended == ["measured again: aa, the rows that stay beside bb in XX, speed_limits: 1 rows came and 0 went, of 1 (100.00%); 2.2 km, 1.1 before"]  # one row passes in a list of any size
    assert {r["source_record_id"] for r in editions.read(repo, "aa.csv")} == {"1", "2"}
    release.build(rel, "2027-01", repo, data, "x", release.chosen(batch), previous=rel / "2026-12/index.csv")
    assert next(r["rows"] for r in public_names.read(rel / "2027-01/index.csv") if r["id"] == "aa") == "2"


def test_a_list_that_changes_much_waits_for_a_person(listed):
    rel, repo, data, source, batch, measure, _ = listed
    change(data, source, "bb", "6 52.01", "6 52.02")
    before = in_folder(repo / editions.KEPT)
    rows, mended, wrong = release.ready(rel, "2027-01", repo, data, batch, batch, rel / "2026-12/index.csv", 1, lambda *a: measure(*a, ids=("2", "3", "4")))
    assert in_folder(repo / editions.KEPT) == before and mended[0].startswith("NOT TAKEN aa") and len(wrong) == 1
    assert "aa is on the list and cannot go: aa, the rows that stay beside bb in XX, speed_limits: 3 rows came and 1 went, of 1" in wrong[0] and "More" not in wrong[0] and "more than 1% of the rows or of the km. Nothing was replaced" in wrong[0]


def test_how_much_a_list_may_change():
    line = lambda km: {"km_kept": str(km)}
    ids = lambda n, first=0: {str(i) for i in range(first, first + n)}
    look = lambda a, b, km=1000, km_now=1000: bool(mend.changed("s", {("b", "XX", "traffic"): (a, line(km))}, {("b", "XX", "traffic"): (b, line(km_now))})[1])
    assert not look(ids(10000), ids(10000, 50)) and look(ids(10000), ids(10000, 51))  # those that came and those that went: 100 of 10,000, and 102
    assert not look(ids(50), ids(50, 1)) and look(ids(50), ids(53)) and not look(ids(10000), ids(10000), 1000, 1010) and look(ids(10000), ids(10000), 1000, 989) and not look(ids(50), ids(50), 100, 104)
    said, stop = mend.changed("s", {}, {("b", "XX", "traffic"): (ids(3), line(2))})
    assert not said and "no list before" in stop[0]


def test_the_tool_that_fails_is_named(listed):
    rel, repo, data, source, batch, _, _ = listed
    change(data, source, "bb", "6 52.01", "6 52.02")
    _, _, wrong = release.ready(rel, "2027-01", repo, data, batch, batch, rel / "2026-12/index.csv", 1, lambda *a: "2 files of bb could be meant")
    assert len(wrong) == 1 and "could not be measured again: 2 files of bb" in wrong[0]


def test_ready_names_all_faults_of_all_kinds(listed, capsys):
    """A name that is no source, a source that publish-check refuses and whose list is stale as well, and a rule that fits no row."""
    rel, repo, data, source, batch, measure, calls = listed
    change(data, source, "bb", "6 52.01", "6 52.02")
    records = {r["id"]: r for r in yaml.safe_load((repo / "sources/a.yaml").read_text())}
    records["aa"]["license"]["hold"] = "wait for the letter"
    (repo / "sources/a.yaml").write_text(yaml.safe_dump(list(records.values())))
    with_known(repo, leave_out=[{"source": "bb", "area": "XX", "theme": "speed_limits", "rows": "speed_limit = 1", "name": "x", "reason": "y"}])
    batch.write_text(batch.read_text() + "zz,yes,,\n")
    for n in (1, 3):
        _, mended, wrong = release.ready(rel, "2026-12", repo, data, batch, batch, None, n, measure)
        said = "\n".join(wrong)
        assert mended == calls == [] and "zz is on the list and cannot go: no pipeline has this name" in said and "aa is on the list and cannot go" in said and "wait for the letter" in said
        assert "is not the table that the list of rows" in said and "will be mended once the rest is put right" in said and "that fit no row" in said and len(wrong) == 4, said


# ---- evidence of a license that a person saved

@pytest.fixture
def by_hand(done, tmp_path):
    raw, _ = done
    page = raw / "by_hand/terms.html"
    page.parent.mkdir()
    page.write_text("You may use it under CC BY 4.0.")
    entry = {"by_hand": "https://roads.test/terms", "file": f"file://{raw}/by_hand/terms.html", "read_on": "2026-12-20", "sha256": provenance.sha256(page), "says": ["CC BY 4.0"]}
    return raw, page, lambda **more: CFG | {"licence_evidence": {"page.html": {"url": "https://roads.test/page", "says": ["CC BY 4.0"]}, "terms.html": entry | more}}


def test_a_saved_page_is_filed(by_hand):
    raw, page, cfg = by_hand
    said, left = mend.evidence(cfg(), raw)
    assert left == [] and said[0].startswith("filed: aa_test" if CFG["id"] == "aa_test" else f"filed: {CFG['id']}, terms.html, read by a person on 2026-12-20")
    saved = {provenance.name_of(e): e for e in json.loads((raw / "licence/evidence.json").read_text())}
    assert set(saved) == {"page.html", "terms.html"} and saved["terms.html"]["sha256"] == provenance.sha256(page) and saved["terms.html"]["saved_at"] == "2026-12-20T00:00:00Z"
    assert mend.evidence(cfg(), raw) == ([], [])  # nothing more to do


@pytest.mark.parametrize("more, says", [({"sha256": "0" * 64}, "is not the file whose sha256 the config has"), ({"sha256": None}, "the config has no sha256"), ({"says": ["CC0"]}, "no longer says"), ({"file": "file:///nowhere/x.html"}, "0 files match")])
def test_a_page_that_does_not_fit_is_not_filed(by_hand, more, says):
    raw, _, cfg = by_hand
    before = (raw / "licence/evidence.json").read_bytes()
    said, left = mend.evidence(cfg(**more), raw)
    assert said == [] and len(left) == 1 and says in left[0] and (raw / "licence/evidence.json").read_bytes() == before


def test_a_page_is_not_filed_beside_one_that_nobody_read(by_hand):
    raw, _, cfg = by_hand
    (raw / "licence/evidence.json").unlink()
    said, left = mend.evidence(cfg(), raw)
    assert said == [] and "no copy of page.html" in left[0] and not (raw / "licence/evidence.json").exists()


# ---- same_edition.py

def test_the_comparison_names_what_differs(three, tmp_path, capsys):
    rel, *_ = three
    other = tmp_path / "other"
    shutil.copytree(rel, other)
    home, folder = other / "2026-12", other / "2026-12/open/europe/xx/countrywide"
    assert same_edition.main(rel / "2026-12", home) is False and "0 differ" in capsys.readouterr().out
    (other / "2026-12.checks.csv").write_text('check,looked_at\nx,"2 rows, on 2026-12-24; 3 files came partly from memory and not from the disk"\n'), (rel / "2026-12.checks.csv").write_text('check,looked_at\nx,"2 rows, on 2026-12-25"\n')
    assert same_edition.main(rel / "2026-12", home) is False
    capsys.readouterr()
    con_ = release.connect()
    con_.execute(f"copy (select * replace ('there' as county) from read_parquet('{rel}/2026-12/open/europe/xx/countrywide/aa/speed_limits.parquet')) to '{folder}/aa/speed_limits.parquet' (format parquet)")
    (folder / "bb/LICENSE.txt").write_text("other words"), (folder / "cc/ATTRIBUTION.txt").unlink()
    index = home / "index.csv"
    index.write_text(index.read_text().replace(",CC BY 4.0,", ",CC BY 9.0,", 1))
    assert same_edition.main(rel / "2026-12", home) is True
    said = capsys.readouterr().out
    for part in ("aa/speed_limits.parquet\n", "other values", "metadata: ", "bb/LICENSE.txt", "+other words", "cc/ATTRIBUTION.txt\n        only in the old", "aa xx countrywide speed_limits, license_name: 'CC BY 4.0' and 'CC BY 9.0'", "4 differ"):
        assert part in said, (part, said)
    con_.execute(f"copy (select * replace (rows + 1 as rows) from read_parquet('{rel}/2026-12/index.parquet')) to '{home}/index.parquet' (format parquet)")
    assert "other values, or the same rows in another order" in same_edition.of_table(con_, rel / "2026-12/index.parquet", home / "index.parquet")
    with pytest.raises(SystemExit, match="same name"):
        same_edition.main(rel / "2026-12", other / "2027-01")
