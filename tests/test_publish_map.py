"""The upload of the map's files, against tests/fake_bucket.py. Nothing here goes out."""
import hashlib, json

import pytest

from rst import bucket, hosting, publish_map as pm
from tests import fake_bucket


def of(body, kind, suffix="pmtiles"):
    sha = hashlib.sha256(body).hexdigest()
    return {"name": f"{kind}-{sha[:12]}.{suffix}", "bytes": len(body), "sha256": sha}


@pytest.fixture
def cloud(tmp_path, monkeypatch):
    squares, streets, lists = (tmp_path / n for n in ("squares", "streets", "lists"))
    for d in (squares, streets, lists): d.mkdir()
    bodies = {"coverage": b"PMTiles squares", "roads": b"PMTiles roads", "ground": b"PMTiles ground"}
    setting = of(bodies["coverage"], "coverage") | {"lines": {}, "streets": of(b"{}", "streets", "json") | {"files": [of(bodies[k], k) for k in ("roads", "ground")]}}
    (squares / "coverage-1.pmtiles").write_bytes(bodies["coverage"]), (streets / "streets.json").write_bytes(b"{}")  # they get their names only here
    for f, k in zip(setting["streets"]["files"], ("roads", "ground")): (streets / f["name"]).write_bytes(bodies[k])
    (tmp_path / "map_files.json").write_text(json.dumps(setting))
    with fake_bucket.running(tmp_path, monkeypatch) as (store, base, keys):
        (lists / "2026-01-02.0.uploaded.csv").write_text("key,bytes,sha256,state,at\n2026-01-02.0/index.csv,5,x,sent,2026-01-02\n")
        (store / bucket.BUCKET / "2026-01-02.0").mkdir(); (store / bucket.BUCKET / "2026-01-02.0/index.csv").write_text("12345")
        yield tmp_path, store, setting, lambda *more: pm.main([str(tmp_path / "map_files.json"), str(squares), str(streets), "--lists", str(lists), "--keys", str(keys), "--base", base, *more])


def keys_of(store):
    return [k for _, k in fake_bucket.log(store)]


def test_nothing_is_sent_without_being_asked(cloud, capsys):
    _, store, _, run = cloud; run()
    assert "4 files" in (said := capsys.readouterr().out) and "NOTHING WAS SENT" in said and not (store / "log").exists()


def test_the_list_of_the_roads_goes_last_and_nothing_twice(cloud):
    _, store, setting, run = cloud; run("--upload")
    assert len(keys_of(store)) == 4 and keys_of(store)[-1] == f"map/{setting['streets']['name']}"
    head = json.loads((store / bucket.BUCKET / "map" / (setting["name"] + ".head")).read_text())
    assert head == {"Content-Type": "application/vnd.pmtiles", "Cache-Control": bucket.FOREVER}
    run("--upload"); assert len(keys_of(store)) == 4


def test_another_map_leaves_the_one_before(cloud):
    folder, store, setting, run = cloud; run("--upload"); body = b"PMTiles other squares"
    (folder / "squares/coverage-2.pmtiles").write_bytes(body), (folder / "map_files.json").write_text(json.dumps(setting | of(body, "coverage")))
    run("--upload"); there = {p.name for p in (store / bucket.BUCKET / "map").glob("*.pmtiles")}
    assert len(keys_of(store)) == 5 and {setting["name"], of(body, "coverage")["name"]} <= there


def test_what_went_up_in_another_way_stays(cloud, capsys):
    _, store, setting, run = cloud; at = store / bucket.BUCKET / "map" / setting["name"]
    at.parent.mkdir(); at.write_bytes(b"PMTiles squares"); run("--upload")
    assert "there already" in capsys.readouterr().out and len(keys_of(store)) == 3 and f"map/{setting['name']}" not in keys_of(store)


def test_another_file_of_that_name_stops_it(cloud):
    _, store, setting, run = cloud; at = store / bucket.BUCKET / "map" / setting["name"]
    at.parent.mkdir(); at.write_bytes(b"PMTiles strange")
    with pytest.raises(SystemExit, match="nothing was sent"): run("--upload")
    assert not (store / "log").exists()


def test_a_damaged_file_is_sent_again(cloud):
    _, store, setting, run = cloud; (store / "damage").write_text(setting["name"])
    with pytest.raises(SystemExit, match="not in the bucket as they are here"): run("--upload")
    assert not any("streets-" in k for k in keys_of(store))
    (store / "damage").unlink(); run("--upload")
    assert keys_of(store)[-1] == f"map/{setting['streets']['name']}"


@pytest.mark.parametrize("fault, says", [("missing", "as map_files.json has it"), ("name", "without the beginning"), ("lists", "--lists")])
def test_refuses(cloud, fault, says):
    folder, store, setting, run = cloud
    if fault == "missing": (folder / "squares/coverage-1.pmtiles").write_bytes(b"PMTiles squarez")
    if fault == "name": (folder / "map_files.json").write_text(json.dumps(setting | {"name": "../index.html"}))
    if fault == "lists": next((folder / "lists").glob("*")).unlink()
    with pytest.raises(SystemExit, match=says): run("--upload")
    assert not (store / "log").exists()


def test_the_address_without_the_package_of_hosting():
    assert pm.address() == hosting.BASE
