"""Versions of raw files: a folder stands for the bucket, rclone does the copying, and nobody is asked."""
import csv, datetime as dt, hashlib, json, os, pathlib, shutil, subprocess

import pytest

from rst import fetch, provenance, raw_versions as rv
from tests.test_provenance import REPO

pytestmark = pytest.mark.skipif(not shutil.which("rclone"), reason="rclone is not here")
UTC = dt.UTC


@pytest.fixture
def place(tmp_path, monkeypatch):
    """The folders of a trial, and a clock that a test sets."""
    for name, folder in {"RST_DATA": "data", "RST_TMP": "tmp", "RAW_REMOTE": "bucket", "RCLONE_CONFIG": "no-such-file"}.items():
        monkeypatch.setenv(name, str(tmp_path / folder))
    monkeypatch.setenv("RCLONE_LOG_LEVEL", "ERROR")
    (tmp_path / "bucket").mkdir()
    clock = lambda *t: monkeypatch.setattr(rv, "utc_now", lambda: dt.datetime(*t, tzinfo=UTC))
    clock(2026, 12, 25, 12)
    return tmp_path, clock


def fetched(home, day="2026-12-20", area="XX", done=True, source="aa", **files):
    """What `fetch` leaves of a source with plain files."""
    folder = home / "data/raw" / source / area
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (folder / name).write_text(text)
    (folder / "state.json").write_text(json.dumps({"done": done, "files": {n: {"url": f"https://roads.test/{n}", "bytes": len(t), "sha256": sha(t)} for n, t in files.items()}, "retrieved_at": f"{day}T01:02:03Z"}))
    return folder


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def bucket(home):
    return {p.relative_to(home / "bucket").as_posix(): p.read_bytes() for p in (home / "bucket").rglob("*") if p.is_file()}


def tree(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def old_copy(home, source="aa"):
    """The copy of before there were versions, raw/<source>/..."""
    shutil.copytree(home / "data/raw" / source, home / "bucket/raw" / source)


def names(source="aa"):
    return [v["version"] for v in rv.read_lists(rv.data() / "raw-versions")[source]]


def test_what_is_in_the_bucket_becomes_version_1_and_is_not_sent_again(place, capsys):
    home, clock = place
    fetched(home, a="1", b="2")
    old_copy(home)
    before = bucket(home)
    assert rv.copy(dry=True) and bucket(home) == before and "0 files to send" in capsys.readouterr().out
    assert rv.copy()
    assert {k for k in bucket(home) if k not in before} == {"versions/aa/2026-12-25T120000Z.json"}
    assert {f["key"] for f in rv.lists()["aa"][0]["files"]} == {"raw/aa/XX/a", "raw/aa/XX/b", "raw/aa/XX/state.json"}
    assert rv.check()
    assert rv.copy() and len(names()) == 1  # nothing new


def test_a_file_that_differs_from_the_old_copy_is_sent(place):
    home, _ = place
    fetched(home, a="1", b="2")
    old_copy(home)
    (home / "bucket/raw/aa/XX/b").write_text("3")  # the same size
    assert rv.copy()
    assert {f["path"]: f["key"] for f in rv.lists()["aa"][0]["files"]}["XX/b"] == f"files/aa/{sha('2')}"
    assert bucket(home)["raw/aa/XX/b"] == b"3"  # never written over


def test_fetched_twice_one_of_three_files_changed(place):
    home, clock = place
    folder = fetched(home, a="1", b="2", c="3")
    old_copy(home)
    rv.copy()
    before, first = bucket(home), tree(folder.parent)
    rv.aside("aa")
    assert not folder.exists() and tree(next((home / "data/raw-aside/aa").iterdir()) / "XX") == {k.removeprefix("XX/"): v for k, v in first.items()}
    fetched(home, day="2027-01-02", a="1", b="22", c="3")
    second = tree(folder.parent)
    clock(2027, 1, 2, 12)
    assert rv.copy()
    after = bucket(home)
    assert {k: after[k] for k in before} == before
    assert {k for k in after if k not in before} == {f"files/aa/{sha('22')}", f"files/aa/{hashlib.sha256(second['XX/state.json']).hexdigest()}", "versions/aa/2027-01-02T120000Z.json"}
    rv.restore("aa", None, home / "newest")
    rv.restore("aa", "2026-12-25T120000Z", home / "first")
    assert tree(home / "newest") == second and tree(home / "first") == first
    assert rv.check()


def test_two_versions_on_one_day_and_a_clock_that_went_back(place, capsys):
    home, clock = place
    for hour, text in ((9, "1"), (17, "2")):
        clock(2026, 12, 25, hour)
        fetched(home, a=text)
        assert rv.copy()
    assert names() == ["2026-12-25T090000Z", "2026-12-25T170000Z"]
    clock(2026, 12, 25, 16)
    fetched(home, a="3")
    assert not rv.copy() and "the clock says 2026-12-25T160000Z" in capsys.readouterr().out and len(names()) == 2


def test_the_clock_is_utc(monkeypatch):
    monkeypatch.setenv("TZ", "Pacific/Auckland")
    __import__("time").tzset()
    try:
        assert abs(dt.datetime.strptime(rv.utc_now().strftime(rv.STAMP), rv.STAMP).replace(tzinfo=UTC) - dt.datetime.now(UTC)).total_seconds() < 5
    finally:
        monkeypatch.undo(), __import__("time").tzset()


def test_a_file_that_is_gone_at_the_publisher_stays_in_the_version_that_had_it(place):
    home, clock = place
    folder = fetched(home, a="1", b="2")
    rv.copy()
    shutil.rmtree(folder)
    fetched(home, a="1")
    clock(2026, 12, 26)
    assert rv.copy() and rv.check()
    assert [sorted(p for p, _ in rv.contents(v)) for v in rv.lists()["aa"]] == [["XX/a", "XX/b", "XX/state.json"], ["XX/a", "XX/state.json"]]


def test_an_area_that_is_gone_needs_a_word(place, capsys):
    home, clock = place
    fetched(home, a="1"), fetched(home, area="YY", a="2")
    rv.copy()
    shutil.rmtree(home / "data/raw/aa/YY")  # put aside, and its fetch has not begun
    clock(2026, 12, 26)
    assert not rv.copy() and "YY: in the version" in capsys.readouterr().out and len(names()) == 1
    assert rv.copy(gone=["aa"]) and len(names()) == 2


@pytest.mark.parametrize("what, said", [("cut", "its fetch is not finished"), ("rotten", "damaged"), ("lost", "missing")])
def test_a_download_that_is_not_whole_is_no_version(place, capsys, what, said):
    home, clock = place
    fetched(home, a="1", b="2"), fetched(home, source="bb", a="1")
    rv.copy()
    before = bucket(home)
    folder = fetched(home, done=what != "cut", a="9", b="8")
    if what == "rotten":
        (folder / "b").write_text("7")
    if what == "lost":
        (folder / "b").unlink()
    fetched(home, source="bb", a="5")
    clock(2026, 12, 26)
    assert not rv.copy()
    assert f"NOT RECORDED  aa: XX" in (out := capsys.readouterr().out) and said in out
    assert {k.split("/")[1] for k in bucket(home).keys() - before.keys()} == {"bb"}  # the others are recorded
    assert not rv.check()
    rv.restore("aa", None, home / "back")
    assert (home / "back/XX/a").read_text() == "1"


def test_a_fetch_that_breaks_off_leaves_the_version_alone(place, monkeypatch):
    """With the real fetch, from files that a person placed."""
    home, clock = place
    hand = home / "data/raw/aa/by_hand"
    hand.mkdir(parents=True)
    (hand / "a.csv").write_text("1"), (hand / "b.csv").write_text("2")
    cfg = {"id": "aa", "areas": {"XX": None}, "fetch": {"method": "file", "by_hand": "https://roads.test/page", "files": {n: f"file://{hand}/{n}" for n in ("a.csv", "b.csv")}}}
    monkeypatch.setattr(fetch.robots, "decided", lambda *a: None), monkeypatch.setattr(fetch.robots, "save", lambda *a: None)
    fetch.fetch(cfg, hand.parent, ["XX"])
    assert rv.copy()
    v = rv.lists()["aa"][0]
    assert {f["path"] for f in v["files"]} == {"by_hand/a.csv", "by_hand/b.csv", "XX/a.csv", "XX/b.csv", "XX/state.json"}
    assert len([k for k in bucket(home) if k.startswith("files/")]) == 3  # the file that a person placed and its copy are one
    rv.aside("aa")
    assert (hand / "a.csv").exists()
    (hand / "a.csv").write_text("new"), (hand / "b.csv").unlink()
    with pytest.raises(SystemExit):
        fetch.fetch(cfg, hand.parent, ["XX"])
    clock(2026, 12, 26)
    assert not rv.copy() and names() == [v["version"]]
    (hand / "b.csv").write_text("2")
    fetch.fetch(cfg, hand.parent, ["XX"])
    assert rv.copy() and len(names()) == 2
    rv.restore("aa", v["version"], home / "back")
    assert (home / "back/by_hand/a.csv").read_text() == "1"


def test_nothing_is_put_aside_that_the_bucket_lacks(place):
    home, _ = place
    folder = fetched(home, a="1")
    with pytest.raises(SystemExit, match="run copy first"):
        rv.aside("aa")
    rv.copy()
    (home / f"bucket/files/aa/{sha('1')}").write_text("2")
    with pytest.raises(SystemExit, match="run copy first"):
        rv.aside("aa")
    assert (folder / "a").exists()


def test_a_run_that_was_cut_off_goes_on(place, monkeypatch):
    home, _ = place
    fetched(home, a="1", b="2")
    real = rv.rclone
    def cut(*args, **k):
        if args[0] == "copy" and str(args[1]).endswith("lists"):
            raise SystemExit("the line went dead")
        return real(*args, **k)
    monkeypatch.setattr(rv, "rclone", cut)
    with pytest.raises(SystemExit):
        rv.copy()
    assert not [k for k in bucket(home) if k.startswith("versions/")] and rv.lists() == {}
    monkeypatch.setattr(rv, "rclone", real)
    assert rv.copy() and rv.check()


def test_too_much_or_the_wrong_bucket_stops(place, monkeypatch):
    home, clock = place
    fetched(home, a="1")
    with pytest.raises(SystemExit, match="nothing was sent"):
        rv.copy(most=1e-9)
    assert bucket(home) == {}
    rv.copy()
    (home / "other").mkdir(), monkeypatch.setenv("RAW_REMOTE", str(home / "other"))
    with pytest.raises(SystemExit, match="is it the right one"):
        rv.copy()


def test_check_finds_what_is_lost_or_other(place, capsys):
    home, _ = place
    fetched(home, a="1", b="2")
    rv.copy()
    (home / f"bucket/files/aa/{sha('1')}").write_text("x"), (home / f"bucket/files/aa/{sha('2')}").unlink()
    assert not rv.check()
    out = capsys.readouterr().out
    assert "OTHER BYTES in the bucket: files/aa/" in out and "MISSING in the bucket: files/aa/" in out
    with pytest.raises(SystemExit, match="missing in the bucket or has other bytes"):
        rv.restore("aa", None, home / "back")


# ---- editions, and the list

def edition(home, name, tables, uploaded=True, all_files=None):
    """tables: {source: raw_sha256, or None for an edition from before the lists had it}; all_files: {source: raw_files_sha256}, as lists have it since the edition after 2026-12-25.0"""
    (home / "release" / name).mkdir(parents=True)
    path = lambda s: f"{name}/open/{s}/traffic.parquet"
    with open(home / "release" / name / "index.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(("path", "id", "country", "state", "theme", "last_pulled")), w.writerows((path(s), s, "XX", "countrywide", "traffic", "2026-12-20") for s in tables)
    with open(home / "release" / f"{name}.commits.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(("path", "converter_commit", "raw_sha256") + ("raw_files_sha256",) * bool(all_files)), w.writerows((path(s), "c", h) + ((all_files or {}).get(s, ""),) * bool(all_files) for s, h in tables.items() if h)
    if uploaded:
        (home / "release" / f"{name}.uploaded.csv").write_text("key,bytes,sha256,state,at\n")


def three(home, clock, source="aa"):
    """Versions of January, February and March 2026"""
    for month, text in ((1, "1"), (2, "2"), (3, "3")):
        clock(2026, month, 10)
        fetched(home, day=f"2026-{month:02}-09", source=source, a=source + text)
        assert rv.copy([source])


def lines(out):
    """{version: (whether it stays, why)}"""
    found = {}
    for line in out.splitlines():
        if line.startswith(("keep", "WOULD GO")):
            word, source, version, why = line[:8].strip(), *line[8:].split(None, 2)
            found[source, version] = (word == "keep", why)
    return found


def test_the_list(place, capsys):
    home, clock = place
    three(home, clock), three(home, clock, "bb")
    edition(home, "2026-04", {"bb": sha("bb1")})
    before = bucket(home)
    rv.listed(home / "release", dt.datetime(2026, 12, 25, tzinfo=UTC))
    out = capsys.readouterr().out
    found = lines(out)
    assert found["aa", "2026-01-10T000000Z"][0] is False
    assert found["bb", "2026-01-10T000000Z"] == (True, "behind 2026-04")  # older than 6 months, and an edition that is online uses it
    assert all(found[s, f"2026-{m}-10T000000Z"] == (True, "among the newest two") for s in ("aa", "bb") for m in ("02", "03"))
    assert "aa: 1 files that no other version needs" in out and "Nothing was deleted" in out and bucket(home) == before
    rv.listed(home / "release", dt.datetime(2026, 7, 10, tzinfo=UTC))  # to the day
    assert lines(capsys.readouterr().out)["aa", "2026-01-10T000000Z"] == (True, "up to 6 months old")


def test_licence_pages_are_never_on_the_list(place, capsys):
    home, clock = place
    pages, hand = home / "data/raw/aa/licence", home / "data/raw/aa/by_hand"
    pages.mkdir(parents=True), hand.mkdir()
    (pages / "2026-01-10_terms.html").write_text("the old terms"), (hand / "terms.html").write_text("the old terms")
    three(home, clock)
    (pages / "2026-01-10_terms.html").unlink(), (hand / "terms.html").unlink()
    clock(2026, 4, 10), fetched(home, a="4"), rv.copy()
    clock(2026, 5, 10), fetched(home, a="5"), rv.copy()
    versions = rv.lists()["aa"]
    rows, go = rv.judged(versions, {}, dt.datetime(2027, 1, 1, tzinfo=UTC))
    assert [bool(why) for _, why in rows] == [False, False, False, True, True]
    assert {f["path"] for f in go} == {"XX/a"} and len(go) == 3  # and neither the page, nor the same page in by_hand/, nor a state.json


def test_the_same_data_again_is_one_version(place):
    """Licence pages are read every week, `convert` completes a state.json, and a new download can bring the same files."""
    home, clock = place
    three(home, clock)
    for month in (4, 5):
        clock(2026, month, 10)
        fetched(home, day=f"2026-{month:02}-09", a="aa3")
        rv.copy()
    rows, _ = rv.judged(rv.lists()["aa"], {}, dt.datetime(2026, 12, 25, tzinfo=UTC))
    assert [(v["version"][5:7], bool(why)) for v, why in rows] == [("01", False), ("02", True), ("03", True), ("04", True), ("05", True)]


def test_from_an_edition_to_the_raw_version(place):
    home, clock = place
    three(home, clock)
    fetched(home, day="2026-12-20", source="bb", a="b"), clock(2026, 12, 21), rv.copy(["bb"])
    edition(home, "2026-12-25", {"aa": sha("aa2"), "bb": None, "cc": None})
    told = rv.behind(home / "release", "2026-12-25", rv.lists(), lambda repo: {"bb": {"bb"}})
    assert [(t["source"], t["versions"], t["how"]) for t in told] == [("aa", ["2026-02-10T000000Z"], "SHA-256"), ("bb", ["2026-12-21T000000Z"], "day"), ("", [], "not known")]
    edition(home, "2026-12-26", {"bb": sha("fetched before there were versions")})
    assert rv.behind(home / "release", "2026-12-26", rv.lists(), lambda repo: {"bb": {"bb"}})[0]["how"] == "not known"


def test_one_hash_over_all_files_names_the_version(place):
    """Only the second file changed: by the first alone two versions fit. A file list from before 2026-12-26 has no such hash, and it is worked out from its files."""
    home, clock = place
    for month, text in ((1, "x"), (2, "y")):
        clock(2026, month, 10), fetched(home, a="same", b=text), rv.copy()
    whole = lambda *files: provenance.files_sha256([(n, sha(t)) for n, t in files])
    want = whole(("b", "x"), ("a", "same"))
    assert want == whole(("a", "same"), ("b", "x")) != whole(("a", "same"), ("b", "y")) and provenance.files_sha256([("a", None)]) == ""
    edition(home, "2026-12-25.0", {"aa": sha("same")}), edition(home, "2026-12-29.0", {"aa": sha("same")}, all_files={"aa": want}), edition(home, "2026-12-30.0", {"aa": sha("same")}, all_files={"aa": "of no version"})
    versions = rv.lists()
    old = {"aa": [v | {"areas": {a: {k: x for k, x in facts.items() if k != "raw_files_sha256"} for a, facts in v["areas"].items()}} for v in versions["aa"]]}
    assert "raw_files_sha256" in versions["aa"][0]["areas"]["XX"]
    for vs in (versions, old):
        found = {e: [(t["versions"], t["how"]) for t in rv.behind(home / "release", e, vs)] for e in ("2026-12-25.0", "2026-12-29.0", "2026-12-30.0")}
        both = ["2026-01-10T000000Z", "2026-02-10T000000Z"]
        assert found == {"2026-12-25.0": [(both, "SHA-256")], "2026-12-29.0": [(both[:1], "all files")], "2026-12-30.0": [(both, "SHA-256")]}
    (home / "data/raw/aa/XX/notes").write_text("a person put it there")  # no list of `fetch` names it
    clock(2026, 3, 10), rv.copy()
    assert rv.all_files_of(rv.lists()["aa"][2], "XX") == whole(("a", "same"), ("b", "y"))


def test_a_table_that_was_read_from_two_sources_keeps_both(place, capsys):
    home, clock = place
    three(home, clock), three(home, clock, "bb")
    edition(home, "2026-12-25", {"aa": sha("aa3")})
    told = rv.behind(home / "release", "2026-12-25", rv.lists(), beside=lambda repo: {"aa": {"bb"}})
    assert [(t["source"], len(t["versions"]), t["how"]) for t in told] == [("aa", 1, "SHA-256"), ("bb", 3, "read beside it")]
    beside = rv.beside_of(REPO)
    assert beside["at_gip_attributes"] == {"at_gip_ogd"} and not beside["fr_lyon_vitesse"]


def test_no_list_when_an_edition_is_not_known(place, monkeypatch):
    home, clock = place
    three(home, clock)
    (home / "release").mkdir()
    with pytest.raises(SystemExit, match="no edition"):
        rv.listed(home / "release")
    edition(home, "2026-04", {"cc": None})
    monkeypatch.setattr(rv.behind, "__defaults__", (lambda repo: {}, lambda repo: {}))
    with pytest.raises(SystemExit, match="nobody can say from which"):
        rv.listed(home / "release")
    (home / "release/2026-03.uploaded.csv").write_text("key\n")
    with pytest.raises(SystemExit, match="2026-03: was sent"):
        rv.listed(home / "release")


def test_the_hash_is_the_one_that_converted_tables_have(tmp_path):
    pages = {f"p{i:05}.csv.gz": bytes([i]) for i in (1, 2)}
    for name, body in pages.items():
        (tmp_path / name).write_bytes(body)
    for state in ({"files": {"b": {"url": "u", "sha256": "x"}, "a": {"url": "u", "sha256": "y"}}}, {"pages": 2, "url": "u"}):
        state |= {"retrieved_at": "2026-12-20T01:02:03Z", "source_modified": None}
        (tmp_path / "state.json").write_text(json.dumps(state))
        cfg = {"fetch": {}, "areas": {}}
        if "pages" in state:
            cfg = {"fetch": {"url": "u", "area_column": "a", "where": "1=1"}, "areas": {tmp_path.name: 1}}
        of, facts = {n: hashlib.sha256(b).hexdigest() for n, b in pages.items()}, provenance.raw_facts(cfg, tmp_path)
        assert rv.raw_sha256(state, of) == facts["raw_sha256"] and rv.raw_files_sha256(state, of) == provenance.raw_files_sha256(facts) != ""
    assert facts["raw_sha256"] == provenance.files_sha256(sorted(of.items(), reverse=True))  # of pages the two are the same
    (tmp_path / "state.json").write_text(json.dumps({"files": {"a": {"url": "u", "sha256": "x"}}, "retrieved_at": "2026-12-20T01:02:03Z", "source_modified": None}))
    assert provenance.raw_files_sha256(provenance.raw_facts({}, tmp_path)) == provenance.files_sha256([("a", "x")])


def test_months():
    at = lambda *t: dt.datetime(*t, tzinfo=UTC)
    assert rv.months_before(at(2027, 1, 31), 6) == at(2026, 7, 31) and rv.months_before(at(2026, 8, 31), 6) == at(2026, 2, 28) and rv.months_before(at(2026, 6, 30), 6) == at(2025, 12, 30)


def test_every_configuration_leads_to_its_raw_folder():
    folders = rv.folders_of(REPO)
    assert folders["fr_lyon_chaussees"] and all(folders.values())


def test_nothing_deletes():
    text = (REPO / "rst/raw_versions.py").read_text() + (REPO / "handback/on-linux/raw_copy.sh").read_text()
    assert not [w for w in ("delete\"", "deletefile", "purge", "rmtree", "unlink", "\"sync\"", "\"move\"", "os.remove") if w in text]


def test_the_script(place):
    """raw_copy.sh as a person calls it, with a folder for the bucket."""
    home, _ = place
    fetched(home, a="1")
    env = os.environ | {"WORK": str(home), "HOME": str(home), "UV_CACHE_DIR": os.environ.get("UV_CACHE_DIR") or str(pathlib.Path.home() / ".cache/uv")}
    env.pop("RST_DATA")
    go = lambda *a: subprocess.run([REPO / "handback/on-linux/raw_copy.sh", *a], cwd=home, env=env, capture_output=True, text=True)
    assert go("copy").returncode == 0 and go("check").returncode == 0
    assert (r := go("restore", "aa", "back")).returncode == 0, r.stderr
    assert (home / "back/XX/a").read_text() == "1"
    assert go("restore", "aa", "2020-01-01T000000Z", "other").returncode == 1
    assert "1 sources, 1 versions" in go("look").stdout and "2 files" in go("look", "aa").stdout
