"""Says which county a line lies in, for a source that does not name it. For a config with `converter: rst.outline` and
outlines: {read: SQL of code and geom, line: the column with the line}.

`raw` gets a column `outline`: the code of the outline that holds the middle of the line, or of the nearest one if none does (coast, islands). Near a border it can be
the neighbour, as far as the outlines are drawn coarsely, so the config has to say how good they are."""
from . import checked
from .convert import place


def prepare(con, cfg, area, folder):
    o = cfg["outlines"]
    line = checked.name(o["line"], f"{cfg.get('id')}: line of outlines")
    con.execute("create or replace temp table outlined as select row_number() over () as row_, * from raw")
    con.execute(f"create or replace temp table outline_areas as select code, geom from ({place(o['read'], cfg, area, folder)})")
    con.execute("create or replace temp table outline_tiles as select code, unnest(ST_Dump(ST_Subdivide(geom, 64))).geom as tile from outline_areas")
    con.execute(f"create or replace temp table outline_points as select row_, ST_LineInterpolatePoint((ST_Dump({line}))[1].geom, 0.5) as point from outlined where not ST_IsEmpty({line})")
    con.execute("create or replace temp table outline_of as select row_, min(code) as code from outline_points join outline_tiles on ST_Intersects(point, tile) group by row_")
    con.execute("insert into outline_of select row_, arg_min(code, ST_Distance(point, geom)) from (select * from outline_points where row_ not in (select row_ from outline_of)), outline_areas group by row_")
    con.execute("create or replace temp view raw as select o.* exclude (row_), code as outline from outlined o left join outline_of using (row_)")
