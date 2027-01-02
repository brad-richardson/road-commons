"""rst/combined.py on small made-up editions, whose tables have the released form."""
import json, pathlib, random

import pytest

from rst import combined, overture_form, provenance, release, safely
from rst.checked import lit
from rst.convert import connect
from tests.test_overture import LIMIT, table

ED = "2026-12-25.0"
LINE = "ST_GeomFromText('LINESTRING({x} {y}, {x2} {y2})')"


@pytest.fixture(scope="module")
def con():
    return connect()


def line(x, y, **more):
    return LIMIT | {"geometry": LINE.format(x=x, y=y, x2=x + .001, y2=y + .002), "length_m": "240.5", "route_id": lit(f"{x} {y}")} | more


def bare(i, **more):
    return LIMIT | {"geometry": "null", "length_source_m": "1500", "route_id": lit(f"R{i}")} | more


def add(con, folder, source, area, rows, group="open", theme="speed_limits", without=(), edition=ED, shape=None):
    """One table of an edition, in the form that release.py writes; returns its row of the index."""
    old, path = folder / "converted.parquet", f"{edition}/{group}/{source}/{area}/{theme}.parquet"
    kind = theme if theme in ("traffic", "road_attributes") else "speed_limits"
    table(con, old, kind, [{"source_id": lit(source), "area": lit(area), "licence": "'CC-BY-SA-4.0'" if group == "share-alike" else "'CC0-1.0'"} | r for r in rows])
    if without:
        con.execute(f"copy (select * exclude ({', '.join(without)}) from read_parquet({lit(old)}) order by source_record_id::int) to {lit(folder / 'less.parquet')} (format parquet)")
        old = folder / "less.parquet"
    (folder / path).parent.mkdir(parents=True, exist_ok=True)
    found = overture_form.write(con, release.released(con, old, kind, "true", area, source), folder / path, {"edition": edition})
    shape = shape or ("none" if "geometry" in without else "lines")
    facts = release.facts(con, old, kind, shape != "none")
    return {"path": path, "id": source, "theme": theme, "group": group, "publisher": f"{source}'s office", "license": "CC-BY-SA-4.0" if group == "share-alike" else "CC0-1.0", "license_url": "https://a.test/0", "attribution": f"By {source}; \"quoted\"", "shape": shape,
            "country": area[:2].lower(), "rows": facts["rows"], "km": facts["km"], "bytes": found["bytes"], "edition": edition}


def finish(folder, index):
    (folder / ED).mkdir(exist_ok=True)
    (folder / ED / "index.csv").write_text(release.as_csv(index, release.INDEX))
    return folder / ED


@pytest.fixture
def edition(con, tmp_path):
    """Five tables: two with lines, of which one lacks `applies_when`; one without any line; one with share-alike; one that is not a limit."""
    folder = tmp_path / "rel"
    folder.mkdir()
    luck = random.Random(1)
    index = [add(con, folder, "aa", "CA-QC", [line(luck.uniform(-75, -70), luck.uniform(45, 50), applies_when="'06:00-19:00'" if i % 3 else "null", flags="['second_side']" if i % 5 == 0 else "[]") for i in range(60)]),
             add(con, folder, "bb", "NL", [line(luck.uniform(4, 6), luck.uniform(51, 53), speed_limit="null" if i % 7 == 0 else "50") for i in range(40)] + [bare(900)], without=["applies_when"]),
             add(con, folder, "cc", "JP-13", [bare(i) for i in range(12)], without=["geometry"]),
             add(con, folder, "dd", "US-CO", [line(-105, 39 + i / 10) for i in range(5)], group="share-alike"),
             add(con, folder, "ee", "CH", [LIMIT | {"geometry": "ST_GeomFromText('POLYGON((8 47, 8.1 47, 8.1 47.1, 8 47))')"}], theme="speed_limit_areas", shape="areas")]
    return finish(folder, index)


def test_every_row_goes_into_one_file_with_all_it_says(con, edition, tmp_path, capsys):
    out = tmp_path / "out"
    checks = combined.run(edition, out, "speed_limits", con=con)
    assert [(c["dataset"], c["rows"], c["files"], c["wrong"]) for c in checks] == [("aa", 60, "00", ""), ("bb", 41, "00", ""), ("cc", 12, "00", "")]
    file = out / "type=speed_limits/00.parquet"
    new, old = (f"read_parquet({lit(f)}, hive_partitioning=false)" for f in (file, edition / "open/aa/CA-QC/speed_limits.parquet"))
    assert con.execute(f"select distinct dataset, publisher, attribution, source_file from {new} where dataset = 'aa'").fetchall() == [("aa", "aa's office", 'By aa; "quoted"', f"{ED}/open/aa/CA-QC/speed_limits.parquet")]
    same = "row_key, names, speed_limit, speed_limit_original, speed_limits, applies_when, quality_flags, sources, extra::varchar, ST_AsWKB(geometry)"
    assert sorted(map(str, con.execute(f"select {same} from {new} where dataset = 'aa'").fetchall())) == sorted(map(str, con.execute(f"select {same} from {old}").fetchall()))
    assert con.execute(f"select count(*), count(applies_when) from {new} where dataset = 'bb'").fetchone() == (41, 0)
    assert not list(out.rglob("*share*")) and con.execute(f"select count(*) from {new} where dataset = 'dd'").fetchone() == (0,)  # an older edition has share-alike tables: they stay where they are
    assert "left out, because their license is share-alike: " in (said := capsys.readouterr().out) and "/dd/" in said
    assert not list(out.rglob("*.part")) and (tmp_path / "out.speed_limits.checks.csv").exists()


def test_rows_lie_along_the_curve_and_those_without_a_line_come_last(con, edition, tmp_path):
    combined.run(edition, tmp_path / "out", "speed_limits", con=con)
    rows = con.execute(f"select {combined.KEY}, dataset from read_parquet({lit(tmp_path / 'out/type=speed_limits/00.parquet')}, file_row_number=true) order by file_row_number").fetchall()
    placed = [k for k, _ in rows if k is not None]
    assert placed == sorted(placed) and len(placed) == 100 and [d for _, d in rows[100:]] == ["cc"] * 12 + ["bb"]
    bbox = con.execute(f"select bool_and(bbox.xmin <= ST_XMin(geometry) and bbox.xmax >= ST_XMax(geometry) and bbox.ymin <= ST_YMin(geometry) and bbox.ymax >= ST_YMax(geometry)) from read_parquet({lit(tmp_path / 'out/type=speed_limits/00.parquet')})").fetchone()
    assert bbox == (True,)


def test_the_list_names_the_files(con, edition, tmp_path):
    out = tmp_path / "out"
    combined.run(edition, out, "speed_limits", con=con)
    combined.run(edition, out, "speed_limit_areas", con=con)
    said = json.loads((out / combined.LIST).read_text())
    assert "column bbox (xmin, ymin, xmax, ymax, in degrees)" in said["how_to_read"][0]  # the order that the files have
    assert said["release"] == ED and [(t["type"], t["rows"], t["rows_without_line"]) for t in said["tables"]] == [("speed_limits", 113, 13), ("speed_limit_areas", 1, 0)]
    f = said["tables"][0]["files"][0]
    path = out / f["path"]
    assert f["url"].endswith(f"/{ED}/type=speed_limits/00.parquet") and f["url"] in said["example_for_duckdb"] and (f["bytes"], f["sha256"]) == (path.stat().st_size, safely.sha256(path))
    assert f["box"][0] < -70 and f["box"][2] > 4 and "share-alike" not in said["example_for_duckdb"]
    assert any("never add up the length" in x for x in said["how_to_read"]) and said["readme"].endswith(f"/{ED}/README.md")  # HPMS has several years in one table
    meta = provenance.read_metadata(con, path)
    assert meta["release"] == ED and json.loads(meta["geo"])["columns"]["geometry"]["covering"]["bbox"]["xmin"] == ["bbox", "xmin"]
    assert con.execute(f"select type, logical_type from parquet_schema({lit(path)}) where name = 'geometry'").fetchall() == [("BYTE_ARRAY", None)]  # GDAL 3.9 cannot open Parquet's own geometry type
    assert con.execute(f"select typeof(geometry) from read_parquet({lit(path)}) limit 1").fetchone() == ("GEOMETRY('EPSG:4326')",)
    with pytest.raises(SystemExit, match="has files already"):
        combined.run(edition, out, "speed_limits", con=con)


def test_the_same_edition_gives_the_same_files(con, edition, tmp_path):
    for n, threads in (("one", 1), ("two", 4)):
        con.execute(f"set threads={threads}")
        combined.run(edition, tmp_path / n, "speed_limits", con=con)
    assert (tmp_path / "one/combined.json").read_text() == (tmp_path / "two/combined.json").read_text()


def test_files_are_cut_by_size(con, edition, tmp_path, monkeypatch):
    monkeypatch.setattr(combined, "how_many", lambda mb, aim: 3)  # so small a file is mostly its own papers
    monkeypatch.setattr(combined, "LEAST", 0)
    checks = combined.run(edition, tmp_path / "out", "speed_limits", con=con)
    files = sorted((tmp_path / "out/type=speed_limits").iterdir())
    assert len(files) == 3 and all(not c["wrong"] for c in checks)
    keys = [con.execute(f"select min({combined.KEY}), max({combined.KEY}), count(*) filter (bbox is null) from read_parquet({lit(f)})").fetchone() for f in files]
    assert keys[0][1] < keys[1][0] and keys[1][1] < keys[2][0] and [k[2] for k in keys] == [0, 0, 13]
    monkeypatch.setattr(combined, "MOST", 0.001)
    with pytest.raises(SystemExit, match="no cut keeps every file under"):
        combined.run(edition, tmp_path / "out2", "speed_limits", con=con)


def test_how_many_files_and_where_they_are_cut():
    assert [combined.how_many(mb, 700) for mb in (0.1, 400, 899, 1100, 1900, 3500, 21000)] == [1, 1, 1, 2, 3, 5, 30]
    load = [(i, 10e6) for i in range(200)] + [(1 << 32, 5e6)]  # the last are the rows without a line
    ranges = combined.cut(load, 700)
    assert len(ranges) == 3 and ranges[0][0] == 0 and ranges[-1][1] == combined.END and all(a[1] == b[0] for a, b in zip(ranges, ranges[1:]))
    assert combined.cut([(5, 2000e6)], 700) == [(0, 1280), (1280, combined.END)] or combined.cut([(5, 2000e6)], 700) == [(0, combined.END)]


def test_a_lost_a_doubled_and_a_changed_row_are_found(con, edition, tmp_path, monkeypatch):
    whole = combined.write
    def spoiled(how):
        def write(t, folder, *a, **k):
            made = whole(t, folder, *a, **k)
            part = made[0]["part"]
            con.execute(f"copy (select {how[0]} from read_parquet({lit(part)}, hive_partitioning=false) {how[1]}) to {lit(folder / 'x')} (format parquet)")
            (folder / "x").replace(part)
            return made
        return write
    second = "union all select * from (select * from read_parquet({}, hive_partitioning=false) where dataset = 'bb' limit 1)"
    out = lambda n: tmp_path / f"out{n}"
    for n, (how, said) in enumerate({("*", "where row_key <> (select min(row_key) from read_parquet('{}', hive_partitioning=false) where dataset = 'aa')"): "59 rows, 60 in the index",
                                     ("*", second.replace("{}", "'{}'")): "41 different keys in 42 rows",
                                     ("* replace (if(dataset = 'cc', 60, speed_limit) as speed_limit)", ""): "other values than in the table by source, in speed_limit",
                                     ("* replace (if(dataset = 'bb', 'aa''s office', publisher) as publisher)", ""): "other values than in the table by source, in publisher"}.items()):
        monkeypatch.setattr(combined, "write", spoiled((how[0], how[1].replace("{}", str(out(n) / "type=speed_limits/00.parquet.part")))))
        with pytest.raises(SystemExit) as e:
            combined.run(edition, out(n), "speed_limits", con=con)
        assert said in str(e.value) and "ending .part" in str(e.value)
        assert not list(out(n).rglob("*.parquet")) and not (out(n) / combined.LIST).exists()


def test_a_key_in_two_tables_of_a_source_is_told_and_twice_in_one_table_is_wrong(con, tmp_path, capsys):
    folder = tmp_path / "rel"
    folder.mkdir()
    nowhere = LIMIT | {"geometry": "null"}  # says neither road nor place, so both have the key of nothing
    combined.run(finish(folder, [add(con, folder, "aa", a, [nowhere], without=["geometry"]) for a in ("JP-12", "JP-23")]), tmp_path / "out", "speed_limits", con=con)
    assert "note: 1 row_key of aa stand in more than one of its tables" in capsys.readouterr().out
    a = add(con, folder, "bb", "NL", [line(5, 52), line(6, 52)])
    file = folder / a["path"]
    con.execute(f"copy (select * replace ('ab' as row_key) from read_parquet({lit(file)})) to {lit(folder / 'x')} (format parquet)")
    (folder / "x").replace(file)
    with pytest.raises(SystemExit, match="1 different keys in 2 rows"):
        combined.run(finish(folder, [a | {"bytes": file.stat().st_size}]), tmp_path / "out2", "speed_limits", con=con)


def test_what_does_not_fit_stops_before_a_file_is_written(con, tmp_path):
    folder = tmp_path / "rel"
    folder.mkdir()
    a = add(con, folder, "aa", "NL", [line(5, 52)])
    home = finish(folder, [a])
    with pytest.raises(SystemExit, match="folder of their own"):
        combined.run(home, home / "combined", "speed_limits", con=con)
    with pytest.raises(SystemExit, match="no table of the type"):
        combined.run(home, tmp_path / "out", "speed_limit_areas", con=con)
    b = add(con, folder, "bb", "NL", [line(5, 52)], edition="2026-12-24.0")  # did not change, so it stands in the edition before
    combined.run(finish(folder, [a, b]), tmp_path / "out", "speed_limits", con=con)
    (folder / b["path"]).unlink()
    with pytest.raises(SystemExit, match="1 tables of the index are not there"):
        combined.run(home, tmp_path / "out2", "speed_limits", con=con)
    con.execute(f"copy (select * replace (speed_limit::varchar as speed_limit) from read_parquet({lit(folder / a['path'])})) to {lit(folder / b['path'])} (format parquet)")
    b["bytes"] = (folder / b["path"]).stat().st_size
    with pytest.raises(SystemExit, match="speed_limit is VARCHAR in"):
        combined.run(finish(folder, [a, b]), tmp_path / "out3", "speed_limits", con=con)


def test_the_query_of_the_site_finds_the_limits_around_a_place(con, edition, tmp_path):
    """website/look-up.sql on the files here. It takes the addresses from combined.json, and never those of a share-alike file, which the list of 2026-12-25.0 has."""
    out = tmp_path / "out"
    combined.run(edition, out, "speed_limits", con=con)
    said = json.loads((out / combined.LIST).read_text())
    for f in said["tables"][0]["files"]: f["url"] = str(out / f["path"])
    x, y = con.execute(f"select ST_X(ST_StartPoint(geometry)), ST_Y(ST_StartPoint(geometry)) from read_parquet({lit(out / 'type=speed_limits/00.parquet')}, hive_partitioning=false) where dataset = 'aa' limit 1").fetchone()
    alike = said["tables"][0]["files"][0] | {"path": "share-alike/type=speed_limits/00.parquet", "url": str(tmp_path / "no such file")}
    said["tables"].insert(0, {"type": "speed_limits", "share_alike": True, "files": [alike]})
    (tmp_path / "list.json").write_text(json.dumps(said))
    sql = (pathlib.Path(__file__).parent.parent / "website/look-up.sql").read_text()
    ask = lambda x, y: con.execute(sql.replace("INSTALL httpfs; LOAD httpfs; INSTALL spatial; LOAD spatial; ", "").replace("{{combined}}", str(tmp_path / "list.json")).replace("-71.0806", str(x)).replace("42.35328", str(y))).fetchall()
    rows = ask(x, y)
    assert rows and rows[0][0] == 0 and rows[0][-2] == "aa's office" and isinstance(rows[0][-3], list) and len(rows[0]) == 10


@pytest.fixture
def kinds(con, tmp_path):
    """One publisher with a limit in each direction, a volume and a surface on one line on Beacon Street, whose last digits differ from table to table; a line of its own for each; another publisher; and rows without a line."""
    folder = tmp_path / "rel"
    folder.mkdir()
    x, y = -71.0806, 42.35328
    volume, paved = ({"aadt": a, "aadt_original": lit(a), "aadt_unit": "'vehicles/day'", "basis": "'counted'", "length_m": "240.5"} for a in ("1200", "7")), {"surface": "'asphalt'", "surface_original": "'A'", "lanes": "2", "lanes_original": "'2'", "length_m": "240.5"}
    at = lambda dx=0.0: {"geometry": LINE.format(x=x + dx, y=y, x2=x + dx + .001, y2=y + .002)}
    counts = [v | at(d) for v, d in zip(volume, (2e-10, .3))]
    index = [add(con, folder, "aa", "US-MA", [line(x, y, direction="'forward'"), line(x, y, direction="'backward'", speed_limit="30"), line(x + .1, y), bare(1)]),
             add(con, folder, "aa", "US-MA", counts, theme="traffic"),
             add(con, folder, "aa", "US-MA", [paved | at(-2e-10), paved | at(.2), {"extra": """'{"width_class": "5-7 m"}'""", "length_m": "240.5"} | at(.4), {"length_m": "240.5"} | at(.5)], theme="road_attributes"),
             add(con, folder, "bb", "US-MA", [line(x + .0002, y)])]
    return finish(folder, index)


def test_all_kinds_read_as_one_table_and_geometry_hash_joins_them(con, kinds, tmp_path):
    out = tmp_path / "out"
    for t in ("speed_limits", "traffic", "road_attributes"):
        assert all(not c["wrong"] for c in combined.run(kinds, out, t, con=con))
    said = json.loads((out / combined.LIST).read_text())
    assert [(t["type"], t["rows"]) for t in said["tables"]] == [("speed_limits", 5), ("traffic", 2), ("road_attributes", 4)] and all(t["how_to_read"] for t in said["tables"])
    every = f"read_parquet({lit(str(out / '*/*.parquet'))}, hive_partitioning=true)"
    assert len({tuple(con.execute(f"select column_name, column_type from (describe from read_parquet({lit(f)}, hive_partitioning=false))").fetchall()) for f in out.rglob('*.parquet')}) == 1  # one set of columns in one order: pandas and others take that of the first file for all
    assert con.execute(f"select type, count(*), count(speed_limit), count(aadt), count(surface) from {every} group by 1 order by 1").fetchall() == [("road_attributes", 4, 0, 0, 2), ("speed_limits", 5, 5, 0, 0), ("traffic", 2, 0, 2, 0)]
    joined = con.execute(f"select dataset, count(*), count(distinct type), count(distinct ST_AsWKB(geometry)) from {every} where geometry_hash is not null group by dataset, geometry_hash having count(*) > 1").fetchall()
    assert joined == [("aa", 4, 3, 3)]
    assert con.execute(f"select count(*) from {every} where (geometry_hash is null) <> (geometry is null) or length(geometry_hash) <> 16").fetchone() == (0,)
    # the sentence in FIELDS.md
    sql = "left(md5(ST_AsWKB(ST_ReducePrecision(geometry, 1e-7))), 16)"
    assert sql in (pathlib.Path(__file__).parent.parent / "rst/release_fields.md").read_text() and con.execute(f"select count(*) from {every} where geometry_hash <> {sql}").fetchone() == (0,)


def test_lines_too_short_for_the_rounding_keep_apart(con):
    ids = [con.execute(f"select {combined.SHAPE} from (select ST_GeomFromText('LINESTRING(5 {y}, 5 {y + 1e-9})') as geometry)").fetchone()[0] for y in (51.00000001, 52.00000001)]
    assert len(set(ids)) == 2
    assert con.execute(f"select {combined.SHAPE} = left(md5(ST_AsWKB(ST_ReducePrecision(geometry, 1e-7))), 16) from (select ST_Point(5.123456789, 52) as geometry)").fetchone() == (True,)


def test_the_queries_over_all_kinds_work_as_they_stand(con, kinds, tmp_path):
    out = tmp_path / "out"
    combined.run(kinds, out, "speed_limits", con=con)
    assert "example_all_kinds" not in json.loads((out / combined.LIST).read_text())  # the list has no files of the other kinds yet
    for t in ("traffic", "road_attributes"):
        combined.run(kinds, out, t, con=con)
    said = json.loads((out / combined.LIST).read_text())
    url = f"{said['readme'].removesuffix('README.md')}{combined.LIST}"
    for f in (f for t in said["tables"] for f in t["files"]): f["url"] = str(out / f["path"])
    (tmp_path / "list.json").write_text(json.dumps(said))
    def ask(sql):
        assert url in sql or "{{combined}}" in sql
        return con.execute(sql.replace("INSTALL httpfs; LOAD httpfs; INSTALL spatial; LOAD spatial; ", "").replace(url, str(tmp_path / "list.json")).replace("{{combined}}", str(tmp_path / "list.json"))).fetchall()
    assert [r[0] for r in ask(said["example_all_kinds"])] == ["road_attributes", "speed_limits", "speed_limits", "traffic", "speed_limits"]
    one, other = ask(said["example_kinds_side_by_side"])
    assert (one[0], one[2], sorted(one[4]), one[5], one[6], one[7]) == ("aa's office", 0, ["30.0 km/h", "50.0 km/h"], [1200.0], ["asphalt"], [2]) and other[0] == "bb's office" and other[5] is None
    one, other = ask((pathlib.Path(__file__).parent.parent / "website/look-up-all.sql").read_text())
    assert (one[0], sorted(one[2]), one[3], one[4], one[5], one[8]) == (0, ["30.0 km/h", "50.0 km/h"], [1200.0], ["asphalt"], [2], "aa's office") and isinstance(one[7], list)
