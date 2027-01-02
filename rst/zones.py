"""Lays limits published as zones over the lines of a road network. For a config with `converter: rst.zones` and
overlay: {crs, roads: SQL of road and line, zones: SQL of zone, value and area, near_m, select: SQL of the columns to go on with}.

`select` reads `zone_pieces`: road, zone, value, the line, from_m and to_m along the road, `whole` (the zone holds the whole line, which
stays as published) and `along_border` (most of the piece runs within near_m of a zone with another value). Zones and roads are drawn by
different people, so there the limit may be the neighbour's. `zone_gaps` has the metres of each road, and those that lie in no zone."""
from . import checked
from .convert import lit, place

SAME = 0.05  # metres: ends that close are one place


def overlay(con, near_m=10, vertices=256):
    """zone_roads(road, line) and zone_areas(zone, value, area), in metres -> zone_pieces, zone_gaps."""
    near = float(near_m)
    con.execute(f"create or replace temp table zone_tiles as select zone, value, unnest(ST_Dump(ST_Subdivide(area, {int(vertices)}))).geom tile from zone_areas")
    con.execute("""create or replace temp table zone_lines as select row_number() over () n, road, part, line, ST_Length(line) m from (
        select road, d.path[1] part, d.geom line from (select road, unnest(ST_Dump(line)) d from zone_roads where not ST_IsEmpty(line))) where ST_Length(line) > 0""")
    con.execute("""create or replace temp table zone_hits as select l.n, t.zone, t.value, l.m, l.line, t.tile, ST_Contains(t.tile, l.line) as inside
        from zone_lines l join zone_tiles t on ST_Intersects(l.line, t.tile)""")
    # Where a tile holds only a part, the ends of the part are looked up along the line. On a line that meets itself they can be found at the
    # wrong place: then the lengths differ, and the part is kept as it was cut, without from_m and to_m.
    con.execute(f"""create or replace temp table zone_parts as with cut as (
            select n, zone, value, m, line, unnest(ST_Dump(ST_CollectionExtract(ST_Intersection(line, tile), 2))).geom part from zone_hits where not inside),
        ends as (select *, ST_Length(part) long, m * ST_LineLocatePoint(line, ST_StartPoint(part)) a, m * ST_LineLocatePoint(line, ST_EndPoint(part)) b,
            ST_Distance(ST_StartPoint(line), ST_EndPoint(line)) < {SAME} ring from cut),
        fixed as (select * replace (if(ring and b <= a and b < {SAME}, m, b) as b) from ends where long > 0)
        select n, zone, value, least(a, b) a, greatest(a, b) b, abs(abs(b - a) - long) < {SAME} as sure, long, part from fixed
        union all select n, zone, min(value), 0.0, min(m), true, min(m), null from zone_hits where inside group by n, zone""")
    con.execute(f"""create or replace temp table zone_spans as
        with s as (select *, coalesce(a > max(b) over (partition by n, zone order by a, b rows between unbounded preceding and 1 preceding) + {SAME}, false) as gap from zone_parts where sure),
        g as (select *, count(*) filter (gap) over (partition by n, zone order by a, b rows unbounded preceding) k from s)
        select n, zone, min(value) value, min(a) a, max(b) b, null::geometry part from g group by n, zone, k
        union all select n, zone, value, a, b, part from zone_parts where not sure""")
    con.execute(f"""create or replace temp table zone_cut as select row_number() over () p, road, l.part line_part, zone, value, if(s.part is null, a, null) from_m, if(s.part is null, b, null) to_m,
            s.part is null and a < {SAME} and b > m - {SAME} as whole,
            case when s.part is not null then s.part when a < {SAME} and b > m - {SAME} then line else ST_LineSubstring(line, greatest(0, a / m), least(1, b / m)) end line
        from zone_spans s join zone_lines l using (n) where s.part is not null or b - a > {SAME}""")
    con.execute(f"""create or replace temp table zone_pieces as with spots as (select p, value, unnest([0.1, 0.3, 0.5, 0.7, 0.9]) share, line from zone_cut),
        points as (select p, share, value, ST_LineInterpolatePoint(line, share) point from spots),
        boxes as (select *, ST_MakeEnvelope(ST_X(point) - {near}, ST_Y(point) - {near}, ST_X(point) + {near}, ST_Y(point) + {near}) box from points),
        -- ST_Intersects has to stay the only condition: with any other, DuckDB compares every point with every tile
        near as (select p, count(distinct share) filter (t.value is distinct from boxes.value and ST_Distance(point, tile) <= {near}) k from boxes join zone_tiles t on ST_Intersects(box, tile) group by p)
        select zone_cut.*, coalesce(k, 0) >= 3 as along_border from zone_cut left join near using (p)""")
    con.execute("""create or replace temp table zone_gaps as with s as (select n, a, b, max(b) over (partition by n order by a, b rows between unbounded preceding and 1 preceding) reached from zone_spans),
        c as (select n, sum(greatest(0, b - greatest(a, coalesce(reached, 0))) order by a, b) covered from s group by n),
        loops as (select n, min(m) - ST_Length(ST_Difference(min(line), ST_Union_Agg(tile order by ST_AsWKB(tile)))) covered from zone_hits where n in (select n from zone_parts where not sure) group by n)
        select road, sum(m order by part) road_m, sum(greatest(0, m - coalesce(l.covered, c.covered, 0)) order by part) gap_m from zone_lines left join c using (n) left join loops l using (n) group by road""")
    for t in ("zone_tiles", "zone_hits", "zone_parts", "zone_spans", "zone_cut"):
        con.execute(f"drop table {t}")


def prepare(con, cfg, area, folder):
    o = cfg["overlay"]
    metres = lambda g: f"ST_Transform({g}, 'EPSG:4326', {lit(o['crs'])})"
    con.execute(f"create or replace temp table zone_roads as select road, {metres('line')} line from ({place(o['roads'], cfg, area, folder)})")
    con.execute(f"create or replace temp table zone_areas as select zone, value, {metres('area')} area from ({place(o['zones'], cfg, area, folder)})")
    overlay(con, checked.number(o.get("near_m", 10), f"{cfg.get('id')}: near_m of overlay"))
    con.execute(f"update zone_pieces set line = ST_Transform(line, {lit(o['crs'])}, 'EPSG:4326')")
    con.execute(f"create or replace temp view raw as select *, {lit(area)} as area from ({place(o['select'], cfg, area, folder)})")
