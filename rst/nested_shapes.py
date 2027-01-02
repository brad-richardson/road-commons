"""Many small shapefiles with the same fields, in zips and in zips inside those, as one table: `converter: rst.nested_shapes` with
shapes: {archives: [a.zip], file: "ROADS_*.shp"}   # a pattern for the last part of the name
`raw` gets the fields of the file with the publisher's names, `geom`, `file_no` (its place among the files found, in the order of their names) and `row_no` (from 1). Shapes with only one part or more are read by GDAL.
`again` is the same read with nothing but Python (fields as text, the line as WKT), for `sample`. `read` in the config is only a stand-in: `select 1`."""
import fnmatch, io, pathlib, struct, tempfile, zipfile

from . import checked, places


def found(data, pattern):
    """[(name, {ending: bytes})] of every shapefile that fits, also in zips inside the zip."""
    out = []
    with zipfile.ZipFile(data) as z:
        for name in z.namelist():
            if name.lower().endswith(".zip"):
                out += [(f"{name}/{n}", parts) for n, parts in found(io.BytesIO(z.read(name)), pattern)]
            elif fnmatch.fnmatch(name.rsplit("/", 1)[-1], pattern):
                stem, there = name[:-4], set(z.namelist())
                out.append((name, {e: z.read(stem + e) for e in (".shp", ".shx", ".dbf", ".prj") if stem + e in there}))
    return sorted(out, key=lambda x: x[0])


def fields(dbf, encoding):
    """[{name: text}] of a dbf."""
    n, head, size = struct.unpack("<IHH", dbf[4:12])
    columns, at = [], 32
    while dbf[at] != 13:
        columns.append((dbf[at:at + 11].split(b"\0")[0].decode(encoding), dbf[at + 16]))
        at += 32
    rows = []
    for i in range(n):
        at, row = head + i * size + 1, {}
        for name, width in columns:
            row[name] = dbf[at:at + width].decode(encoding).strip()
            at += width
        rows.append(row)
    return rows


def lines(shp):
    """The lines of a .shp as WKT, None where a record has no shape. Heights and measures are dropped."""
    out, at = [], 100
    while at < len(shp):
        size = struct.unpack(">i", shp[at + 4:at + 8])[0] * 2
        rec, at = shp[at + 8:at + 8 + size], at + 8 + size
        kind = struct.unpack("<i", rec[:4])[0]
        if kind == 0:
            out.append(None)
            continue
        if kind not in (3, 13, 23):
            raise ValueError(f"shape type {kind} is no line")
        parts, points = struct.unpack("<ii", rec[36:44])
        starts = [*struct.unpack(f"<{parts}i", rec[44:44 + 4 * parts]), points]
        xy = struct.unpack(f"<{2 * points}d", rec[44 + 4 * parts:44 + 4 * parts + 16 * points])
        out.append("MULTILINESTRING(" + ", ".join("(" + ", ".join(f"{xy[2 * k]!r} {xy[2 * k + 1]!r}" for k in range(a, b)) + ")" for a, b in zip(starts, starts[1:])) + ")")
    return out


def prepare(con, cfg, area, folder):
    s = cfg["shapes"]
    files = [f for archive in s["archives"] for f in found(pathlib.Path(folder) / archive, s["file"])]
    if not files:
        raise SystemExit(f"{cfg['id']}: no file {s['file']} in {', '.join(s['archives'])}")
    con.execute("create or replace temp table again (file_no integer, row_no integer, fields map(varchar, varchar), line varchar)")
    with tempfile.TemporaryDirectory(dir=places.folder("RST_TMP"), prefix=f"{cfg['id']}_") as there:
        selects = []
        for no, (_, parts) in enumerate(files, 1):
            for ending, data in parts.items():
                (pathlib.Path(there) / f"{no}{ending}").write_bytes(data)
            path = checked.inner(f"{there}/{no}.shp")
            selects.append(f"select {no} as file_no, OGC_FID + 1 as row_no, * exclude (OGC_FID) from ST_Read('{path}')")
            rows, shapes = fields(parts[".dbf"], s.get("encoding", "ascii")), lines(parts[".shp"])
            if len(rows) != len(shapes):
                raise SystemExit(f"{cfg['id']}: file {no} has {len(rows)} rows of fields and {len(shapes)} shapes")
            con.executemany("insert into again values (?, ?, map(?, ?), ?)", [(no, i, list(r), list(r.values()), g) for i, (r, g) in enumerate(zip(rows, shapes), 1)])
        con.execute("create or replace temp table shapes_read as " + " union all by name ".join(selects))
    con.execute(f"create or replace temp view raw as select *, '{checked.inner(area)}' as area from shapes_read")


def check_table(con, cfg, areas, raw, tmp):
    """`again` for `sample` and `expected`."""
    prepare(con, cfg, areas[0], raw / areas[0])
