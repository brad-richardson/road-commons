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
