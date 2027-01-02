"""python -m rst.row_key <old.parquet> <new.parquet> <changes.csv>     a key for every row, and what became of the keys of the edition before; see ROW-KEY.md

`rst.release build` calls keyed() for every table, and take_over() for every table that differs from the one in the edition before. mint() makes a key from the row alone. carry() lets a row of a new edition keep the key of the old
row when both are the same stretch, so a key outlives a renumbered export and a line redrawn by a few meters. It compares two editions of ONE source and never looks at a road network.

What becomes of a key that is gone. Only the edition before is asked, no list of all keys ever given. A key that is not in it can come back in one way: a row says again, to the last letter and to 5 decimals of its line, what the
first row with that key said. Then mint() makes the same key again, and it means the same stretch. A row that comes back otherwise gets a new key. No new row ever gets a key that the edition before had on another row: it is
numbered on until it is free. Both hold for good, since each edition stays public and can be asked."""
import re, sys

DIGITS = 16   # hex digits: 64 bits. 8 were too few in crosswalk (its pull request 557)
NEAR = 10     # meters between the ends of a line and of the same line redrawn
BESIDE = 20   # meters: a line counts as lying on another up to here
SHARE = 0.8   # of each line that has to lie beside the other
POINT = 100   # meters a counting point may move
# What a row is about: a place at the publisher, a direction and a condition. Not the value and not source_record_id. The parts go into a JSON array, because joined text is ambiguous.
PLACE = ("route_id", "route_from", "route_to")
ABOUT = ("direction", "applies_when")
SAID = {"direction": "coalesce({}, 'unknown')"}  # a released table has the word where the one in out/ may have nothing, and carry() has to see that they are the same
FAMILY = {"us_fhwa_hpms_2024_traffic": "us_fhwa_hpms"}  # where taking the year out of the id is not enough
ALIKE = ("source_record_id", "road_name", "county", "length_source_m")  # what two rows without a line have to share, beside the place, to be the same one, where several rows give the same place
OWN = ("n", "minted", "statement", "twins", "other")  # columns that mint() adds for carry() and that no table is written with
ALSO = {"sk_ssc_speed_limits": "extra->>'side'", "sk_ttsk_scitanie_2015": "extra->>'direction_code'", "sk_ttsk_scitanie_2022_2023": "extra->>'direction_text'"}  # the direction, where our column does not tell the two apart


def family(source):
    """The name that a source keeps from edition to edition: its id without years."""
    return FAMILY.get(source) or re.sub(r"_20\d\d(?:_20\d\d|_plus)?(?=_|$)", "", source)


def keyed(con, src, out, source, value):
    """SQL of `src`, a released part of a table of ours, in its order and with row_key; makes the temp table `out`. value: SQL of the table's value.
    A key stands once in a table. The same road in two years of HPMS, which are two tables of one edition, has one key in both."""
    have = [c for c, *_ in con.execute(f"describe select * from {src}").fetchall()]
    lacks = {c: f"null::{t} as {c}" for c, t in (("applies_when", "varchar"), ("geometry", "geometry")) if c not in have}
    con.execute("set preserve_insertion_order=true")
    mint(con, f"select {', '.join(['*', f'{value} as value', *lacks.values()])} from {src}", out, family(source), ALSO.get(source))
    return f"(select * exclude ({', '.join([*OWN, 'value', *lacks])}) from {out} order by n)"


def published(con, released, out, source):
    """Temp table `out`, for carry(), from a table of an older edition in its released form: `released` is SQL that can stand after `from`. It has the keys that were given then, and in `minted` those that its rows would get today."""
    from . import attributes, overture_form
    con.execute(f"create or replace temp view released_ as select * from {released}")
    con.execute(f"create or replace temp view before_ as select row_key as given, {overture_form.back(con, 'released_').removeprefix('select ')}")
    have = {c for c, *_ in con.execute("describe before_").fetchall()}
    values = next(([c] for c in ("speed_limit", "aadt", "mean_speed") if c in have), [a for a in attributes.ATTRIBUTES if a in have] + [attributes.in_extra("width_class")])
    lacks = [f"null::{t} as {c}" for c, t in (("applies_when", "varchar"), ("geometry", "geometry")) if c not in have]
    kept = [c for c in ("source_record_id", *PLACE, *ABOUT, *ALIKE, "year", "extra", "geometry", "given") if c in have]
    con.execute("set preserve_insertion_order=true")
    mint(con, f"select {', '.join([*kept, f"coalesce({', '.join(f'{v}::varchar' for v in values)}) as value" if len(values) > 1 else f'{values[0]} as value', *lacks])} from before_", out, family(source), ALSO.get(source))
    con.execute(f"update {out} set row_key = given")


def take_over(con, released, new, source):
    """Lets the rows of `new`, a table that keyed() made, keep the keys that they have in `released`, the same table in the edition before. Returns SQL for its row_changes: row_key, change, how, record_before, record_now."""
    published(con, released, "before_keys", source)
    carry(con, "before_keys", new)
    return f"""select row_key, case when b.n is null then 'gone' when o.n is null then 'added' else 'carried' end as change, c.how, o.source_record_id as record_before, b.source_record_id as record_now
        from before_keys o full join {new} b using (row_key) left join carried c on c.new_n = b.n where o.n is null or b.n is null or c.how <> 'same'"""


def mint(con, rows, out, source, also=None):
    """Temp table `out`: `rows` (a table or query with the columns above, geometry, year, value and source_record_id) plus row_key and OWN: n, the row's number; minted, the key made here, which stays when carry() gives the
    row another; statement, what the key is made from; twins, how many rows say the same; other, what `also` gives. `source` is the name that stays the same from
    edition to edition, us_fhwa_hpms and not us_fhwa_hpms_2025. Rows that say the same thing about the same line are told apart by year, value and record id, and numbered.
    also: SQL for one more thing that a row is about."""
    parts = ", ".join([*(SAID.get(c, "{}").format(f"r.{c}::varchar") for c in PLACE + ABOUT), *([f"({also})::varchar"] if also else [])])
    corner = "(round(ST_XMin(geometry), 5) + 0.0)::varchar, (round(ST_YMin(geometry), 5) + 0.0)::varchar"   # lines under a meter are empty at this precision, and all alike
    # In two steps, because DuckDB makes all of a query with one thread that has a row_number() over (). After a join only that keeps the order
    from .convert import has_join
    count, n = ("row_number() over () as n, ", "") if has_join(con, f"select * from ({rows}) r") else ("", ", rowid + 1 as n")
    con.execute(f"""create or replace temp table said_ as select *, {count}to_json([$source, {parts}, {corner}, md5(ST_AsWKB(ST_ReducePrecision(geometry, 0.00001)))])::varchar as said from ({rows}) r""", {"source": source})
    con.execute(f"""create or replace temp table {out} as with k as (select *{n} from said_),
        t as (select *, row_number() over (partition by said order by year, value, source_record_id) as nth from k)
        select * exclude (said, nth), left(md5(said || if(nth > 1, '#' || nth, '')), {DIGITS}) as row_key, row_key as minted, md5(said) as statement, count(*) over (partition by said) as twins, ({also or 'null'})::varchar as other from t""")
    con.execute("drop table said_")
    n, keys = con.execute(f"select count(*), count(distinct row_key) from {out}").fetchall()[0]
    if n != keys:
        raise ValueError(f"{source}: {n - keys} keys stand on two rows")   # never drop a row for it: crosswalk lost 95% of a table that way (its pull request 300)


# A direction that we take back or read more carefully is no other stretch: the word now, and the words it may have been. Never the other way round: a direction that is new says more than before.
WITHDRAWN = {"unknown": ("forward", "backward", "both", "one_way"), "one_way": ("forward", "backward", "both")}


def carry(con, old, new):
    """Both come from mint(); `old` may have keys from earlier carries. Changes row_key in `new` and leaves the temp table `carried` (old_n, new_n, how). A row keeps its key when
      same        nothing it is about has changed,
      direction   its direction says less than before or was corrected to one way (WITHDRAWN), the publisher's record id and the condition are the same, on one row in each edition, and the lines lie beside each other; without lines the place has to be the same too,
      reference   the publisher's place, direction and condition are the same, on one row in each edition, and the lines lie beside each other,
      drawing     both ends are within 10 m, the length within 5%, the lines lie beside each other, direction and condition the same, and there is one such row in each edition.
    Two candidates are no candidate. Everything else gets a new key, also when the publisher uses an old reference for another stretch.
    Rows that say the same are only numbered, by year, value and record id, and a new value can change their order. On one line that does no harm. Rows without a line can lie anywhere on their road: they keep a key only if the
    columns of ALIKE are the same too (Japan's census has 5 sections for each route number, and no lines)."""
    m = "* 111320"
    flat = "ST_Affine({g}, cos(radians(ST_Y(a.p))) * 111320, 0, 0, 111320, 0, 0)"
    for side, t in (("a", old), ("b", new)):
        con.execute(f"""create or replace temp table _{side} as select *, case when d = 1 then ST_Length_Spheroid(geometry) else 0 end as len,
                case when l is null then ST_PointOnSurface(geometry) else ST_StartPoint(l) end as p, case when l is null then ST_PointOnSurface(geometry) else ST_EndPoint(l) end as q
            from (select *, case when ST_GeometryType(geometry) = 'LINESTRING' then geometry when d = 1 and ST_GeometryType(ST_LineMerge(geometry)) = 'LINESTRING' then ST_LineMerge(geometry) end as l
            from (select n, row_key, {', '.join(PLACE)}, hash({SAID['direction'].format('direction')}, applies_when, other) as about, source_record_id as rid, {SAID['direction'].format('direction')} as way, hash(applies_when, other) as rest, geometry, ST_Dimension(geometry) as d, false as done from {t} where geometry is not null and not ST_IsEmpty(geometry)))""")
    both = [c for c in ALIKE if all(c in {x for x, *_ in con.execute(f"describe {t}").fetchall()} for t in (old, new))]
    lost = "(geometry is null or ST_IsEmpty(geometry)) and twins > 1"   # nobody can say which of them is which by the place alone
    con.execute(f"""create or replace temp table carried as select a.n as old_n, b.n as new_n, 'same' as how from (select n, minted from {old} where not ({lost})) a join (select n, minted from {new} where not ({lost})) b using (minted)""")
    alike = lambda t: f"select n, statement, hash({', '.join(both)}) as alike from {t} where geometry is null or ST_IsEmpty(geometry) qualify count(*) over (partition by statement, hash({', '.join(both)})) = 1"
    con.execute(f"insert into carried select a.n, b.n, 'same' from ({alike(old)}) a join ({alike(new)}) b using (statement, alike) where a.n not in (select old_n from carried) and b.n not in (select new_n from carried)")

    def settle():
        con.execute("update _a set done = true where n in (select old_n from carried)")
        con.execute("update _b set done = true where n in (select new_n from carried)")

    settle()
    LESS = "(" + " or ".join(f"(x.way in ({', '.join(map(repr, was))}) and y.way = '{now}')" for now, was in WITHDRAWN.items()) + ")"
    # without a line there is no stretch to compare, so record id, place, condition and what ALIKE has must all be the same
    bare = lambda t, more="": f"""select source_record_id as rid, hash({', '.join([*PLACE, 'applies_when', 'other', *both])}) as rest, any_value(n) as n, any_value({SAID['direction'].format('direction')}) as way
        from {t} where source_record_id is not null and (geometry is null or ST_IsEmpty(geometry) {more}) group by all having count(*) = 1"""
    con.execute(f"""insert into carried select x.n, y.n, 'direction' from ({bare(old)}) x join ({bare(new)}) y using (rid, rest)
        where {LESS} and x.n not in (select old_n from carried) and y.n not in (select new_n from carried)""")
    # A line from a point to the same point goes out as no shape. So the old edition has none, and the new row, which still has its point here, gets another key from mint(). They are the same if all but the shape says so
    con.execute(f"""insert into carried select x.n, y.n, 'reference' from ({bare(old)}) x join ({bare(new, "or ST_Length(geometry) = 0")}) y using (rid, rest)
        where x.way = y.way and x.n not in (select old_n from carried) and y.n not in (select new_n from carried)""")
    # two halves of a roundabout have the same ends and the same length, so the ends alone will not do
    beside = f"case when d = 0 then ST_Distance(ga, gb) <= {POINT} else ST_Length(ST_Intersection(ga, ST_Buffer(gb, {BESIDE}))) >= {SHARE} * ST_Length(ga) and ST_Length(ST_Intersection(gb, ST_Buffer(ga, {BESIDE}))) >= {SHARE} * ST_Length(gb) end"
    con.execute(f"""insert into carried with
        one_a as (select rid, rest, any_value(n) as n, any_value(way) as way from _a where not done and rid is not null group by all having count(*) = 1),
        one_b as (select rid, rest, any_value(n) as n, any_value(way) as way from _b where not done and rid is not null group by all having count(*) = 1),
        pairs as (select a.n as old_n, b.n as new_n, a.d, {flat.format(g='a.geometry')} as ga, {flat.format(g='b.geometry')} as gb
            from one_a x join one_b y on x.rid = y.rid and x.rest = y.rest and {LESS} join _a a on a.n = x.n join _b b on b.n = y.n where a.d = b.d)
        select old_n, new_n, 'direction' from pairs where {beside}""")
    settle()
    con.execute(f"""insert into carried with
        one_a as (select route_id, route_from, route_to, about, any_value(n) as n from _a where route_id is not null group by all having count(*) = 1),
        one_b as (select route_id, route_from, route_to, about, any_value(n) as n from _b where route_id is not null group by all having count(*) = 1),
        pairs as (select a.n as old_n, b.n as new_n, a.d, {flat.format(g='a.geometry')} as ga, {flat.format(g='b.geometry')} as gb
            from one_a x join one_b y on x.route_id = y.route_id and x.route_from is not distinct from y.route_from and x.route_to is not distinct from y.route_to and x.about = y.about
            join _a a on a.n = x.n join _b b on b.n = y.n where not a.done and not b.done and a.d = b.d)
        select old_n, new_n, 'reference' from pairs where {beside}""")
    settle()
    cell = 0.0002   # degrees; more than 10 m of longitude up to 63 degrees north, so nearer the poles a few rows get a new key that could have kept theirs
    con.execute(f"""insert into carried with around as (select b.*, floor(ST_X(p) / {cell})::int + dx as cx, floor(ST_Y(p) / {cell})::int + dy as cy from _b b, unnest([-1, 0, 1]) x(dx), unnest([-1, 0, 1]) y(dy)),
        near as (select a.n as old_n, b.n as new_n, a.done or b.done as done from _a a join around b on floor(ST_X(a.p) / {cell})::int = b.cx and floor(ST_Y(a.p) / {cell})::int = b.cy and a.about = b.about and a.d = b.d
            where abs(a.len - b.len) <= 0.05 * a.len + 0.01 and sqrt(pow((ST_X(a.p) - ST_X(b.p)) * cos(radians(ST_Y(a.p))), 2) + pow(ST_Y(a.p) - ST_Y(b.p), 2)) {m} <= {NEAR}
            and sqrt(pow((ST_X(a.q) - ST_X(b.q)) * cos(radians(ST_Y(a.p))), 2) + pow(ST_Y(a.q) - ST_Y(b.q), 2)) {m} <= {NEAR}),
        counted as (select *, count(*) over (partition by old_n) as i, count(*) over (partition by new_n) as j from near),
        pairs as (select old_n, new_n, a.d, {flat.format(g='a.geometry')} as ga, {flat.format(g='b.geometry')} as gb from counted join _a a on a.n = old_n join _b b on b.n = new_n where i = 1 and j = 1 and not counted.done)
        select old_n, new_n, 'drawing' from pairs where {beside}""")
    con.execute(f"update {new} set row_key = o.row_key from carried c join {old} o on o.n = c.old_n where c.new_n = {new}.n and {new}.row_key <> o.row_key")
    fresh = f"{new}.n not in (select new_n from carried)"
    for again in range(2, 100):  # a new row must not get a key that the edition before had elsewhere, or that another row has got here
        taken = con.execute(f"""update {new} set row_key = left(md5(minted || '#' || {again}), {DIGITS}) where {fresh} and (row_key in (select row_key from {old})
            or row_key in (select row_key from {new} group by 1 having count(*) > 1))""").fetchone()[0]
        if not taken:
            break
    twice = con.execute(f"select count(*) - count(distinct row_key) from {new}").fetchall()[0][0]
    if twice:
        raise ValueError(f"{twice} keys stand on two rows")


def changes(con, old, new):
    """One row per key of either edition: added, removed, changed (value), moved (reference or drawing, value or not), unchanged. Call after carry()."""
    return con.sql(f"""select row_key, case when o.n is null then 'added' when b.n is null then 'removed' when c.how <> 'same' then 'moved' when o.value is distinct from b.value then 'changed' else 'unchanged' end as change,
            c.how, o.value as value_before, b.value as value_now, o.source_record_id as record_before, b.source_record_id as record_now
        from {old} o full join {new} b using (row_key) left join carried c on c.old_n = o.n order by row_key""")


def table(con, path):
    cols = [r[0] for r in con.execute("describe select * from read_parquet($p)", {"p": str(path)}).fetchall()]
    value = next((c for c in ("speed_limit", "aadt", "mean_speed") if c in cols), None)
    if not value:
        raise SystemExit(f"{path}: no single value to compare; the prototype reads speed_limits, traffic and observed_speeds")
    return f"select source_id, source_record_id, {', '.join(PLACE)}, direction, {'applies_when' if 'applies_when' in cols else 'null::varchar as applies_when'}, year, {value} as value, geometry from read_parquet('{path}')"


def main(old, new, out):
    from . import convert
    con = convert.connect()
    for name, path in (("old_rows", old), ("new_rows", new)):
        mint(con, table(con, path), name, "source")   # both files are editions of one source, so any fixed name does for a comparison
    carry(con, "old_rows", "new_rows")
    con.execute(f"create temp table said_ as {changes(con, 'old_rows', 'new_rows').sql_query()}")
    con.execute("copy said_ to $p (header, delimiter ',')", {"p": str(out)})
    return con.execute("select change, how, count(*) from said_ group by all order by 3 desc, 1, 2").fetchall()


if __name__ == "__main__":
    print(main(*sys.argv[1:4]))
