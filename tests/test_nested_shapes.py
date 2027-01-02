"""rst.nested_shapes: shapefiles in a zip and in a zip inside it become one table, and the plain Python read says the same."""
import io, pathlib, struct, zipfile

import duckdb

from rst import nested_shapes


def shapefile(widths):
    """.shp, .shx and .dbf with a line of three points for each width."""
    recs = [struct.pack("<i4d2i", 3, 0, 0, i + 2, 1, 1, 3) + struct.pack("<i", 0) + struct.pack("<6d", 0, 0, i + 1, 1, i + 2, 0) for i in range(len(widths))]
    shp, shx = b"", b""
    for i, r in enumerate(recs, 1):
        shx += struct.pack(">2i", (100 + len(shp)) // 2, len(r) // 2)
        shp += struct.pack(">2i", i, len(r) // 2) + r
    head = lambda n: struct.pack(">7i", 9994, 0, 0, 0, 0, 0, (100 + n) // 2) + struct.pack("<2i8d", 1000, 3, 0, 0, 9, 1, 0, 0, 0, 0)
    dbf = struct.pack("<4BIHH20x", 3, 126, 1, 1, len(widths), 65, 6) + b"ROD_W".ljust(11, b"\0") + b"N" + bytes(4) + bytes([5, 1]) + bytes(14) + b"\r"
    return {".shp": head(len(shp)) + shp, ".shx": head(len(shx)) + shx, ".dbf": dbf + b"".join(b" " + f"{w:5.1f}".encode() for w in widths) + b"\x1a"}


def packed(files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return out.getvalue()


def test_nested(tmp_path, monkeypatch):
    monkeypatch.setenv("RST_TMP", str(tmp_path))
    inner = packed({f"一/C_1{e}": d for e, d in shapefile([4.5, 6.0]).items()} | {"other.dbf": b"x"})
    (tmp_path / "a.zip").write_bytes(packed({"in.zip": inner} | {f"C_2{e}": d for e, d in shapefile([3.2]).items()}))
    con = duckdb.connect()
    con.execute("install spatial; load spatial")
    nested_shapes.prepare(con, {"id": "t", "shapes": {"archives": ["a.zip"], "file": "C_*.shp"}}, "JP", pathlib.Path(tmp_path))
    rows = con.execute("select row_no, ROD_W, ST_AsText(geom), area from raw order by file_no, row_no").fetchall()
    assert sorted(r[1] for r in rows) == [3.2, 4.5, 6.0] and {r[3] for r in rows} == {"JP"}
    again = con.execute("select r.ROD_W = a.fields['ROD_W']::double and ST_Equals(r.geom, ST_GeomFromText(a.line)) from raw r join again a using (file_no, row_no)").fetchall()
    assert again == [(True,)] * 3
