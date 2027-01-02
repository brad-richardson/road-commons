"""Folders by environment, one place that counts, and nothing written where nothing is to be written."""
import csv, hashlib, os, pathlib, re, subprocess, sys

import pytest

from rst import handover, hosts, places, release, safely
from tests.test_provenance import REPO


def test_only_places_names_folders_of_the_mac():
    files = subprocess.run(["git", "-C", str(REPO), "ls-files", "check.py", "test_all.sh", "rst/*.py", "map/*.py", "areas/*.py", "coverage_map/*.py", "website/*.py", "defaults/*.py", "pipelines/*.yaml"],
                           capture_output=True, text=True, check=True).stdout.split()
    named = {f: found for f in files if (found := [m for m in re.findall(r"/Volumes/\w[^\"']*|/private/tmp|/opt/homebrew|/System/Library|/mnt/\w+", (REPO / f).read_text(encoding="utf-8"))])}
    assert set(named) == {"rst/places.py"}
    assert (REPO / "website/preview.py").read_text().count("/Applications/") == 1  # Chrome, for pictures of the page; only on the Mac


def test_every_folder_can_be_set(monkeypatch):
    for name in [*places.MAC, *places.WITHIN]:
        monkeypatch.setenv(name, f"/x/{name}")
        assert places.folder(name) == pathlib.Path(f"/x/{name}")
        monkeypatch.delenv(name)
    monkeypatch.setenv("RST_DATA", "/x/data")
    assert places.folder("RST_TMP") == pathlib.Path("/x/data/tmp") and places.folder("RST_OUT") == pathlib.Path("/x/data/out")
    monkeypatch.setattr(sys, "platform", "linux")
    assert str(places.folder("RST_HELD")) == "/RST_HELD is not set"  # and not a folder that another computer has


def test_nothing_is_written_in_a_closed_folder(tmp_path, monkeypatch):
    shut, free = tmp_path / "backup", tmp_path / "work"
    (shut / "raw/aa").mkdir(parents=True), free.mkdir()
    (free / "raw").symlink_to(shut / "raw")
    monkeypatch.setattr(places, "CLOSED", [{"folder": str(shut), "why": "it is the backup"}])
    con = release.connect()
    for write in (lambda p: safely.data(p, b"x"), lambda p: safely.copy(__file__, p), lambda p: safely.table(con, "select 1 as a", p, "format parquet")):
        for p in (shut / "raw/aa/f", free / "raw/aa/f"):  # through a link too
            with pytest.raises(SystemExit, match="it is the backup"):
                write(p)
        write(free / "f")
    assert list((shut / "raw/aa").iterdir()) == []
    (tmp_path / "backup-2").mkdir()
    safely.data(tmp_path / "backup-2/f", b"x")  # another folder whose name begins alike


def test_the_step_itself_stops_before_it_makes_a_folder(tmp_path):
    env = os.environ | {"RST_DATA": "/mnt/share/x", "RST_TMP": str(tmp_path)}
    go = lambda *a, **e: subprocess.run([sys.executable, "-m", "rst", *a], cwd=REPO, env=env | e, capture_output=True, text=True)
    assert "does not exist" in go("convert", "bj_ign_roads").stderr
    (tmp_path / "data").mkdir()
    said = go("convert", "bj_ign_roads", RST_DATA=str(tmp_path / "data")).stderr  # there is nothing to convert, but the note comes first
    assert "note: a trial. What counts is made on buildhost" in said


def test_the_place_that_counts(monkeypatch, tmp_path):
    w = places.writer()
    assert set(w) == {"counts", "closed"} and set(w["counts"]) == {"computer", "folder", "since"} and all(set(c) == {"folder", "why"} and c["folder"].startswith("/") for c in w["closed"])
    assert not any(places.inside(w["counts"]["folder"], c["folder"]) for c in w["closed"])
    monkeypatch.setattr(places, "writer", lambda: {"counts": {"computer": os.uname().nodename.split(".")[0].lower(), "folder": str(tmp_path)}})
    assert places.counts(tmp_path) and not places.counts(tmp_path / "other")
    monkeypatch.setattr(places, "writer", lambda: {"counts": {"computer": "another", "folder": str(tmp_path)}})
    assert not places.counts(tmp_path)


def test_a_computer_that_asks_nobody(monkeypatch):
    monkeypatch.setenv("RST_NO_REQUESTS", "1")
    with pytest.raises(hosts.Closed, match="RST_NO_REQUESTS"):
        hosts.turn("roads.test")


def test_notes_of_hosts_come_along_from_the_old_folder(monkeypatch, tmp_path):
    old, home = tmp_path / "old", tmp_path / "home"
    old.mkdir()
    (old / "https___roads.test.json").write_text('{"rest_until": 1}')
    monkeypatch.delenv("RST_HOSTS"), monkeypatch.setenv("HOME", str(home)), monkeypatch.setattr(hosts, "OLD", old)
    with hosts.turn("roads.test") as t:
        assert t.known == {"rest_until": 1}
        t.known["x"] = 2
    with hosts.turn("roads.test") as t:
        assert t.known == {"rest_until": 1, "x": 2}
    assert (old / "https___roads.test.json").read_text() == '{"rest_until": 1}'


def test_handover(tmp_path, capsys):
    def data(name, **files):
        for path, text in files.items():
            f = tmp_path / name / path.replace("__", "/")
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(text)
        handover.main(["list", str(tmp_path / name), str(tmp_path / f"{name}.csv")])
        return str(tmp_path / f"{name}.csv")
    start = dict(out__aa__t="1", out__bb__t="1", out__cc__t="1", raw__aa__s="1")
    s = data("start", **start, out__release_3__x="an edition")
    assert {r["path"]: r["sha256"] for r in csv.DictReader(open(s))} == {p.replace("__", "/"): hashlib.sha256(b"1").hexdigest() for p in start}
    here, there = data("here", **start), data("there", **start | dict(out__aa__t="2", out__dd__t="new"))
    handover.main(["compare", s, here, there, "--take", str(tmp_path / "take.txt")])
    assert (tmp_path / "take.txt").read_text() == "out/aa/t\nout/dd/t\n" and "2 take" in capsys.readouterr().out
    handover.main(["compare", s, there, there])
    assert "all files are the same" in capsys.readouterr().out
    (tmp_path / "take.txt").unlink()
    here = data("here", out__aa__t="3", out__bb__t="4")  # the other computer wrote too
    with pytest.raises(SystemExit, match="a person"):
        handover.main(["compare", s, here, there, "--take", str(tmp_path / "take.txt")])
    said = capsys.readouterr().out
    assert "CONFLICT: out/aa/t" in said and "changed here: out/bb/t" in said and not (tmp_path / "take.txt").exists()


def test_paths_of_linux_are_private_too():
    assert all(re.search(release.PRIVATE["local path"], t) for t in ("see /mnt/share/x", "/mnt/scratch/rst-work", "/home/me/x")) and not re.search(release.PRIVATE["local path"], "https://roads.test/a/mnt/data")
