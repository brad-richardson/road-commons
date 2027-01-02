"""rst/geoparquet.py: the boxes around lines and points, the metadata that name them, and what an edition says when they are all that is new."""
import json

import pytest

from rst import combined, geoparquet, overture_form, provenance, public_names, release, safely
from rst.checked import lit
from rst.convert import connect
from tests.test_combined import add, bare, finish, line
from tests.test_overture import table
from tests.test_release import con, done, failed, redraw, released, three  # noqa: F401


def held(con, src):  # noqa: F811
    return con.execute(f"select count(*) filter (bbox is null), coalesce(bool_and(bbox.xmin <= ST_XMin(g) and bbox.ymin <= ST_YMin(g) and bbox.xmax >= ST_XMax(g) and bbox.ymax >= ST_YMax(g)), true) from {src}").fetchone()


def test_a_box_is_never_smaller_than_its_line(con):  # noqa: F811
    """The numbers are in single precision, which cannot hold most coordinates, so each side has to be rounded away from the line. Plain casts fail here."""
    con.execute("select setseed(0.5)")
    con.execute("""create or replace temp table shapes as select ST_MakeLine(ST_Point(x, y), ST_Point(x + dx, y + dy)) as g from (select random() * 358 - 179 as x, random() * 178 - 89 as y, (random() - .5) / 100 as dx, (random() - .5) / 100 as dy from range(200000))
        union all select ST_Point(random() * 360 - 180, random() * 180 - 90) from range(200000)""")
    assert held(con, f"(select g, {geoparquet.box('g')} as bbox from shapes)") == (0, True)
    cast = "{'xmin': ST_XMin(g)::float, 'ymin': ST_YMin(g)::float, 'xmax': ST_XMax(g)::float, 'ymax': ST_YMax(g)::float}"
    assert held(con, f"(select g, {cast} as bbox from shapes)") == (0, False)
    wide = con.execute(f"select max(greatest(ST_XMin(g) - bbox.xmin, bbox.xmax - ST_XMax(g), ST_YMin(g) - bbox.ymin, bbox.ymax - ST_YMax(g))) from (select g, {geoparquet.box('g')} as bbox from shapes)").fetchone()[0]
    assert 0 < wide < 2e-5  # degrees: two meters


@pytest.mark.parametrize("wkt, box", [("POINT (-180 90)", (-180, 90, -180, 90)), ("POINT (0.5 -0.25)", (.5, -.25, .5, -.25)), ("LINESTRING Z (1 2 99, 3 4 -99)", (1, 2, 3, 4)), ("LINESTRING EMPTY", None), (None, None)])
def test_sides_of_a_box(con, wkt, box):  # noqa: F811
    shape = f"ST_GeomFromText('{wkt}')" if wkt else "null::geometry"
    found, type_ = con.execute(f"select b, typeof(b) from (select {geoparquet.box(shape)} as b)").fetchone()
    assert (found and tuple(found.values())) == box and type_ == geoparquet.TYPE == "STRUCT(xmin DOUBLE, ymin DOUBLE, xmax DOUBLE, ymax DOUBLE)"


@pytest.mark.parametrize("form, version, own_type", [("1.1", "1.1.0", False), ("2.0", "2.0.0", True)])
def test_a_table_goes_out_with_boxes_that_its_metadata_name(con, tmp_path, monkeypatch, form, version, own_type):  # noqa: F811
    assert geoparquet.FORM == "1.1"
    monkeypatch.setattr(geoparquet, "FORM", form)
    old, new = tmp_path / "old.parquet", tmp_path / "new.parquet"
    table(con, old, "speed_limits", [line(5, 52), line(6.1, 52.2), bare(1)])
    sql = overture_form.select(con, f"read_parquet({lit(old)})")
    cols = safely.columns(con, sql)
    for meant in (None, (cols, safely.summed(con, sql, cols))):  # by itself, and as the build calls it
        overture_form.write(con, sql, new, {"source_id": "xx"}, meant=meant)
        src, meta = f"read_parquet({lit(new)})", provenance.read_metadata(con, new)
        said = json.loads(meta["geo"])
        assert said["version"] == version and said["columns"]["geometry"]["covering"] == {"bbox": {s: ["bbox", s] for s in ("xmin", "ymin", "xmax", "ymax")}} and said["columns"]["geometry"]["geometry_types"] == ["LineString"]
        ((kind, own),) = con.execute(f"select type, logical_type from parquet_schema({lit(new)}) where name = 'geometry'").fetchall()
        assert kind == "BYTE_ARRAY" and (own or "").startswith("GeometryType") == own_type
        assert list(overture_form.columns_of(con, src).items())[-2:] == [("geometry", "GEOMETRY('EPSG:4326')"), ("bbox", geoparquet.TYPE)]
        assert con.execute(f"select count(*), count(geometry), count(bbox) from {src}").fetchone() == (3, 2, 2) and geoparquet.odd(con, src, meta) == []
        assert con.execute(f"select ST_AsText(geometry) from {src}").fetchall() == con.execute(f"select ST_AsText(geometry) from read_parquet({lit(old)})").fetchall()


def test_faults_in_the_boxes_are_found(con, tmp_path):  # noqa: F811
    old, new = tmp_path / "old.parquet", tmp_path / "new.parquet"
    table(con, old, "speed_limits", [line(5, 52), line(6.1, 52.2)])
    overture_form.write(con, overture_form.select(con, f"read_parquet({lit(old)})"), new, {})
    meta = provenance.read_metadata(con, new)
    look = lambda how, meta=meta: geoparquet.odd(con, f"(select * replace ({how} as bbox) from read_parquet({lit(new)}))", meta)
    assert look("bbox") == []
    assert "1 rows with a shape and no box, or the other way round" in look("if(bbox.xmin < 6, null, bbox)")
    assert "2 boxes smaller than their shape" in look("struct_update(bbox, xmax := bbox.xmin)")
    assert look("bbox", {})[:3] == ["GeoParquet None", "the metadata do not name the boxes", "the metadata do not say EPSG:4326"]


def test_a_table_without_lines_has_one_form(con, tmp_path):  # noqa: F811
    old, new = tmp_path / "old.parquet", tmp_path / "new.parquet"
    table(con, tmp_path / "all.parquet", "speed_limits", [bare(1), bare(2)])
    con.execute(f"copy (select * exclude (geometry) from read_parquet({lit(tmp_path / 'all.parquet')})) to {lit(old)} (format parquet)")
    sql = overture_form.select(con, f"read_parquet({lit(old)})")
    overture_form.write(con, sql, new, {})
    assert not {"geometry", "bbox"} & set(overture_form.columns_of(con, f"read_parquet({lit(new)})")) and "geo" not in provenance.read_metadata(con, new)
    rows, cols, _ = release.rows_read(con, sql)
    papers = {"license": "é", "schema_version": release.SCHEMA_VERSION}
    assert release.forms_of(rows, cols, papers) == [release.fingerprint(con, sql, papers)]


def test_the_coordinate_system_is_said_in_the_words_of_duckdb(con, tmp_path):  # noqa: F811
    con.execute(f"copy (select ST_SetCRS(ST_Point(1, 2), 'EPSG:4326') as geometry) to {lit(tmp_path / 'a.parquet')} (format parquet)")
    assert json.loads(provenance.read_metadata(con, tmp_path / "a.parquet")["geo"])["columns"]["geometry"]["crs"] == geoparquet.CRS


def names_before(m):
    """The release as it was in schema version 2.3: other names in the lists, for flags and for the trucks."""
    m.setattr(release, "SCHEMA_VERSION", "2.3")
    m.setattr(public_names, "PUBLIC", {})
    m.setattr(overture_form, "RENAMED", {k: v for k, v in overture_form.RENAMED.items() if not k.startswith("aadt")})
    m.setattr(overture_form, "flags_out", lambda flags: flags)


def test_new_names_send_all_out_again_and_rows_keep_their_keys(three, monkeypatch):  # noqa: F811
    rel, repo, data, source = three
    build = lambda edition, before=None: release.build(rel, edition, repo, data, "https://roads.test/report", previous=before and rel / before / "index.csv", workers=1)
    with monkeypatch.context() as m:
        names_before(m)
        build("2026-12-b")
        assert (rel / "2026-12-b/index.csv").read_text().startswith("path,country_name,country,state,state_name,continent,id,theme,")
    build("2027-01", "2026-12-b")
    assert (rel / "2027-01/index.csv").read_text().startswith("path,country_name,country,state,state_name,continent,dataset,type,")
    assert {(r["edition"], r["schema_version"], r["change"]) for r in release.read_index(rel / "2027-01/index.csv") for r in [r | {"change": next(c["change"] for c in public_names.read(rel / "2027-01/changes.csv") if c["path"] == r["path"])}]} == {("2027-01", "3.0", "changed")}
    assert connect().execute(f"select count(*) from read_parquet({lit(rel / '2027-01/row_changes.parquet')})").fetchone() == (0,)
    notes = (rel / "2027-01/RELEASE-NOTES.md").read_text()
    assert "## Some names changed" in notes and not [k for k in failed(rel / "2027-01") if "jump" not in k]
    build("2027-02", "2027-01")
    assert {r["change"] for r in public_names.read(rel / "2027-02/changes.csv")} == {"unchanged"} and "Some names changed" not in (rel / "2027-02/RELEASE-NOTES.md").read_text()


def test_another_form_of_the_file_is_no_change_of_the_data(three, monkeypatch):  # noqa: F811
    rel, repo, data, source = three
    build = lambda edition, before: release.build(rel, edition, repo, data, "https://roads.test/report", previous=rel / before / "index.csv")
    text = (data / "raw/aa/XX/a.csv").read_text()
    assert ",50," in text
    redraw(data, "aa", ",50,", ",60,"), source("aa")
    asked, take_over = [], release.keys_from
    monkeypatch.setattr(release, "keys_from", lambda *a: asked.append(a[4]) or take_over(*a))
    monkeypatch.setattr(geoparquet, "FORM", "2.0")
    build("2027-01", "2026-12")
    assert asked == ["aa"]  # all are written anew, and only one has to be held against its old rows
    assert {r["id"]: r["change"] for r in public_names.read(rel / "2027-01/changes.csv")} == {"aa": "changed", "bb": "same_rows", "cc": "same_rows"}
    assert "Of 3 tables 0 are new, 1 changed and 2 did not. 2 of the last were only written anew, with the same rows." in (rel / "2027-01/RELEASE-NOTES.md").read_text()


def test_combined_files_are_the_same_from_tables_with_boxes_and_without(con, tmp_path):  # noqa: F811
    made = {}
    for name in ("with", "without", "mixed"):
        folder = tmp_path / name
        folder.mkdir()
        index = []
        for i, source in enumerate(("aa", "bb", "cc")):
            r = add(con, folder, source, "NL", [line(5 + i + k / 7, 52 + k / 9) for k in range(20)] + [bare(k) for k in range(2)])
            path = folder / r["path"]
            if name == "without" or name == "mixed" and i:
                sql = f"select * exclude (bbox) from read_parquet({lit(path)})"
                con.execute(f"copy ({sql}) to {lit(folder / 'x')} (format parquet)"), (folder / "x").replace(path)
            index.append(r | {"bytes": path.stat().st_size})
        assert not combined.run(finish(folder, index), folder / "out", "speed_limits", con=con)[0]["wrong"]
        file = folder / "out/type=speed_limits/00.parquet"
        made[name] = file.read_bytes()
        assert geoparquet.odd(con, f"read_parquet({lit(file)}, hive_partitioning=false)", provenance.read_metadata(con, file)) == []
    assert made["with"] == made["without"] == made["mixed"]


