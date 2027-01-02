"""How lines and points stand in the files that go out: the column `bbox` and the `geo` metadata that names it, so that DuckDB, GDAL and QGIS skip what is far away. The one place for both kinds of file: the tables by
source (overture_form.py) and the combined ones (combined.py). The tables in out/ do without: a box follows from its line, so the release adds it, and no source has to be converted again for it.

FORM is the switch. "1.1": lines as plain WKB, metadata of GeoParquet 1.1, as in Overture's files. "2.0": Parquet's own GEOMETRY type, metadata of GeoParquet 2.0, the same `bbox`. Both have been tried on
samples (handback/bbox.md has who can open which); every edition so far that has `bbox` is "1.1". Another FORM sends every table with lines or points out again, once.

DuckDB 2.0.1 writes metadata of 1.0 by itself, or of 2.0, both without the name of the boxes and whatever `geo` it is given; with geoparquet_version NONE it leaves them to us."""
import json, pathlib

FORM = "1.1"
FORMS = {"1.1": "1.1.0", "2.0": "2.0.0"}  # what the metadata call it
SIDES = ("xmin", "ymin", "xmax", "ymax")  # in the order of Overture's release 2026-12-16.0; older ones had xmin, xmax, ymin, ymax
TYPE = f"STRUCT({', '.join(f'{s} DOUBLE' for s in SIDES)})"  # as Overture has it, and like there the numbers are those of single precision: they take the room of FLOAT, exact ones 1.1 to 2.8 times that (handback/bbox.md)
KINDS = ("Point", "LineString", "Polygon", "MultiPoint", "MultiLineString", "MultiPolygon", "GeometryCollection")
OPTIONS = ", geoparquet_version 'NONE'"  # for COPY, behind provenance.parquet_options()
CRS = json.loads(pathlib.Path(__file__).with_name("epsg4326.json").read_text(encoding="utf-8"))  # EPSG:4326 in the words of DuckDB 2.0.1, as in all tables before


def box(shape):
    """SQL of `bbox` for a geometry; null where there is none, or an empty one. DuckDB's approximate extent is in single precision and rounded outward, so a box is never smaller than its line (tests/test_geoparquet.py)."""
    e = f"ST_Extent_Approx({shape})"
    return f"case when {e} is not null then {{'xmin': ST_XMin({e}), 'ymin': ST_YMin({e}), 'xmax': ST_XMax({e}), 'ymax': ST_YMax({e})}}::{TYPE} end"


def stored(shape="geometry"):
    """SQL of the column as FORM has it in the file."""
    return f"ST_AsWKB({shape})::blob" if FORM == "1.1" else shape


def kinds_of(shape="geometry"):
    """SQL for a group of rows: which KINDS are among them, one bit for each, those with heights behind the others."""
    kind = f"case ST_GeometryType({shape})::varchar " + " ".join(f"when '{k.upper()}' then {i}" for i, k in enumerate(KINDS)) + " end"
    return f"bit_or(1 << (({kind}) + if(ST_HasZ({shape}), {len(KINDS)}, 0)))"


def seen(con, sql):
    """(the box around all rows of a query or None, their kinds_of())."""
    *sides, kinds = con.execute(f"select {', '.join(f'{x[1:]}(bbox.{x})' for x in SIDES)}, {kinds_of()} from ({sql})").fetchone()
    return sides if sides[0] is not None else None, kinds


def geo(around, kinds):
    """The `geo` metadata, from what seen() gives."""
    names = [k + z for i, (z, k) in enumerate((z, k) for z in ("", " Z") for k in KINDS) if (kinds or 0) >> i & 1]
    column = {"encoding": "WKB", "geometry_types": sorted(names), "crs": CRS, **({"bbox": around} if around else {}), "covering": {"bbox": {s: ["bbox", s] for s in SIDES}}}
    return json.dumps({"version": FORMS[FORM], "primary_column": "geometry", "columns": {"geometry": column}})


def odd(con, src, meta):
    """[what is wrong] with the boxes and the metadata of a table with lines or points. src: SQL that can stand after `from`; meta: its metadata."""
    said = json.loads(meta.get("geo") or "{}")
    column = said.get("columns", {}).get("geometry", {})
    out = [] if said.get("version") in FORMS.values() else [f"GeoParquet {said.get('version')}"]
    if column.get("covering", {}).get("bbox") != {s: ["bbox", s] for s in SIDES}:
        out.append("the metadata do not name the boxes")
    if (column.get("crs") or {}).get("id") != {"authority": "EPSG", "code": 4326}:
        out.append("the metadata do not say EPSG:4326")
    there = "geometry is not null and not ST_IsEmpty(geometry)"
    n, small, around = con.execute(f"""select count(*) filter (({there}) <> (bbox is not null)), count(*) filter (({there}) and not coalesce(bbox.xmin <= ST_XMin(geometry) and bbox.ymin <= ST_YMin(geometry) and bbox.xmax >= ST_XMax(geometry)
        and bbox.ymax >= ST_YMax(geometry), false)), [min(bbox.xmin), min(bbox.ymin), max(bbox.xmax), max(bbox.ymax)]::double[] from {src}""").fetchone()
    out += [f"{n} rows with a shape and no box, or the other way round"] * bool(n) + [f"{small} boxes smaller than their shape"] * bool(small)
    if around[0] is not None and column.get("bbox") != around:
        out.append(f"the metadata give the box {column.get('bbox')}, and the rows {around}")
    return out
