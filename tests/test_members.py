import io, zipfile

import brotli
import duckdb

from rst import members


def test_table_in_a_zip_in_a_zip(tmp_path):
    inner, outer = io.BytesIO(), tmp_path / "XX" / "outer.zip"
    outer.parent.mkdir()
    with zipfile.ZipFile(inner, "w") as z:
        z.writestr("t.csv", "cesta;ime\r\n1;Đurmanec\r\n2;Žepče\r\n".encode("cp1250"))
    with zipfile.ZipFile(outer, "w") as z:
        z.writestr("inner.zip", inner.getvalue())
    cfg = {"members": {"t": {"path": ["outer.zip", "inner.zip", "t.csv"], "encoding": "cp1250"}},
           "from_members": "select ime from t where cesta = '2'", "areas": {"XX": None}}
    con = duckdb.connect()
    members.prepare(con, cfg, "XX", outer.parent)
    assert con.execute("select ime, area from raw").fetchall() == [("Žepče", "XX")]
    members.check_table(con, cfg, ["XX"], tmp_path, tmp_path)
    assert con.execute("select count(*) from t").fetchone() == (2,)


def test_geojson_in_a_packed_script(tmp_path):
    script = 'var roads = {"type":"FeatureCollection","features":[{"properties":{"via":"A-5","n":"7"},"geometry":{"type":"Point","coordinates":[1,2]}},'\
             '{"properties":{"via":"Ñ-1","n":"NULL"},"geometry":{"type":"Point","coordinates":[3,4]}}]};\n'
    (tmp_path / "ES").mkdir()
    (tmp_path / "ES" / "roads.js").write_bytes(brotli.compress(script.encode()))
    cfg = {"members": {"roads": {"path": ["roads.js"], "compression": "br", "geojson": True}},
           "from_members": "select f.properties.via as via, f.geometry.coordinates[1] as x from roads"}
    con = duckdb.connect()
    members.prepare(con, cfg, "ES", tmp_path / "ES")
    assert con.execute("select via, x, area from raw order by x").fetchall() == [("A-5", 1, "ES"), ("Ñ-1", 3, "ES")]
