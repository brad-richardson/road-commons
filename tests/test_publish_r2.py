"""The upload of an edition, against tests/fake_bucket.py: a bucket that is a folder, and an `aws` that copies into it. Nothing here goes out."""
import csv, hashlib, json, pathlib, shutil, subprocess, sys, urllib.error, urllib.request

import pytest

from rst import bucket, publish_r2, release
from tests import fake_bucket
from tests.test_provenance import con, done  # noqa: F401  (fixtures)
from tests.test_release import redraw, released, three  # noqa: F401  (fixtures)


@pytest.fixture
def cloud(three, tmp_path, monkeypatch):  # noqa: F811
    """(folder of the release, bucket, run, ...): the release of three sources, checked, with its address on this computer."""
    rel, repo, data, source = three
    with fake_bucket.running(tmp_path, monkeypatch) as (store, base, keys):
        (repo / "rst/hosting.yaml").write_text(f"base: {base}\n")
        release.build(rel, "2026-12", repo, data, report="https://roads.test/report")
        monkeypatch.setattr(release, "stray", lambda *a: None)
        assert [n for n, _, f in release.check(rel / "2026-12", land="none here") if f] == []
        (tmp_path / "yes.csv").write_text("source,take,reason\naa,yes,\nbb,yes,\ncc,yes,\n")
        def run(*args, approved="yes.csv", edition="2026-12"):
            publish_r2.main([str(rel), "--edition", edition, "--approved", str(tmp_path / approved), "--keys", str(keys), *args])
        yield rel, store, run, (repo, data, source)


def log(store):
    return [k for _, k in fake_bucket.log(store)]


def test_without_a_flag_nothing_is_sent(cloud, capsys):
    rel, store, run, _ = cloud
    run()
    assert log(store) == [] and "NOTHING WAS SENT" in capsys.readouterr().out and not (rel / "2026-12.uploaded.csv").exists()


def test_everything_arrives_and_latest_comes_last(cloud):
    rel, store, run, _ = cloud
    run("--upload")
    keys = log(store)
    here = {p.relative_to(rel).as_posix() for d in ("2026-12", "latest") for p in (rel / d).rglob("*") if p.is_file()}
    assert set(keys) == here and len(keys) == len(here) and all(k.startswith("latest/") for k in keys[-4:]) and {k.rpartition("/")[2] for k in keys[-6:-4]} == {"index.csv", "index.parquet"}
    head = lambda k: json.loads((store / f"road-commons/{k}.head").read_text())
    assert "immutable" in head("2026-12/README.md")["Cache-Control"] and "max-age=300" in head("latest/index.csv")["Cache-Control"]
    run("--upload")  # once more: only latest/
    assert len(log(store)) == len(here) + 4


def test_after_a_stop_it_goes_on(cloud):
    rel, store, run, _ = cloud
    (store / "fail").write_text("bb/speed_limits.parquet")
    with pytest.raises(RuntimeError, match="no luck"):
        run("--upload")
    assert not [k for k in log(store) if "latest" in k or k.endswith("index.csv")]
    (store / "fail").unlink()
    run("--upload")
    assert len(log(store)) == len(set(log(store)))


def test_an_edition_never_changes(cloud):
    rel, store, run, (repo, data, _) = cloud
    run("--upload")
    before = log(store)
    release.build(rel, "2026-12", repo, data, report="https://roads.test/elsewhere")  # another README
    with pytest.raises(SystemExit, match="files.csv is missing"):
        run("--upload")
    release.check(rel / "2026-12", land="none here")
    with pytest.raises(SystemExit, match="An edition never changes"):
        run("--upload")
    (rel / "2026-12.uploaded.csv").unlink()  # the list is lost: the bucket itself says no
    with pytest.raises(SystemExit, match="did not send it"):
        run("--upload")
    assert log(store) == before


def test_what_must_not_go_out_stops_it(cloud, tmp_path, monkeypatch):
    rel, store, run, _ = cloud
    (tmp_path / "two.csv").write_text("source,take,reason\naa,yes,\nbb,yes,\ncc,no,wait\n")
    with pytest.raises(SystemExit, match="not approved: cc"):
        run("--upload", approved="two.csv")
    with monkeypatch.context() as m:
        m.setattr(bucket, "FULL", 1000)
        with pytest.raises(SystemExit, match="would hold"):
            run("--upload")
    paper = next((rel / "2026-12").rglob("LICENSE.txt"))
    paper.write_text(paper.read_text() + "x")  # changed after the check, or damaged by the copy
    with pytest.raises(SystemExit, match="1 files are not as they were checked"):
        run("--upload")
    assert log(store) == []


def test_a_withdrawn_file_is_not_sent_again(cloud):
    rel, store, run, _ = cloud
    table = next((rel / "2026-12").rglob("*.parquet")).relative_to(rel).as_posix()
    (rel / "latest/withdrawn.csv").write_text(f"path,withdrawn_on,reason\n{table},2026-12-23,bought values\n")
    with pytest.raises(SystemExit, match="withdrawn, and here again"):
        run("--upload")
    assert log(store) == []


def test_a_damaged_file_and_a_missing_rule_are_seen(cloud, capsys):
    rel, store, run, _ = cloud
    run("--upload")
    f = store / "road-commons/2026-12/open/europe/xx/countrywide/aa/LICENSE.txt"
    f.write_bytes(f.read_bytes()[:-5]), (store / "cors").unlink()
    with pytest.raises(SystemExit):
        run("--verify")
    out = capsys.readouterr().out
    assert "aa/LICENSE.txt" in out and "CORS rule" in out
    bad = [r for r in csv.DictReader((rel / "2026-12.verified.csv").open()) if r["faults"]]
    assert len(bad) == 3


def test_the_cache_time_is_the_one_a_reader_gets(cloud, capsys):
    """2026-12-23: with ?check= behind the name, latest/ came with 4 hours; without it with our 5 minutes."""
    rel, store, run, _ = cloud
    (store / "cache").write_text("query")
    run("--upload")
    (store / "cache").write_text("all")
    with pytest.raises(SystemExit):
        run("--verify")
    assert "cache public, max-age=14400" in capsys.readouterr().out


def test_no_answer_stays_open(cloud, monkeypatch):
    """2026-12-23: 2,250 files, each asked for once, and as many open connections: the system allowed no more, and the upload stopped before the first file."""
    rel, store, run, _ = cloud
    seen, most, real = [], [0], urllib.request.urlopen
    still_open = lambda: sum(not r.isclosed() for r in seen)
    def urlopen(*a, **k):
        most[0] = max(most[0], still_open())
        try:
            seen.append(r := real(*a, **k))
            return r
        except urllib.error.HTTPError as e:
            seen.append(e.fp)
            raise
    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    run("--upload")
    assert len(seen) > 20 and most[0] <= bucket.AT_ONCE and still_open() == 0


def test_a_trial_of_a_few_files(cloud, capsys):
    rel, store, run, _ = cloud
    run("--upload", "--limit", "2")
    assert len(log(store)) == 2 and not [k for k in log(store) if "index" in k or "latest" in k] and "verified 2 files" in capsys.readouterr().out
    run("--upload")
    assert len(log(store)) == len(set(log(store))) and "latest/latest.json" in log(store)


def test_it_stands_alone(cloud, tmp_path):
    """Copied to an empty folder and run by plain Python, without packages and without this repository."""
    rel, *_ = cloud
    (tmp_path / "elsewhere").mkdir()
    script = tmp_path / "elsewhere/publish_r2.py"
    for name in ("publish_r2.py", "bucket.py"):
        shutil.copy(pathlib.Path(publish_r2.__file__).with_name(name), script.with_name(name))
    r = subprocess.run([sys.executable, "-E", "-S", str(script), str(rel), "--edition", "2026-12", "--approved", str(tmp_path / "yes.csv")], cwd=tmp_path / "elsewhere", capture_output=True, text=True)
    assert r.returncode == 0 and "NOTHING WAS SENT" in r.stdout and "0.00 GB to send" in r.stdout, r.stderr


def after(cloud, edition="2027-01"):
    """The edition after: aa has another limit, bb and cc are as they were."""
    rel, _, _, (repo, data, source) = cloud
    redraw(data, "aa", ",50,", ",60,"), source("aa")
    release.build(rel, edition, repo, data, report="https://roads.test/report", previous=rel / "2026-12/index.csv")
    assert [n for n, _, f in release.check(rel / edition, land="none here", known={"edition_jumps": []}) if f] == []
    return release.read_index(rel / edition / "index.csv")


def test_an_unchanged_file_is_copied_inside_the_bucket(cloud, capsys):
    rel, store, run, _ = cloud
    run("--upload")
    n, index = len(log(store)), after(cloud)
    capsys.readouterr()
    run(edition="2027-01")
    assert "copy  application/vnd.apache.parquet" in capsys.readouterr().out and len(log(store)) == n
    run("--upload", edition="2027-01")
    how = {k: x for x, k in fake_bucket.log(store)[n:]}
    of = lambda i: {x for k, x in how.items() if f"/{i}/" in k}
    assert of("bb") == of("cc") == {"copy-object"} and how["2027-01/open/europe/xx/countrywide/aa/speed_limits.parquet"] == how["2027-01/index.csv"] == how["latest/latest.json"] == "cp"
    for r in index:  # what a reader finds who goes by the index: every address, in the folder of this edition
        assert r["path"].startswith("2027-01/") and hashlib.sha256(urllib.request.urlopen(r["url"]).read()).hexdigest() == r["sha256"]
    same = {r["id"] for r in index for o in release.read_index(rel / "2026-12/index.csv") if (o["id"], o["sha256"]) == (r["id"], r["sha256"])}
    assert same == {"bb", "cc"} == {r["id"] for r in index if r["last_changed_in"] == "2026-12"}
    head = json.loads((store / "road-commons/2027-01/open/europe/xx/countrywide/cc/LICENSE.txt.head").read_text())
    assert "immutable" in head["Cache-Control"] and head["Content-Type"].startswith("text/plain")


def test_what_is_no_longer_in_the_bucket_is_sent(cloud):
    """The list says that the older edition has it; a person has deleted it since."""
    rel, store, run, _ = cloud
    run("--upload")
    n = len(log(store))
    after(cloud)
    shutil.rmtree(store / "road-commons/2026-12/open/europe/xx/countrywide/cc")
    run("--upload", edition="2027-01")
    how = {k.rsplit("/", 2)[1]: x for x, k in fake_bucket.log(store)[n:] if k.endswith("speed_limits.parquet")}
    assert how == {"aa": "cp", "bb": "copy-object", "cc": "cp"}


@pytest.mark.parametrize("damaged", ["cc/speed_limits.parquet", "aa/speed_limits.parquet"])
def test_a_file_that_came_with_other_bytes_stops_it_before_the_index(cloud, damaged):
    """A copy inside the bucket, or one that was sent. The same command mends it, as the edition is not out yet."""
    rel, store, run, _ = cloud
    run("--upload")
    after(cloud)
    (store / "damage").write_text(damaged)
    with pytest.raises(SystemExit, match=f"{damaged}: other content"):
        run("--upload", edition="2027-01")
    assert not (store / "road-commons/2027-01/index.csv").exists() and '"2026-12"' in (store / "road-commons/latest/latest.json").read_text()
    assert [k for k, r in bucket.sent(rel, "2027-01").items() if r["state"] == "wrong"] == [f"2027-01/open/europe/xx/countrywide/{damaged}"]
    (store / "damage").unlink()
    run("--upload", edition="2027-01")
    assert '"2027-01"' in (store / "road-commons/latest/latest.json").read_text()


def test_a_bucket_with_checksums_of_another_kind_is_read(cloud, capsys):
    rel, store, run, _ = cloud
    (store / "etag").write_text("")
    run("--upload")
    assert "size and checksum of all are right" in capsys.readouterr().out
    (store / "road-commons").rename(store / "gone"), (store / "road-commons").mkdir()
    with pytest.raises(SystemExit, match="is it the right one"):
        run("--upload")


def test_parts_and_the_key(tmp_path, monkeypatch):
    """The checksum of a file that `aws` sends in parts; and only the key in its file is used."""
    with fake_bucket.running(tmp_path, monkeypatch) as (store, _, keys):
        big = tmp_path / "big.parquet"
        big.write_bytes(bytes(range(256)) * 70_000)  # 18 MB, three parts
        f = {"key": "x/big.parquet", "path": big, "type": "a/b", "cache": "c"}
        bucket.send(f, keys)
        held = bucket.listing(keys)["x/big.parquet"]
        assert held.bytes == big.stat().st_size and held.etag.endswith("-3") and held.etag in bucket.etags(big) and held.modified
        with pytest.raises(RuntimeError, match="not one of the commands"):
            bucket.aws(keys, "s3", "rm", "s3://road-commons/x")
        monkeypatch.setenv("PATH", "")
        with pytest.raises(SystemExit, match="not installed"):
            bucket.listing(keys)


def test_an_edition_that_is_not_complete_is_refused(cloud):
    rel, store, run, _ = cloud
    (rel / "2026-12").rename(rel / "2027-01")
    for p in (rel / "2026-12.files.csv", rel / "latest/latest.json"):
        text = p.read_text()
        p.unlink(missing_ok=True), (p.with_name(p.name.replace("2026-12", "2027-01"))).write_text(text.replace("2026-12", "2027-01"))
    with pytest.raises(SystemExit, match="stand in the folder of another edition|not as they were checked"):
        run("--upload", edition="2027-01")
    assert log(store) == []


def test_what_a_person_deleted_does_not_come_back(cloud):
    """A file that must not be public was deleted at once, before there was a new edition."""
    rel, store, run, _ = cloud
    run("--upload")
    n, key = len(log(store)), "2026-12/open/europe/xx/countrywide/cc/speed_limits.parquet"
    (store / "road-commons" / key).unlink()
    for _ in range(2):
        with pytest.raises(SystemExit, match=f"{key}: was sent and is no longer in the bucket"):
            run("--upload")
    assert len(log(store)) == n and bucket.sent(rel, "2026-12")[key]["state"] == "sent"
