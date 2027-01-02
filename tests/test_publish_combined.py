"""The upload of the combined tables, against tests/fake_bucket.py. Nothing here goes out."""
import hashlib, json

import pytest

from rst import bucket, publish_combined as pc
from tests import fake_bucket

ED = "2026-01-02.0"


@pytest.fixture
def cloud(tmp_path, monkeypatch):
    folder, lists = tmp_path / "combined", tmp_path / "lists"
    for d in (folder / "type=speed_limits", lists): d.mkdir(parents=True)
    with fake_bucket.running(tmp_path, monkeypatch) as (store, base, keys):
        files = []
        for n in range(2):
            body = b"PAR1" + bytes([n]) * 50; path = f"type=speed_limits/0{n}.parquet"; (folder / path).write_bytes(body)
            files.append({"url": f"{base}/{ED}/{path}", "path": path, "bytes": len(body), "sha256": hashlib.sha256(body).hexdigest()})
        told = {"release": ED, "columns": f"{base}/{ED}/FIELDS.md", "tables": [{"type": "speed_limits", "files": files}]}
        (folder / "combined.json").write_text(json.dumps(told))
        (lists / f"{ED}.uploaded.csv").write_text(f"key,bytes,sha256,state,at\n{ED}/index.csv,5,x,sent,2026-01-02\n")
        (store / bucket.BUCKET / ED).mkdir(); (store / bucket.BUCKET / ED / "index.csv").write_text("12345")
        yield folder, store, lists, keys, told, lambda *more: pc.main([str(folder), "--edition", ED, "--lists", str(lists), "--keys", str(keys), *more])


def log(store):
    return [k for _, k in fake_bucket.log(store)]


def test_nothing_is_sent_without_being_asked(cloud, capsys):
    _, store, *_, run = cloud; run()
    assert "NOTHING WAS SENT" in capsys.readouterr().out and not (store / "log").exists()


def test_upload_list_last_and_no_secret_shown(cloud, capsys):
    _, store, lists, *_, run = cloud; run("--upload"); said = capsys.readouterr()
    assert sorted(log(store)[:2]) == [f"{ED}/type=speed_limits/{n}.parquet" for n in ("00", "01")] and log(store)[2:] == [f"{ED}/combined.json"]
    assert "3 without fault, 3 of them read whole" in said.out and "very-secret" not in said.out + said.err
    assert {r["state"] for r in bucket.sent(lists, f"{ED}.combined").values()} == {"sent"} and bucket.total(lists, []) > 100  # publish_r2 counts them too
    run("--upload"); assert len(log(store)) == 3  # nothing twice


def test_goes_on_after_a_stop(cloud):
    _, store, *_, run = cloud; (store / "fail").write_text("01.parquet")
    with pytest.raises(RuntimeError): run("--upload")
    assert not (store / bucket.BUCKET / ED / "combined.json").exists()
    (store / "fail").unlink(); run("--upload")
    assert str(log(store)).count("00.parquet") == 1


def test_a_file_that_is_there_already_stops_it(cloud):
    _, store, *_, run = cloud; (store / bucket.BUCKET / ED / "combined.json").write_text("{}")
    with pytest.raises(SystemExit, match="nothing was sent"): run("--upload")
    assert not (store / "log").exists()


@pytest.mark.parametrize("fault, says", [("other", "not the file of the list"), ("extra", "not on the list"), ("alike", "share-alike"), ("key", "no storage key")])
def test_refuses(cloud, fault, says):
    folder, store, _, keys, told, run = cloud
    if fault == "other": (folder / "type=speed_limits/01.parquet").write_bytes(b"PAR1" + b"x" * 50)
    if fault == "extra": (folder / "notes.txt").write_text("x")
    if fault == "alike": told["tables"][0]["share_alike"] = True; (folder / "combined.json").write_text(json.dumps(told))
    if fault == "key": (keys / "credentials").unlink()
    with pytest.raises(SystemExit, match=says): run("--upload")
    assert not (store / "log").exists()


def test_verify_finds_other_content(cloud, capsys):
    _, store, *_, run = cloud; run("--upload"); (store / bucket.BUCKET / ED / "type=speed_limits/00.parquet").write_bytes(b"PAR1" + b"y" * 50)
    with pytest.raises(SystemExit): run("--verify")
    assert "00.parquet (whole file): other SHA-256" in capsys.readouterr().out
