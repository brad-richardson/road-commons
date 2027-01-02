"""Netherlands: which limits differ from the general limit, once built-up areas and motorways are known? Reads the converted limits (never changes them) and two more
files of the same publisher: 002-KOM_BORDEN (stretches inside built-up areas in the sense of the road traffic act) and 034-WEG_CATV2 (kind of road), both by section number and metres.

    uv run --with duckdb built_up/netherlands.py <converted nl_wkd_maximumsnelheden.parquet> <KOM_BORDEN.csv> <WEG_CATV2.csv> <out.parquet>

One row out for each piece of a section on which nothing changes. Where the two directions have rows of their own, each counts half, so km are km of road (each side of a divided road is a section of its own).
"""
import sys

import duckdb

limits, kom, kinds, out = sys.argv[1:]
db = duckdb.connect(config={"geometry_minimum_shredding_size": -1})
db.execute("set threads = 3; set memory_limit = '4GB'")
db.execute(f"set temp_directory = '{out}.tmp'")
db.execute("""create table lim as select route_id::bigint id, route_from a, route_to b, direction, round(speed_limit_kmh)::int v, list_contains(flags, 'differs_from_general_limit') flagged,
        source_record_id rid, road_name, json_extract_string(extra, '$.municipality') town
    from read_parquet(?) where basis = 'unknown' and speed_limit_kmh is not null and applies_when is null and route_to > route_from""", [limits])
db.execute("create table kom as select WVK_ID::bigint id, KOM_VAN::double a, KOM_TOT::double b from read_csv(?, all_varchar = true) where KOM_TOT::double > KOM_VAN::double", [kom])
db.execute("create table kinds as select WVK_ID::bigint id, VAN::double a, TOT::double b, WEG_CAT kind from read_csv(?, all_varchar = true) where WEG_CAT in ('autosnelweg', 'autoweg')", [kinds])
db.execute("""create table cuts as select id, x, lead(x) over (partition by id order by x) y from (
    select distinct id, round(x, 2) x from (select id, unnest([a, b]) x from lim union all select id, unnest([a, b]) from kom semi join lim using (id) union all select id, unnest([a, b]) from kinds semi join lim using (id)))""")
db.execute("""create table pieces as
    with p as (select id, x, y, (x + y) / 2 m from cuts where y - x > 0.05),
    k as (select id, x, bool_or(true) inside from p join kom using (id) where m between kom.a and kom.b group by all),
    w as (select id, x, any_value(kind) kind from p join kinds using (id) where m between kinds.a and kinds.b group by all)
    select p.id, p.x, p.y, l.* exclude (id, a, b), coalesce(k.inside, false) inside, w.kind,
        1.0 / count(*) over (partition by p.id, p.x) share,
        case when w.kind = 'autosnelweg' then 130 when w.kind = 'autoweg' then 100 when k.inside then 50 else 80 end general
    from p join lim l on l.id = p.id and p.m between l.a and l.b left join k on k.id = p.id and k.x = p.x left join w on w.id = p.id and w.x = p.x""")
db.execute(f"copy pieces to '{out}' (format parquet)")


def km(when="true"):
    return f"coalesce(sum((y - x) * share) filter ({when}), 0) / 1000"


print("road | km | exactly the general limit | home zone, 15 | another | of these, not flagged today")
for r in db.execute(f"""select case kind when 'autosnelweg' then 'motorway' when 'autoweg' then 'expressway' else if(inside, 'other, inside', 'other, outside') end road,
        {km()}, {km('v = general')}, {km('v = 15')}, {km('v not in (general, 15)')}, {km('v not in (general, 15) and not flagged')} from pieces group by rollup (road) order by 2 desc""").fetchall():
    print(r[0] or "all", *(f"{x:,.0f}" for x in r[1:]), sep=" | ")
print("not flagged today though another, by road, general limit and value:")
for r in db.execute(f"select kind, inside, general, v, round({km()}) from pieces where v not in (general, 15) and not flagged group by all order by 5 desc").fetchall():
    print(*r, sep=" | ")
print("flagged today though the general one, km:", *db.execute(f"select {km('v = general and flagged')} from pieces").fetchone())
