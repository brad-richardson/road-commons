"""Every row once, with the county that holds its middle, or the nearest."""
from rst import convert, outline


def test_county_of_a_line():
    con = convert.connect()
    con.execute("""create temp view raw as select id, ST_GeomFromText(wkt) as line from (values ('in A', 'LINESTRING (0.1 0.5, 0.2 0.5)'), ('mostly B', 'LINESTRING (0.9 0.5, 1.5 0.5)'),
        ('on the border', 'LINESTRING (1 0.2, 1 0.4)'), ('at sea', 'LINESTRING (2.5 0.5, 2.6 0.5)'), ('nowhere', 'LINESTRING EMPTY'), ('in A', 'LINESTRING (0.1 0.5, 0.2 0.5)')) as t(id, wkt)""")
    cfg = {"id": "x", "areas": {"XX": None}, "outlines": {"line": "line", "read": "select * from (values ('A', ST_MakeEnvelope(0, 0, 1, 1)), ('B', ST_MakeEnvelope(1, 0, 2, 1))) as t(code, geom)"}}
    outline.prepare(con, cfg, "XX", None)
    assert sorted(con.execute("select id, outline from raw").fetchall(), key=str) == sorted([("in A", "A"), ("in A", "A"), ("mostly B", "B"), ("on the border", "A"), ("at sea", "B"), ("nowhere", None)], key=str)
