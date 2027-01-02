import json

from rst import fingerprints


def rows(tmp_path, files):
    d = tmp_path / "raw/aa/XX"
    d.mkdir(parents=True, exist_ok=True)
    (d / "state.json").write_text(json.dumps({"files": {n: {"url": "https://a.org/" + n, "bytes": 5, **f} for n, f in files.items()}}))
    return fingerprints.collect(tmp_path / "raw")


def test_a_later_run_can_say_what_changed(tmp_path):
    old = rows(tmp_path, {"a.csv": {"sha256": "1", "etag": "x"}, "p.00001.json.gz": {"sha256": "2"}, "p.00002.json.gz": {"sha256": "3"}, "c.csv": {"sha256": "4"}, "d.zip": {"sha256": "5", "modified": "Mon"}})
    assert [(r["name"], r["files"], r["bytes"]) for r in old] == [("a.csv", 1, 5), ("p.json.gz", 2, 10), ("c.csv", 1, 5), ("d.zip", 1, 5)]
    new = rows(tmp_path, {"a.csv": {"sha256": "", "etag": "x"}, "p.00001.json.gz": {"sha256": "2"}, "p.00002.json.gz": {"sha256": "9"}, "d.zip": {"sha256": "", "modified": "Mon"}, "e.csv": {"sha256": "6"}})
    assert {k[2]: v for k, v in fingerprints.compare(old, new).items()} == {"a.csv": "unchanged", "p.json.gz": "changed", "c.csv": "gone", "d.zip": "unchanged", "e.csv": "new"}
