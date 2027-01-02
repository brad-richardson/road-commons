"""rst/refresh.py: what is due, how it is cut into parts, and how results are taken over."""
import csv, datetime as dt

from rst import fingerprints, refresh

TODAY = dt.date(2027, 1, 10)
FILE = {"fetch": {"method": "file"}}


def prints(source, pulled, bytes=10, url="https://a.example/x"):
    return {"source": source, "area": "XX", "name": "f", "files": 1, "bytes": bytes, "sha256": "s", "last_modified": "", "etag": "", "pulled_at": pulled, "url": url}


def test_what_is_due_and_why_not():
    cfgs = {"newer": FILE, "same": FILE, "old": FILE, "young": FILE, "hand": {"fetch": {"by_hand": "a person"}}, "held": {"fetch": {"method": "held"}}, "reader": {"raw_of": "same"}, "just": FILE, "tried": FILE}
    p = [prints("newer", "2026-12-01T00:00:00Z"), prints("same", "2026-11-01T00:00:00Z"), prints("old", "2026-12-01T00:00:00Z"), prints("young", "2026-12-20T00:00:00Z"), prints("just", "2027-01-08T00:00:00Z"), prints("tried", "2026-11-01")]
    status = [{"source": "newer", "data": "Newer than our copy"}, {"source": "same", "data": "Nothing newer"}, {"source": "old", "data": "Reachable, nothing to compare"}, {"source": "just", "data": "Newer than our copy"}, {"source": "tried", "data": "Changed since our copy"}]
    log = [{"source": "tried", "at": "2027-01-07T010101Z"}]
    owners, left = refresh.due(set(cfgs) | {"gone"}, cfgs, p, status, log, TODAY)
    assert owners == [("newer", "the weekly check saw something newer"), ("old", "the check cannot compare it, and our copy is 40 days old")]
    assert left == {"no pipeline": 1, "a person downloads it, or it comes from another project": 2, "fetched or tried in the last 6 days": 2, "the weekly check saw nothing newer": 2, "not compared, copy younger than 30 days": 1}
    assert refresh.due(set(cfgs), cfgs, p, status, log, TODAY, only={"reader", "hand"})[0] == [("same", "asked for")]  # the download that the reader reads; never what a person downloads


def test_parts_keep_a_host_together_and_readers_behind_their_download():
    cfgs = {"a1": FILE, "a2": FILE, "b": FILE, "c": FILE, "a1_attributes": {"raw_of": "a1"}}
    p = [prints("a1", "", 30e9, "https://a.example/1"), prints("a2", "", 1, "https://a.example/2"), prints("b", "", 20e9, "https://b.example/"), prints("c", "", 15e9, "https://c.example/")]
    assert refresh.parts(["a1", "a2", "b", "c"], cfgs, p, most=1) == [["a1", "a1_attributes", "a2", "b", "c"]]
    assert refresh.parts(["a1", "a2", "b", "c"], cfgs, p, most=2) == [["a1", "a1_attributes", "a2"], ["b", "c"]]
    assert refresh.parts(["a2"], cfgs, p, most=8) == [["a2"]]  # little to fetch: one part


def test_results_replace_the_older_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(fingerprints, "FILE", tmp_path / "fingerprints.csv"), monkeypatch.setattr(refresh, "LOG", tmp_path / "log.csv")
    def write(path, columns, rows):
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", newline="") as fh:
            w = csv.DictWriter(fh, columns); w.writeheader(); w.writerows(rows)
    write(fingerprints.FILE, fingerprints.COLUMNS, [prints("a", "2026-12-01"), prints("b", "2026-12-01")])
    write(tmp_path / "r1/fingerprints.csv", fingerprints.COLUMNS, [prints("b", "2027-01-10")])
    write(tmp_path / "r1/log.csv", refresh.LOG_COLUMNS, [{"source": "b", "at": "2027-01-10T000000Z", "result": "new files", "seconds": 3, "note": ""}, {"source": "c", "at": "2027-01-10T000000Z", "result": "failed", "seconds": 1, "note": "no answer"}])
    assert refresh.main(["record", str(tmp_path / "r1")]) == 0
    assert [(r["source"], r["pulled_at"]) for r in refresh.read(fingerprints.FILE)] == [("a", "2026-12-01"), ("b", "2027-01-10")]
    assert [(r["source"], r["result"]) for r in refresh.read(refresh.LOG)] == [("b", "new files"), ("c", "failed")]


def test_a_fetch_as_young_as_what_the_check_saw_settles_it_and_the_longest_untried_comes_first():
    """The weekly check compares with the newest edition, so it says "newer" until an edition has the fetch. With a limit, the first sources by name were taken every week and the rest never."""
    cfgs = {s: FILE for s in ("a_settled", "b_again", "c_never", "d_long_ago", "e_changed")}
    p = [prints("a_settled", "2027-01-01"), prints("b_again", "2026-12-20"), prints("d_long_ago", "2026-11-01"), prints("e_changed", "2027-01-02")]
    status = [{"source": "a_settled", "data": "Newer than our copy", "newest_date_named": "2026-12-30", "since": "2026-12-28"},
              {"source": "b_again", "data": "Newer than our copy", "newest_date_named": "2026-12-30", "since": "2026-12-14"},
              {"source": "c_never", "data": "Newer than our copy", "newest_date_named": "", "since": "2026-12-28"},
              {"source": "d_long_ago", "data": "Changed since our copy", "newest_date_named": "", "since": "2026-12-28"},
              {"source": "e_changed", "data": "Changed since our copy", "newest_date_named": "", "since": "2026-12-28"}]
    log = [{"source": "b_again", "at": "2026-12-27T000000Z"}]
    owners, left = refresh.due(set(cfgs), cfgs, p, status, log, TODAY)
    assert [s for s, _ in owners] == ["c_never", "d_long_ago", "b_again"]
    assert left == {"fetched since the weekly check saw something newer": 2}


def test_a_run_keeps_the_key_from_the_converters_and_a_reader_waits_for_its_download(tmp_path, monkeypatch):
    cfgs = {"own": FILE, "own_reader": {"raw_of": "own"}, "bad": FILE, "bad_reader": {"raw_of": "bad"}}
    asked, sent = [], []
    monkeypatch.setenv("RST_DATA", str(tmp_path / "data")), monkeypatch.setenv("RAW_REMOTE", "r:raw"), monkeypatch.setenv("STAGING_REMOTE", "r:raw/staged"), monkeypatch.setenv("R2_SECRET_ACCESS_KEY", "k")
    monkeypatch.setattr(refresh, "configs", lambda: cfgs)
    def one(source, cfgs, old, minutes=60):
        asked.append(source)
        return {"own": ("new files", "1 new", [prints("own", "2027-01-10")]), "own_reader": ("converted", "reads", []), "bad": ("failed", "no answer", [])}[source]
    monkeypatch.setattr(refresh, "one", one), monkeypatch.setattr(refresh, "stored", lambda what, *command: sent.append(command[1:4] if command[0] != "rclone" else command[:2]))
    assert refresh.main(["run", "own", "own_reader", "bad", "bad_reader", "--results", str(tmp_path / "r")]) == 0
    assert asked == ["own", "own_reader", "bad"]  # the reader of a failed download does not start it over
    assert sent == [("-m", "rst.raw_versions", "copy"), ("rclone", "copy"), ("rclone", "touch"), ("rclone", "copy"), ("rclone", "touch")]  # a reader has no download of its own to store
    assert [(r["source"], r["result"]) for r in refresh.read(tmp_path / "r/log.csv")] == [("own", "new files"), ("own_reader", "converted"), ("bad", "failed"), ("bad_reader", "failed")]
    assert [r["source"] for r in refresh.read(tmp_path / "r/fingerprints.csv")] == ["own"]
    assert not {"RAW_REMOTE", "STAGING_REMOTE", "R2_SECRET_ACCESS_KEY", "RCLONE_CONFIG_R_ENDPOINT"} & set(refresh.without_storage()) and "RST_DATA" in refresh.without_storage()


def test_what_storing_says_stays_out_of_the_public_record(monkeypatch, capsys):
    import subprocess, types
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: types.SimpleNamespace(returncode=1, stdout="", stderr="Failed to copy: https://account-id.r2.example/bucket: no such host"))
    try: refresh.stored("the tables", "rclone", "copy", "a", "b"); said = ""
    except RuntimeError as e: said = str(e)
    assert said == "the tables could not be stored; the run's log says why" and "account-id" in capsys.readouterr().err
