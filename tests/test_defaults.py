"""The two tables of legal defaults keep to their vocabulary, codes and units."""
import csv, pathlib, subprocess, sys

HERE = pathlib.Path(__file__).resolve().parent.parent / "defaults"


def test_tables_pass_their_own_check():
    r = subprocess.run([sys.executable, HERE / "check.py", "--offline"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]


def test_a_cap_is_never_the_only_row_called_default():
    rows = list(csv.DictReader(open(HERE / "speed_limits.csv", encoding="utf-8")))
    assert all(r["limit"] or r["force"] in ("none", "not_set") or r["unit"] == "walking_pace" for r in rows)
    assert {r["division"] for r in rows if r["country"] == "US"} >= {"US-KY", "US-DC", "US-WY"}


def test_public_copy_leaves_out_sites_whose_terms_nobody_read(tmp_path):
    subprocess.run([sys.executable, HERE / "check.py", "--public", tmp_path], check=True, capture_output=True)
    closed = {r["host"] for r in csv.DictReader(open(HERE / "law_sites.csv", encoding="utf-8")) if r["reuse"] == "terms_not_read"}
    for name in ("speed_limits.csv", "other.csv"):
        everything, kept = (list(csv.DictReader(open(folder / name, encoding="utf-8"))) for folder in (HERE, tmp_path))
        assert closed and 0 < len(kept) < len(everything)
        assert not any(host in r["url"] for r in kept for host in closed)
