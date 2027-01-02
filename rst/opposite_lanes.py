"""uv run python -m rst.opposite_lanes <released road_attributes.parquet> ...

Lanes on the other side of divided roads (`road_type` = `non_inventory_direction`), against the nearest inventory line of the same road number and class within 60 m.
A publisher that fills this side in by copying gives it the total of both sides, or one number everywhere. So `lane_count` may stand there only where the comparison
shows that it is the side's own: half of the total. For `release check`: `problems(con, file)` gives the reasons why a table fails, an empty list if it is good."""
import sys

from .offline import NO_HTTP

NEAR = 60          # meters from the middle of the stretch to the inventory line
ENOUGH = 100       # stretches with an inventory line of four lanes or more beside them; with fewer nothing is shown
TOO_FEW = "stretches can be compared"  # in the text about a table that shows nothing; own_lanes in release_known.yaml may answer it
MANY = 30          # of six lanes or more, or of two and three: there half of the total differs from a 2 that stands everywhere
HALF = .75
FEW = 10           # so many rows with a number are let pass (Kentucky has three)


def compared(con, file, lanes="lane_count", ref="routes[1].ref", src=None):
    """{total lanes, "2-3", "4+" or "6+": (stretches, share with the same number, share with half)} of the rows of the other side that have a number. src: SQL of the table, if it is in no file yet."""
    f = src or "read_parquet('" + str(file).replace("'", "''") + "')"
    if con.execute(f"select count(*) from {f} where road_type = 'non_inventory_direction' and {lanes} is not null").fetchone()[0] <= FEW:
        return None
    rows = con.execute(f"""with a as (select {ref} ref, functional_class class, road_type, {lanes} n, geometry g from {f}
          where {lanes} is not null and road_type in ('two_way', 'non_inventory_direction') and ST_GeometryType(geometry) = 'LINESTRING'),
        flat as (select median(ST_Y(ST_StartPoint(g))) lat from a),   -- meters, good enough for {NEAR} of them
        b as (select row_number() over () k, a.* exclude g, ST_Affine(g, 111320 * cos(radians(lat)), 0, 0, 110574, 0, 0) g from a, flat),
        o as (select *, ST_LineInterpolatePoint(g, .5) p from b where road_type = 'non_inventory_direction'), i as (select * from b where road_type = 'two_way'),
        pairs as (select any_value(o.n) n, arg_min(i.n, ST_Distance(o.p, i.g)) total from o join i on ST_DWithin(o.p, i.g, {NEAR}) and i.class = o.class and (i.ref = o.ref or o.ref is null) group by o.k)
        select greatest(least(total, 6) // 2 * 2, 2) floor, count(*), count(*) filter (n = total), count(*) filter (n in (total // 2, (total + 1) // 2)) from pairs group by 1""").fetchall()
    add = lambda low, high: tuple(sum(r[k] for r in rows if low <= r[0] <= high) for k in (1, 2, 3))
    return {k: (n, same / max(n, 1), half / max(n, 1)) for k, *ends in (("2-3", 2, 2), ("4+", 4, 6), ("6+", 6, 6)) for n, same, half in [add(*ends)]}


def problems(con, file, **names):
    if (found := compared(con, file, **names)) is None:
        return []
    (n, same, half), (n6, _, half6), (n2, same2, _) = found["4+"], found["6+"], found["2-3"]
    if n < ENOUGH:
        return [f"lane_count stands on the other side of divided roads, and only {n} {TOO_FEW}; {ENOUGH} are needed to show that it is the side's own"]
    if half < HALF:
        return [f"lane_count on the other side of divided roads is the total of both sides on {same:.0%} of {n} stretches, and half of it on {half:.0%}"]
    if n6 >= MANY and half6 < HALF:
        return [f"lane_count on the other side of divided roads does not follow the total: where that is 6 or more it is half on {half6:.0%} of {n6} stretches"]
    if n2 >= MANY and same2 > .5:
        return [f"lane_count on the other side of divided roads does not follow the total: where that is 2 or 3 it is the same on {same2:.0%} of {n2} stretches"]
    return []


def answered(text, source, known):
    """Whether own_lanes in release_known.yaml says why a table that shows nothing (TOO_FEW) may stay. No other finding can be answered there."""
    return TOO_FEW in text and any(k["source"] == source and (k.get("reason") or "").strip() for k in known.get("own_lanes") or [])


if __name__ == "__main__":
    import duckdb
    con, bad = duckdb.connect(config={"geometry_minimum_shredding_size": -1}), 0
    con.execute(NO_HTTP + "install spatial; load spatial; set threads = 3; set memory_limit = '4GB'")
    for file in sys.argv[1:]:
        for text in problems(con, file):
            bad += 1
            print(f"{file}: {text}", flush=True)
    sys.exit(f"{bad} of {len(sys.argv) - 1} tables fail" if bad else 0)
