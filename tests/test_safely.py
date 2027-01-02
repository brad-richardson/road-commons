"""A disk that gives back other bytes than were written, as the exFAT disk did on 2026-12-23: a foreign block of 1 MiB in a finished table, and no error. Here the damage is done after the file was flushed and before it is read back."""
import csv, hashlib, json, pathlib, random, re, subprocess

import duckdb, pytest

from rst import convert, fetch, publish_r2, release, safely, verify_raw
from tests.test_provenance import REPO, con, done  # noqa: F401  (fixtures)
from tests.test_release import released, three  # noqa: F401  (fixtures)

MIB = 1 << 20
NUMBERS = ("aadt", "length_m", "n1", "n2")
OPTIONS = "format parquet, compression zstd, row_group_size 50000"


def rows(seed, n=300_000):
    """Made-up traffic counts: text, a list, JSON, a line, and four columns of numbers that no text search and no look at the shapes ever reads."""
    return f"""select i::varchar as record_id, 'Road ' || (hash(i, {seed}) % 90000) as name, (hash(i, {seed}, 1) % 90000)::int as aadt, (hash(i, {seed}, 2) % 5000000) / 1000 as length_m,
        hash(i, {seed}, 3) / 1.8e19 as n1, hash(i, {seed}, 4) / 1.8e19 as n2, ['a', 'b'] as flags, json_object('hv', hash(i, {seed}, 5) % 100) as extra,
        ST_SetCRS(ST_MakeLine(ST_Point(5 + (hash(i, {seed}, 6) % 1000000) / 1e6, 52), ST_Point(5, 52 + (hash(i, {seed}, 7) % 1000000) / 1e6)), 'EPSG:4326') as geometry from range({n}) t(i)"""


@pytest.fixture(scope="module")
def tables(tmp_path_factory):
    """(connection, bytes of a table, bytes of another one, places of 1 MiB that lie wholly in columns of numbers)"""
    folder, con = tmp_path_factory.mktemp("tables"), convert.connect()  # noqa: F811
    for name, seed in (("a", 1), ("b", 2)):
        safely.table(con, rows(seed), folder / f"{name}.parquet", OPTIONS)
    a = (folder / "a.parquet").read_bytes()
    chunks = con.execute(f"""select path_in_schema, least(coalesce(dictionary_page_offset, data_page_offset), data_page_offset) as first, first + total_compressed_size
        from parquet_metadata('{folder}/a.parquet') order by first""").fetchall()
    spots = [at for _, at, _ in chunks if at + MIB < len(a) and {p for p, x, y in chunks if x < at + MIB and y > at} <= set(NUMBERS)]
    return con, a, (folder / "b.parquet").read_bytes(), spots


@pytest.fixture
def disk(monkeypatch):
    """disk(change): from now on change(bytes) is what the disk keeps of each file ending in .part."""
    honest = safely.flush
    def bad(change):
        def flush(path):
            honest(path)
            if pathlib.Path(path).name.endswith(".part"):
                pathlib.Path(path).write_bytes(change(pathlib.Path(path).read_bytes()))
                honest(path)
        monkeypatch.setattr(safely, "flush", flush)
    return bad


def test_a_table_gets_its_name_after_it_was_read_back(tmp_path, tables):
    con, *_ = tables  # noqa: F811
    found = safely.table(con, rows(3, 1000), tmp_path / "t.parquet", OPTIONS)
    assert found == {"rows": 1000, "bytes": (tmp_path / "t.parquet").stat().st_size, "sha256": hashlib.sha256((tmp_path / "t.parquet").read_bytes()).hexdigest()}
    assert [p.name for p in tmp_path.iterdir()] == ["t.parquet"]
    assert safely.table(con, "select 1 as a where false", tmp_path / "none.parquet", OPTIONS)["rows"] == 0
    assert safely.table(con, "select random() as a from range(1000)", tmp_path / "once.parquet", OPTIONS, once=True)["rows"] == 1000


@pytest.mark.parametrize("kind", ["foreign", "zeros", "noise"])
@pytest.mark.parametrize("where", ["anywhere", "in numbers"])
def test_a_foreign_block_never_gets_the_name(tmp_path, tables, disk, kind, where):
    con, a, b, spots = tables  # noqa: F811
    dst, draw = tmp_path / "t.parquet", random.Random(f"{kind} {where}")
    dst.write_bytes(b"the old one")
    assert len(spots) >= 3 and len(a) > 5 * MIB
    for i in range(6):
        at = draw.randrange(0, len(a) - MIB) if where == "anywhere" else spots[i % len(spots)]
        block = {"foreign": b[(o := draw.randrange(0, len(b) - MIB)):o + MIB], "zeros": bytes(MIB), "noise": draw.randbytes(MIB)}[kind]
        disk(lambda whole: whole[:at] + block + whole[at + MIB:])
        with pytest.raises(safely.Damaged, match="not put in place"):
            safely.table(con, rows(1), dst, OPTIONS)
        assert dst.read_bytes() == b"the old one" and (tmp_path / "t.parquet.part").exists()
        (tmp_path / "x.parquet").write_bytes(a[:at] + block + a[at + MIB:])
        assert safely.read_in_full(con, tmp_path / "x.parquet")["error"]  # so does the reading in full that `release check` does


@pytest.mark.parametrize("change, said", [("* replace (if(record_id = '7', aadt + 1, aadt) as aadt)", "other values in aadt"), ("* replace (if(record_id = '7', null, flags) as flags)", "other values in flags"),
                                          ("* replace (case record_id when '7' then '8' when '8' then '7' else record_id end as record_id)", "none of the columns alone"), ("* exclude (n2)", "the columns differ")])
def test_a_table_that_can_be_read_but_says_something_else(tmp_path, tables, disk, change, said):
    con, *_ = tables  # noqa: F811
    con.execute(f"copy (select {change} from ({rows(3, 1000)})) to '{tmp_path}/other.parquet' ({OPTIONS})")
    disk(lambda whole: (tmp_path / "other.parquet").read_bytes())
    with pytest.raises(safely.Damaged, match=said):
        safely.table(con, rows(3, 1000), tmp_path / "t.parquet", OPTIONS)
    with pytest.raises(safely.Damaged, match=said):  # with the sums that the caller has already, as in the build of a release
        cols = safely.columns(con, rows(3, 1000))
        safely.table(con, rows(3, 1000), tmp_path / "t.parquet", OPTIONS, meant=(cols, safely.summed(con, rows(3, 1000), cols)))
    con.execute(f"copy (select * replace (aadt::hugeint as aadt) from ({rows(3, 1000)})) to '{tmp_path}/other.parquet' ({OPTIONS})")
    with pytest.raises(safely.Damaged, match="the columns differ.*'aadt', 'DOUBLE'"):
        safely.table(con, rows(3, 1000), tmp_path / "t.parquet", OPTIONS, meant=(cols, safely.summed(con, rows(3, 1000), cols)))
    assert not (tmp_path / "t.parquet").exists()


def test_plain_files_are_read_back_too(tmp_path, disk):
    f = tmp_path / "state.json"
    safely.data(f, b"right")
    safely.copy(f, tmp_path / "copy")
    disk(lambda whole: whole[:-1] + b"?")
    for write in (lambda: safely.data(f, b"other"), lambda: safely.copy(f, tmp_path / "copy")):
        with pytest.raises(safely.Damaged, match="other bytes"):
            write()
    assert f.read_bytes() == (tmp_path / "copy").read_bytes() == b"right"


def test_a_file_is_read_from_the_disk(tmp_path):
    f = tmp_path / "f"
    f.write_bytes(random.randbytes(4 * MIB))
    safely.flush(f)
    if not safely.MAC:
        pytest.skip("whether Linux drops a file from memory depends on the file system")
    assert safely.forget(f) == 0.0


def test_a_download_has_the_hash_of_what_came(tmp_path, disk):
    """Also when it is the disk that is wrong: then nothing is written down, and verify-raw finds what is damaged later."""
    source, raw = tmp_path / "at_the_publisher.csv", tmp_path / "raw"
    source.write_bytes(body := random.randbytes(3 * MIB))
    cfg = {"areas": {"XX": 1}, "fetch": {"method": "file", "by_hand": "https://roads.test/", "files": {"a.csv": source.as_uri()}}}
    good = safely.flush
    disk(lambda whole: whole[:MIB] + bytes(MIB) + whole[2 * MIB:] if len(whole) > MIB else whole)
    with pytest.raises(safely.Damaged):
        fetch.file_area(cfg, raw / "aa", "XX")
    assert not (raw / "aa/XX/a.csv").exists() and not (raw / "aa/XX/state.json").exists()
    safely.flush = good
    record = fetch.file_area(cfg, raw / "aa", "XX")["files"]["a.csv"]
    assert record["sha256"] == hashlib.sha256(body).hexdigest() and record["bytes"] == len(body)
    assert verify_raw.verify(raw)


def test_verify_raw(tmp_path, tables, capsys):
    con, a, *_ = tables  # noqa: F811
    raw, sha = tmp_path / "raw", lambda b: hashlib.sha256(b).hexdigest()
    def folder(name, state, **files):
        d = raw / name
        d.mkdir(parents=True)
        (d / ("evidence.json" if isinstance(state, list) else "state.json")).write_text(json.dumps(state))
        for n, b in files.items():
            (d / n.replace("__", ".")).write_bytes(b)
        return d
    one = folder("aa/XX", {"files": {"a.csv": {"sha256": sha(b"a")}, "b.csv": {"sha256": sha(b"b")}}}, a__csv=b"a", b__csv=b"b", stray__txt=b"?", state__json__part=b"")
    folder("aa/licence", [{"file": "terms.html", "sha256": sha(b"t")}], terms__html=b"t")
    lines = f"{sha(b'1')}  p00001.csv.gz\n{sha(b'2')}  p00002.csv.gz\n"
    pages = folder("bb/XX", {"pages": 2, "sha256": sha(lines.encode())}, p00001__csv__gz=b"1", p00002__csv__gz=b"2")  # an old fetch, with one hash for all pages
    folder("bb/YY", {"pages": 1, "page_sha256": [sha(b"1")]}, p00001__csv__gz=b"1")
    held = folder("cc/XX", {"files": {"x: 3 files": {"sha256": "0"}}, "read_by": {"tables": {"whole.parquet": {"sha256": sha(a)}, "part.parquet": {"sha256": "of the whole"}}}}, whole__parquet=a, part__parquet=a)
    assert verify_raw.verify(raw, out=tmp_path / "list.csv")
    assert "3 sources, 1 no hash, 2 not written down, 7 ok" in capsys.readouterr().out
    assert {(r["source"], r["area"], r["name"]): r["result"] for r in csv.DictReader((tmp_path / "list.csv").open())}["cc", "XX", "part.parquet"] == "no hash; decoded in full"
    (one / "b.csv").write_bytes(b"c"), (one / "a.csv").unlink(), (pages / "p00002.csv.gz").write_bytes(b"3"), (held / "part.parquet").write_bytes(a[:MIB] + bytes(MIB) + a[2 * MIB:])
    assert not verify_raw.verify(raw)
    out = capsys.readouterr().out
    assert re.findall(r"^(\w+).*/raw/(\S+)$", out, re.M) == [("MISSING", "aa/XX/a.csv"), ("DAMAGED", "aa/XX/b.csv"), ("DAMAGED", "bb/XX/p00001.csv.gz"), ("DAMAGED", "bb/XX/p00002.csv.gz"), ("DAMAGED", "cc/XX/part.parquet")]
    assert verify_raw.verify(raw, "aa", ["licence"])
    (raw / "aa/licence/readings.jsonl").write_text(json.dumps({"file": "older.html", "sha256": sha(b"o")}) + "\n" + json.dumps({"error": "HTTP 404"}) + "\n")
    assert not verify_raw.verify(raw, "aa", ["licence"])  # an older copy counts too


def test_the_check_decodes_and_the_upload_asks_for_it(three, monkeypatch, capsys):
    """A table whose damage the index does not know, as if its hash had been worked out from the damaged file: only decoding finds it."""
    rel, repo, data, _ = three
    home, listed = rel / "2026-12", rel / "2026-12.files.csv"
    monkeypatch.setattr(release, "stray", lambda *a: None)
    release.build(rel, "2026-12", repo, data, report="https://roads.test/report")
    good = {n: f for n, _, f in release.check(home, land="none here")}
    assert good["every column of every table is decoded in full"] == [] and "rows" in capsys.readouterr().out
    of = {r["key"]: r["decoded_in_full"] for r in csv.DictReader(listed.open())}
    assert all(bool(re.fullmatch(r"\d{4}-\d\d-\d\d", day)) == k.endswith(".parquet") for k, day in of.items()) and "latest/index.parquet" in of
    yes = rel / "yes.csv"
    yes.write_text("source,take,reason\naa,yes,\nbb,yes,\ncc,yes,\n")
    publish_r2.plan(rel, "2026-12", yes)
    text = listed.read_text()
    listed.write_text("key,bytes,sha256\n" + "".join(",".join(r.split(",")[:3]) + "\n" for r in text.splitlines()[1:]))  # a list from before 2026-12-23
    with pytest.raises(SystemExit, match="does not say of 5 tables that they were decoded in full"):
        publish_r2.plan(rel, "2026-12", yes)
    listed.write_text(text)
    table = next(home.rglob("aa/speed_limits.parquet"))
    at, n = duckdb.connect(config={"geometry_minimum_shredding_size": -1}).execute(f"select data_page_offset, total_compressed_size from parquet_metadata('{table}') where path_in_schema = 'length_m'").fetchone()
    body, before = table.read_bytes(), release.provenance.sha256(table)
    table.write_bytes(body[:at] + bytes(n) + body[at + n:])
    for f in (home / "index.csv", rel / "latest/index.csv"):
        f.write_text(f.read_text().replace(before, release.provenance.sha256(table)))
    bad = {n: f for n, _, f in release.check(home, land="none here") if f}
    assert list(bad) == ["every column of every table is decoded in full", "the rest of the checks"] and "aa/speed_limits.parquet" in bad["every column of every table is decoded in full"][0]
    assert not listed.exists() and "every column" in (rel / "2026-12.checks.csv").read_text()


MAC = """/dev/disk3s5 on /System/Volumes/Data (apfs, local, journaled)
/dev/disk6s1 on /Volumes/Closed SSD (exfat, local, nodev, nosuid, noowners, noatime, fskit)
/dev/disk3s1 on / (apfs, sealed, local)"""
LINUX = """/dev/sda1 on / type ext4 (rw,relatime)
/dev/sdb1 on /mnt/data (old) type exfat (rw,uid=1000)"""


def test_a_warning_on_exfat(monkeypatch, capsys):
    assert safely.of_mounts(MAC, "/Volumes/Closed SSD/road-data-build") == ("exfat", "/Volumes/Closed SSD") and safely.of_mounts(MAC, "/Volumes/Closed SSDs") == ("apfs", "/")
    assert safely.of_mounts(LINUX, "/mnt/data (old)/x") == ("exfat", "/mnt/data (old)") and safely.of_mounts(LINUX, "/home") == ("ext4", "/") and safely.of_mounts("", "/x") == (None, None)
    monkeypatch.setattr(safely, "file_system", lambda p: ("exfat", "/Volumes/X") if "X" in str(p) else ("apfs", "/"))
    assert safely.warn("/data", "/tmp") == [] and capsys.readouterr().err == ""
    assert len(safely.warn("/X/data", "/tmp")) == 1 and len(safely.warn("/X/data", "/X/tmp")) == 2 and "RST_TMP" in capsys.readouterr().err


def test_nobody_else_writes_tables():
    """In rst/, map/ and website/ every Parquet file goes through safely.table."""
    files = subprocess.run(["git", "-C", str(REPO), "ls-files", "rst/*.py", "map/*.py", "website/*.py"], capture_output=True, text=True, check=True).stdout.split()
    own = {f: n for f in files if (n := len(re.findall(r"copy \(|\bcopy \w+ to '|write_table|ParquetWriter|write_parquet|to_parquet", (REPO / f).read_text(encoding="utf-8"))))}
    assert own == {"rst/safely.py": 1, "rst/release.py": 1, "map/land.py": 1, "map/tiles.py": 1}  # a copy of the index in a temp folder, for trying the queries of the papers; the map's lines for tippecanoe, which are no Parquet


def test_the_name_of_a_folder_is_no_column(tmp_path):
    (tmp_path / "type=a").mkdir()
    assert safely.table(convert.connect(), "select 1 as x", tmp_path / "type=a/t.parquet", "format parquet")["rows"] == 1
