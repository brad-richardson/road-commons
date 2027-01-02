"""The question that publish-check asks about lines from OpenStreetMap, and the command that answers it."""
import pytest

from rst import osm_checks, provenance
from rst.convert import connect

ASK = osm_checks.problems  # before conftest.py takes it away
KEY = ("aa", "traffic", "XX")


@pytest.fixture
def ask(tmp_path):
    con, path, sheet = connect(), tmp_path / "traffic/XX.parquet", tmp_path / "osm_checks.csv"
    path.parent.mkdir()

    def table(places, extra="1"):
        con.execute(f"copy (select {extra} as extra, ST_GeomFromText(w) as geometry from (values {', '.join(f'({w!r})' for w in places)}) t(w)) to '{path}' (format parquet)")

    def run(known=None, **row):
        if row:
            n, h = osm_checks.lines_of(con, path)
            osm_checks.write({KEY: dict.fromkeys(osm_checks.FIELDS, "") | dict(zip(("source", "table", "area"), KEY)) | {"lines": n, "lines_hash": h, "finding": "no", "tested": 12} | row}, sheet)
        return ASK("aa", [path], con, sheet, {"leave_out": known or []})
    table(["LINESTRING(0 0, 1 1)", "LINESTRING(2 2, 3 3)"])
    return table, run


def test_a_table_with_lines_needs_a_row_and_points_do_not(ask):
    table, run = ask
    assert "were not held against OpenStreetMap's" in run()[0][0]
    table(["POINT(0 0)"])
    assert run() == ([], [])


def test_the_row_holds_for_its_lines_in_any_order_and_not_for_others(ask):
    table, run = ask
    assert run(finding="no") == ([], [])
    table(["LINESTRING(2 2, 3 3)", "LINESTRING(0 0, 1 1)"], extra="2")
    assert run() == ([], [])
    table(["LINESTRING(2 2, 3 3)", "LINESTRING(0 0, 1 1.0000001)"])
    assert "the lines are others" in run()[0][0]


def test_a_finding_needs_a_verdict_and_a_copy_stays_at_home(ask):
    _, run = ask
    assert "find out who took them" in run(finding="yes")[0][0]
    assert run(finding="yes", verdict="shared", reason="x") == ([], [])
    assert run(finding="yes", verdict="unclear", reason="6 rows") == ([], ["traffic/XX.parquet: some lines may be OpenStreetMap's, 6 rows"])
    copied = dict(finding="yes", verdict="from_osm", reason="x")
    assert "lines from OpenStreetMap" in run(**copied)[0][0]
    rule = {"source": "aa", "theme": "traffic", "area": "XX"}
    assert run([rule], **copied) == ([], []) and run([rule | {"rows": "true"}], **copied)[0]
    assert "too few lines" in run(finding="too few")[1][0]


def test_publish_check_asks(tmp_path, monkeypatch):
    monkeypatch.setattr(osm_checks, "problems", lambda source, files, con: ([f"asked about {source}"], []))
    assert "asked about aa" in provenance.publish_problems({"id": "aa", "tables": {"traffic": {}}, "areas": [], "fetch": {"url": "https://example.org"}}, None, [], tmp_path, tmp_path)[0]


def test_last_digits_of_another_processor_are_no_other_lines(ask, tmp_path):
    """Estonia on 2026-12-24: converted again on the other computer, the coordinates were 1e-14 degrees off, and publish-check wanted the lines compared again."""
    import random
    table, run = ask
    places = [[(24 + n / 500 + k / 9000, 58 + n / 700 + k / 7000) for k in range(5)] for n in range(300)]
    text = lambda lines: [f"LINESTRING({', '.join(f'{x!r} {y!r}' for x, y in line)})" for line in lines]
    table(text(places)), run(finding="no")
    con, path, sheet = connect(), tmp_path / "traffic/XX.parquet", tmp_path / "osm_checks.csv"
    row = osm_checks.read(sheet)[KEY]
    rng = random.Random(1)
    shaken = [[tuple(v + rng.choice((-1, 0, 1)) * 7e-15 for v in p) for p in line] for line in places]
    table(text(shaken))
    assert "the lines are others" in run()[0][0]  # nobody has written down the sums, so nothing says how far off they are
    table(text(places)), osm_checks.write_sums({(*KEY, row["lines_hash"]): osm_checks.sums_of(con, path), (*KEY, "of an older table"): "1"}, {KEY: row}, tmp_path / "osm_lines.csv")
    assert list(osm_checks.sums(tmp_path / "osm_lines.csv")) == [(*KEY, row["lines_hash"])]
    table(text(shaken[::-1]))
    assert osm_checks.lines_of(con, path)[1] != row["lines_hash"] and run() == ([], [f"traffic/XX.parquet: the lines differ in the last digits from those held against OpenStreetMap's on {row['checked_on']}"])

    def moved(*steps):
        lines = [list(line) for line in shaken]
        for n, k, dx, dy in steps:
            lines[n][k] = (lines[n][k][0] + dx, lines[n][k][1] + dy)
        return lines
    for what, lines in {"one point by 1 cm": moved((7, 2, 1e-7, 0)), "the same to the north": moved((7, 2, 0, -1e-7)), "two points in opposite directions": moved((7, 2, 1e-5, 0), (240, 2, -1e-5, 0)),
                        "all lines by a tenth of a millimeter": [[(x + 1e-9, y) for x, y in line] for line in shaken], "a point more": [shaken[0] + [(24.5, 58.5)], *shaken[1:]], "a line less": shaken[1:],
                        "two lines with their ends exchanged": [[*shaken[0][:-1], shaken[1][-1]], [*shaken[1][:-1], shaken[0][-1]], *shaken[2:]]}.items():
        table(text(lines))
        assert "the lines are others" in run()[0][0], what


def test_the_command_writes_the_sums_of_tables_that_have_the_lines_of_their_row(tmp_path, monkeypatch):
    pytest.importorskip("numba")
    import importlib.util
    spec = importlib.util.spec_from_file_location("osm_check", osm_checks.FILE.parent.parent / "coverage_map/osm_check.py")
    command = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(command)
    con, rows = connect(), {}
    monkeypatch.setattr(command.oc, "OUT", tmp_path), monkeypatch.setattr(osm_checks, "FILE", tmp_path / "osm_checks.csv"), monkeypatch.setattr(osm_checks, "SUMS", tmp_path / "osm_lines.csv")
    for i in ("aa", "bb", "gone"):
        path = tmp_path / i / "traffic/XX.parquet"
        path.parent.mkdir(parents=True)
        con.execute(f"copy (select ST_GeomFromText('LINESTRING(0 0, 1 1)') as geometry) to '{path}' (format parquet)")
        n, h = osm_checks.lines_of(con, path)
        rows[i, "traffic", "XX"] = dict.fromkeys(osm_checks.FIELDS, "") | {"source": i, "table": "traffic", "area": "XX", "lines": n, "lines_hash": h if i != "bb" else "1"}
    path.unlink(), osm_checks.write(rows)
    assert command.add_sums() == 1 and [k[0] for k in osm_checks.sums()] == ["aa"]  # bb has other lines than those that were compared, so nothing is said about them
    assert command.add_sums({}) == 1
