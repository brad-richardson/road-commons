"""The map: a hold or an unfinished conversion never gets in, and snapping keeps short roads."""
import gzip, importlib.util, json, pathlib, sys
import pytest

MAP = pathlib.Path(__file__).resolve().parent.parent / "map"


def load(name):
    pytest.importorskip("duckdb"); sys.path.insert(0, str(MAP))
    spec = importlib.util.spec_from_file_location(f"map_{name}", MAP / f"{name}.py"); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


def test_what_stays_out(tmp_path, monkeypatch):
    lines = load("lines"); (tmp_path / "pipelines").mkdir()
    for m, name, folder in ((lines, "DATA", tmp_path / "out"), (lines, "ROOT", tmp_path), (lines.coverage, "ROOT", tmp_path)): monkeypatch.setattr(m, name, folder)
    blocks = {"ok": {"redistribute": "yes"}, "held": {"redistribute": "yes", "hold": "indemnity"}, "sa": {"redistribute": "share_alike"}, "no": {"redistribute": "no"}}
    for name, block in (blocks | {"by_hand": blocks["ok"], "new": blocks["ok"]}).items():
        (tmp_path / "out" / name).mkdir(parents=True); (tmp_path / "out" / name / "source.json").write_text(json.dumps({"licence_block": block}))
        if name != "new": (tmp_path / "pipelines" / f"{name}.yaml").write_text("# Notes\nid: x\n# PREPARED further down says nothing\n")
    (tmp_path / "out" / "unfinished").mkdir()
    assert lines.why_not("ok", {"ok": {}}) is None and lines.why_not("new", {})      # a source nobody has catalogued stays out
    assert all(lines.why_not(n, {n: {}}) for n in ("held", "sa", "no", "unfinished"))
    assert lines.why_not("ok", {"ok": {"license": {"redistribute": "yes", "hold": "found later"}}})      # the catalogue may know more than the output
    (tmp_path / "pipelines" / "by_hand.yaml").write_text("# PREPARED for a download by hand\nid: x\n")
    assert "PREPARED" in lines.why_not("by_hand", {"by_hand": {}}) and lines.waiting() == ["by_hand"]      # as COVERAGE.md counts them


def test_blank_countries_are_named_with_the_reason(monkeypatch):
    if not (pathlib.Path(__file__).resolve().parent.parent / "areas/agencies.py").exists():
        pytest.skip("the notes by agency are not in this copy")
    for m in ("shapely", "shapefile", "pyproj", "matplotlib", "PIL"): pytest.importorskip(m)
    pictures = load("pictures"); monkeypatch.setattr(pictures.coverage, "converted", lambda s: s != "by_hand")
    row = lambda country, source, km=5000, state="open": {"country": country, "theme": "volumes", "class": "official", "source": source, "km": str(km), "state": state}
    names, out = {c: c * 2 for c in "ABCDEF"}, {"volumes/table": "has no geometry", "volumes/spots": "has points"}
    led = [row("A", "table"), row("B", "spots", 9000), row("C", "by_hand"), row("D", "drawn"), row("D", "table"), row("E", "table", 900), row("F", "table", state="later")]
    assert pictures.blanks(led, names, out) == "Blank despite open data: BB and AA (no lines in the files), CC (waiting for a download by hand)."
    assert pictures.blanks([row("D", "drawn")], names, out) == ""


def test_snap_keeps_each_stroke_once_and_short_roads_as_dots():
    shapely, np = pytest.importorskip("shapely"), pytest.importorskip("numpy"); grid = load("grid")
    g = shapely.from_wkt(["LINESTRING (0 0, 5 0)", "LINESTRING (5 0, 0 0)", "LINESTRING (9 9, 9.1 9.1)"])
    assert grid.snap(g, np.array([1, 1, 2]), lambda x, y: (x, y)).tolist() == [[1, 0, 0, 5, 0], [2, 9, 9, 9, 9]]


def test_grey_is_what_does_not_count():
    pytest.importorskip("shapely"); np, grid = pytest.importorskip("numpy"), load("grid"); kind, cls = np.arange(1, 7), np.full(6, 2)
    assert grid.layers("limits", kind, cls).tolist() == [3, 3, 0, 0, 0, 0] and grid.layers("volumes", kind[:4], cls[:4]).tolist() == [3, 3, 3, 0]


def test_a_map_file_loses_the_paths_of_this_computer(tmp_path):
    source = (MAP / "tiles.py").read_text(encoding="utf-8")
    space = {"gzip": gzip, "json": json}  # tiles.py itself needs numpy and shapely
    exec(source[source.index("def clean("):source.index("def main(")], space)
    old = gzip.compress(json.dumps({"name": "/Volumes/a disk/x", "generator_options": "".join(chr(33 + i * 7 % 90) for i in range(900)), "vector_layers": [{"id": "limits"}]}).encode())
    head = bytearray(127); head[24:32] = (127).to_bytes(8, "little"); head[32:40] = len(old).to_bytes(8, "little"); head[97] = 2
    (tmp_path / "m.pmtiles").write_bytes(bytes(head) + old + b"tiles")
    space["clean"](tmp_path / "m.pmtiles", "limits")
    new = (tmp_path / "m.pmtiles").read_bytes(); n = int.from_bytes(new[32:40], "little")
    meta = json.loads(gzip.decompress(new[127:127 + n]))
    assert meta["name"] == "limits" and "Volumes" not in str(meta) and meta["vector_layers"] == [{"id": "limits"}]
    assert new[127 + n:] == b"\0" * (len(old) - n) + b"tiles"  # nothing else moved


def test_rows_that_a_release_leaves_out_are_not_drawn():
    lines = load("lines")
    rule = lines.stays("us_fhwa_hpms_2025", "traffic")
    con = lines.duckdb.connect()
    rows = [("US-PR", "local", "2020-01-01", False), ("US-PR", "major_collector", "2025-01-01", False), ("US-PR", "major_collector", None, False), ("US-PR", None, "2025-01-01", False), ("US-IA", "local", "2025-01-01", True)]
    for area, road, day, drawn in rows:
        got = con.execute(f"select count(*) from (select ? as area, ? as functional_class, ?::date as measured_date) where true{rule}", [area, road, day]).fetchone()[0]
        assert got == drawn, (area, road, day)
    assert lines.stays("us_fhwa_hpms_2024", "speed_limits") == lines.stays("uk_dft_aadf", "traffic") == ""


def test_only_the_rows_that_keep_names_are_drawn_beside_the_newer_source(monkeypatch):
    lines = load("lines"); con = lines.duckdb.connect()
    monkeypatch.setattr(lines, "cached_catalogue", lambda: {"old": {"superseded_by": {"id": "new", "keep": "road_type = 'ramp'"}}, "wide": {"superseded_by": {"id": "new", "areas": ["CA-NB"], "tables": ["speed_limits"]}}})
    drawn = lambda source, area, road, table="speed_limits": con.execute(f"select count(*) from (select ? as area, ? as road_type) where true{lines.stays(source, table)}", [area, road]).fetchone()[0]
    assert drawn("old", "GB-ENG", "road") == 1  # the newer source is not there
    lines.BESIDE.add("new")
    assert [drawn("old", "GB-ENG", x) for x in ("ramp", "road", None)] == [1, 0, 0]
    assert [drawn("wide", a, "road") for a in ("CA-NB", "CA-PE")] == [0, 1] and drawn("wide", "CA-NB", "road", "traffic") == 1


def test_rules_that_name_rows_or_columns_or_come_in_a_list(monkeypatch, tmp_path):
    lines = load("lines"); con = lines.duckdb.connect()
    (tmp_path / "rst/kept_rows").mkdir(parents=True); (tmp_path / "rst/release_known.yaml").write_text("leave_out: []\n")
    (tmp_path / "rst/kept_rows/old.csv").write_text("instead,area,table,source_record_id\nb,XX,traffic,7\nb,YY,traffic,8\nb,XX,road_attributes,9\n")
    monkeypatch.setattr(lines, "ROOT", tmp_path)
    monkeypatch.setattr(lines, "cached_catalogue", lambda: {"old": {"superseded_by": [{"id": "a", "keep": "road = 'x'"}, {"id": "b", "keep_rows": True, "tables": ["traffic"]}, {"id": "b", "columns": ["lanes"], "keep_rows": True}]}})
    lines.BESIDE.update("ab")
    drawn = lambda area, road, i: con.execute(f"select count(*) from (select ? as area, ? as road, ? as source_record_id) where true{lines.stays('old', 'traffic')}", [area, road, i]).fetchone()[0]
    assert [drawn(*x) for x in (("XX", "x", "7"), ("XX", "y", "7"), ("XX", "x", "8"), ("YY", "x", "8"), ("XX", None, "7"))] == [1, 0, 0, 1, 0]
    keeps = lines.gives_up("old"); assert list(keeps) == ["lanes"]
    assert [con.execute(f"select {keeps['lanes']} from (select 'XX' as area, ? as source_record_id)", [i]).fetchone()[0] for i in "97"] == [True, False]
