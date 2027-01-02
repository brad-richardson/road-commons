"""What the rules would delete from the public bucket: invented months of editions, no bucket and no file of ours."""
import csv, datetime as dt, pathlib

import pytest

from rst import old_editions as oe
from rst.old_editions import judged

D = dt.date.fromisoformat
TABLE, PAPER = "open/europe/xx/countrywide/aa/speed_limits.parquet", "open/europe/xx/countrywide/aa/LICENSE.txt"


def weekly(first, n):
    return {f"{d}.0": d for d in (D(first) + dt.timedelta(days=7 * i) for i in range(n))}


def states(since, today):
    return {n: s for n, (s, _) in judged(since, D(today)).items()}


def test_a_half_year_of_weekly_editions():
    since = weekly("2027-01-04", 26)  # to 2027-06-28
    found = states(since, "2027-06-30")
    assert [n for n, s in found.items() if s == "whole"] == ["2027-05-31.0", "2027-06-07.0", "2027-06-14.0", "2027-06-21.0", "2027-06-28.0"]  # 30 days, to the day
    assert [n for n, s in found.items() if s == "tables"] == ["2027-01-25.0", "2027-02-22.0", "2027-03-29.0", "2027-04-26.0"]
    assert states(since, "2027-07-01")["2027-05-31.0"] == "tables"  # 31 days, and the last one of May
    why = {n: w for n, (_, w) in judged(since, D("2027-06-30")).items()}
    assert why["2027-05-31.0"] == "30 days online, up to 30; the last one of 2027-05, for a year, until 2028-05-31"
    assert why["2027-01-18.0"].endswith("and 2027-01-25.0 is the last one of its month")
    assert states(since, "2028-01-25")["2027-01-25.0"] == "tables" and states(since, "2028-01-26")["2027-01-25.0"] == "records"


def test_quiet_months_take_nothing_from_the_newest_two():
    since = weekly("2027-01-04", 3)
    assert states(since, "2029-01-01") == {"2027-01-04.0": "records", "2027-01-11.0": "whole", "2027-01-18.0": "whole"}
    assert states({"2027-01-04.0": D("2027-01-04")}, "2029-01-01") == {"2027-01-04.0": "whole"}


def test_two_on_a_day_and_the_last_of_a_month_among_the_newest():
    since = {"2027-01-11.0": D("2027-01-11"), "2027-01-31.0": D("2027-01-31"), "2027-01-31.1": D("2027-01-31"), "2027-03-01.0": D("2027-03-01")}
    found = judged(since, D("2027-03-15"))
    assert [s for s, _ in found.values()] == ["records", "records", "whole", "whole"]  # .1 is the last one of January, .0 of the same day is not
    assert found["2027-01-31.1"][1] == "one of the newest two; the last one of 2027-01, for a year, until 2028-01-31"
    since["2027-03-08.0"] = D("2027-03-08")
    assert judged(since, D("2027-03-15"))["2027-01-31.1"][0] == "tables"
    assert judged({"2028-02-29.0": D("2028-02-29"), "2028-03-01.0": D("2028-03-01"), "2028-03-02.0": D("2028-03-02")}, D("2029-03-01"))["2028-02-29.0"][0] == "tables"


def test_an_edition_counts_from_the_day_it_came_online():
    """Named by the day of its build, and sent ten days later."""
    since = {"2027-01-04.0": D("2027-01-14"), "2027-01-20.0": D("2027-01-20"), "2027-01-21.0": D("2027-01-21")}
    assert states(since, "2027-02-13")["2027-01-04.0"] == "whole" and states(since, "2027-02-14")["2027-01-04.0"] == "records"


class Bucket:
    """Editions with one table each, or with an index that names tables of older ones, in a listing and as folders."""

    def __init__(self, home):
        self.home, self.there = home, {}
        (home / "docs").mkdir()
        self.site("map/coverage-0000000000aa.pmtiles")

    def site(self, *keys):
        (self.home / "docs/index.html").write_text("".join(f'<a href="https://data.roads.test/{k}">x</a>' for k in keys))

    def edition(self, name, day, tables=None, withdrawn=()):
        """tables: {path in the index: SHA-256}; its own one if not given"""
        tables = tables or {f"{name}/{TABLE}": f"of {name}"}
        (self.home / name).mkdir()
        with open(self.home / name / "index.csv", "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(("path", "sha256")), w.writerows(tables.items())
        if withdrawn:
            (self.home / name / "withdrawn.csv").write_text("path,withdrawn_on,reason\n" + "".join(f"{p},2027-01-01,x\n" for p in withdrawn))
        for k in ("README.md", "index.parquet", "row_changes.parquet", "combined.json", "type=speed_limits/00.parquet", PAPER, *(p.removeprefix(name + "/") for p in tables if p.startswith(name))):
            self.there[f"{name}/{k}"] = (100, day)
        self.there[f"{name}/index.csv"] = ((self.home / name / "index.csv").stat().st_size, day)

    def run(self, today, *more):
        with open(self.home / "listing.csv", "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(("key", "bytes", "modified", "etag")), w.writerows((k, n, f"{day}T10:00:00+00:00", "x") for k, (n, day) in self.there.items())
        oe.main([str(self.home / "listing.csv"), "--editions", str(self.home), "--site", str(self.home / "docs"), "--today", today, "--out", str(self.home / "go.csv"), *more])
        return {r["key"]: r["why"] for r in csv.DictReader((self.home / "go.csv").open())}


@pytest.fixture
def made(tmp_path):
    return Bucket(tmp_path)


def test_what_goes_of_an_edition(made, capsys):
    for day in ("2027-01-04", "2027-01-25", "2027-03-01", "2027-03-08"):
        made.edition(f"{day}.0", day)
    before = {p: p.read_bytes() for p in made.home.rglob("*") if p.is_file()}
    made.there["latest/index.csv"] = (1, "2027-03-08")
    go = made.run("2027-03-15")
    assert {k for k in go if k.startswith("2027-01-04.0/")} == {f"2027-01-04.0/{x}" for x in (TABLE, "type=speed_limits/00.parquet", "row_changes.parquet")}  # its records stay
    assert {k for k in go if k.startswith("2027-01-25.0/")} == {"2027-01-25.0/type=speed_limits/00.parquet"} and len(go) == 4
    out = capsys.readouterr().out
    assert "STAYS WITHOUT COMBINED TABLES 2027-01-25.0" in out and "GOES, but its records" in out and "4 files, 0.00 GB would go" in out and "Nothing was deleted" in out
    assert all(p.read_bytes() == b for p, b in before.items())


def test_files_that_an_older_index_points_to_stay(made, capsys):
    """Up to 2026-12-25.0 an index names tables in older folders. Those stay, with their papers, as long as that edition does."""
    first, last = "2026-12", "2026-12-25.0"
    made.edition(first, "2026-12-22", {f"{first}/{TABLE}": "a", f"{first}/{TABLE.replace('/aa/', '/bb/')}": "b"})
    made.edition(last, "2026-12-25", {f"{first}/{TABLE}": "a", f"{last}/{TABLE.replace('/aa/', '/bb/')}": "b2"})
    for day in ("2027-01-04", "2027-01-11", "2027-01-18"):
        made.edition(f"{day}.0", day)
    go = made.run("2027-02-20")  # 2026-12 is over, and 2026-12-25.0 is the last one of its month
    assert f"{first}/{TABLE}" not in go and go[f"{first}/{TABLE.replace('/aa/', '/bb/')}"].endswith(f"and {last} is the last one of its month")
    assert f"tables of it stay for {last}" in capsys.readouterr().out
    assert f"{first}/{TABLE}" in made.run("2027-12-26")  # its year is over
    made.site("map/coverage-0000000000aa.pmtiles", f"{first}/{TABLE}")  # the site was not changed for a year
    assert f"{first}/{TABLE}" not in made.run("2027-12-26")


def test_tiles(made):
    for n, day in (("aa", "2027-01-01"), ("bb", "2027-01-02"), ("cc", "2027-02-20"), ("dd", "2027-02-21"), ("ee", "2027-04-01"), ("ff", "2027-04-02")):
        made.there[f"map/coverage-0000000000{n}.pmtiles"] = (7, day)
    made.edition("2027-01-04.0", "2027-01-04")
    tiles = lambda today: {k[-10:-8] for k in made.run(today)}
    assert tiles("2027-03-22") == {"bb"}  # aa is on the site; cc is 30 days old
    assert tiles("2027-05-30") == {"bb", "cc", "dd"} and tiles("2029-01-01") == {"bb", "cc", "dd"}


def test_road_tiles_stay_as_long_as_a_list_that_stays_names_them(made):
    """Found on 2027-01-01: the site names the list of road tiles and not its files, so the files of the site online were on their way to the list of what goes."""
    import json
    def a_list(name, day, *files):
        (made.home / "lists").mkdir(exist_ok=True)
        (made.home / f"lists/streets-{name}.json").write_text(json.dumps({"files": [{"name": f} for f in files[:-1]], "ground": {"files": [{"name": files[-1]}]}}))
        made.there[f"map/streets-{name}.json"] = (5, day)
        for f in files:
            made.there.setdefault(f"map/{f}", (9, day))
    a_list("aa", "2027-01-01", "roads-a1.pmtiles", "roads-shared.pmtiles", "ground-a.pmtiles")
    a_list("bb", "2027-01-02", "roads-b1.pmtiles", "roads-shared.pmtiles", "ground-b.pmtiles")
    a_list("cc", "2027-01-03", "roads-c1.pmtiles", "ground-c.pmtiles")
    made.there["map/roads-orphan.pmtiles"] = (9, "2027-01-01")
    made.edition("2027-01-04.0", "2027-01-04")
    made.site("map/coverage-0000000000aa.pmtiles", "map/streets-aa.json")
    with pytest.raises(SystemExit, match="map/streets-aa.json, map/streets-bb.json, map/streets-cc.json is in the bucket and not here"):
        made.run("2027-06-01")
    lists = ("--lists", str(made.home / "lists"))
    assert made.run("2027-01-20", *lists) == {}  # all of it younger than 30 days
    assert set(made.run("2027-06-01", *lists)) == {"map/roads-orphan.pmtiles"}  # aa is online, bb and cc are the newest two
    a_list("dd", "2027-05-01", "roads-d1.pmtiles", "ground-d.pmtiles")
    assert set(made.run("2027-06-01", *lists)) == {"map/roads-orphan.pmtiles", "map/streets-bb.json", "map/roads-b1.pmtiles", "map/ground-b.pmtiles"}  # the file that aa shares stays


def test_a_withdrawn_file_goes_at_once_with_its_copies(made, capsys):
    a, b = f"2027-01-04.0/{TABLE}", f"2027-01-11.0/{TABLE}"
    made.edition("2027-01-04.0", "2027-01-04", {a: "bad"}), made.edition("2027-01-11.0", "2027-01-11", {b: "bad"}), made.edition("2027-01-18.0", "2027-01-18", withdrawn=[a])
    assert made.run("2027-01-18") == {a: "withdrawn: at once", b: "withdrawn: at once"}  # also from an edition that stays whole
    assert capsys.readouterr().out.count("GOES AT ONCE") == 2


def test_no_list_when_something_is_not_known(made, capsys):
    for day in ("2027-01-04", "2027-01-11"):
        made.edition(f"{day}.0", day)
    made.there |= {"2027-01-18.0/README.md": (5, "2027-01-18"), "notes.txt": (5, "2020-01-01")}
    assert made.run("2027-01-20") == {} and "NOT KNOWN, so it stays; look at it: 2 files, 0.00 GB, in 2027-01-18.0, notes.txt" in capsys.readouterr().out  # an upload that was cut off
    made.site("nothing")
    with pytest.raises(SystemExit, match="is not the site. No list"):
        made.run("2027-01-20")
    made.site("map/coverage-0000000000aa.pmtiles")
    index = made.home / "2027-01-11.0/index.csv"
    index.write_text(index.read_text() + " ")
    with pytest.raises(SystemExit, match="is not the one in the bucket. No list"):
        made.run("2027-01-20")
    index.unlink()
    with pytest.raises(SystemExit, match="the index of 2027-01-11.0 is not here"):
        made.run("2027-01-20")


def test_there_is_no_code_that_deletes():
    text = pathlib.Path(oe.__file__).read_text() + pathlib.Path(oe.__file__).with_name("bucket.py").read_text()
    assert not [w for w in ("delete-object", "s3\", \"rm", "unlink", "rmtree", "os.remove") if w in text] and "subprocess" not in pathlib.Path(oe.__file__).read_text()
