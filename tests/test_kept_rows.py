"""Which rows stay beside another source: areas/kept_rows.py on two small tables."""
import importlib.util, sys

from test_overlaps import EAST, LAT, NORTH, O, ROOT, duckdb  # noqa: F401  O is a fixture


def test_a_row_stays_unless_half_of_it_has_a_value_there(O, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setitem(sys.modules, "overlaps", O); monkeypatch.setattr(O.lines, "DATA", tmp_path)
    spec = importlib.util.spec_from_file_location("kept_rows", ROOT / "areas/kept_rows.py"); K = importlib.util.module_from_spec(spec); spec.loader.exec_module(K)
    con = duckdb.connect(); con.execute("load spatial")

    def table(name, rows):
        """rows: (id, from, to, metres north, volume), metres along the road"""
        path = tmp_path / name / "traffic/XX.parquet"; path.parent.mkdir(parents=True)
        con.execute("copy (" + " union all ".join(f"""select '{i}' source_record_id, ST_GeomFromText('LINESTRING({5 + a * EAST} {LAT + y * NORTH}, {5 + b * EAST} {LAT + y * NORTH})') geometry, 'both' direction,
            null::varchar road_type, null::varchar functional_class, 2025 as year, []::varchar[] flags, {v}::double aadt, 'counted' basis""" for i, a, b, y, v in rows) + f") to '{path}'")
    table("a", [("gone", 0, 1000, 0, 100), ("most", 1000, 2000, 0, 100), ("least", 3000, 5000, 0, 100), ("far", 0, 1000, 500, 100), ("no value there", 6000, 7000, 0, 100), ("not asked", 0, 1000, 3, 100), ("empty", 0, 1000, 0, "null")])
    table("b", [("1", 0, 1700, 2, 900), ("2", 3000, 3600, 2, 900), ("3", 6000, 7000, 2, "null")])
    rule = {"id": "b", "why": "x", "keep": "source_record_id = 'not asked'", "keep_rows": True, "kept": "y"}
    stay, line = K.rows_that_stay(con, "a", tmp_path / "a", "XX", "traffic", rule, "b/traffic/XX.parquet")
    assert stay == ["far", "least", "no value there"] and (line["rows"], line["rows_against"], line["rows_looked_at"], line["rows_kept"]) == ("7", "3", 5, 3)
    assert [abs(line[k] - v) < 0.11 for k, v in (("km_looked_at", 6), ("km_kept", 4), ("km_lost", 0.3), ("km_twice", 0.6))] == [True] * 4  # points are 100 m apart
