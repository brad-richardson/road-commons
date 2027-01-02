"""Two checks of a released table, made by overture_form.py: every row against Overture's own published model, and the way back to the table in out/.

    uv run --with overture-schema-theme-transportation==2.1.0 python -m rst.overture_check <old.parquet> <new.parquet>

A row is no Overture segment, so for the model it is dressed as one: a stand-in id, theme, type, version 0, class `unknown` and two invented connectors.
What passes is therefore the form of our columns, not a match. Our own words in `road_surface` count as the word of Overture's list that is nearest."""
import collections, json, sys

from . import overture_form as overture
from .convert import connect, lit

STAND_IN = {"theme": "transportation", "type": "segment", "subtype": "road", "class": "unknown", "version": 0,
            "connectors": [{"connector_id": "stand-in-a", "at": 0.0}, {"connector_id": "stand-in-b", "at": 1.0}]}
OVERTURES = ("names", "routes", "subclass", "speed_limits", "road_surface", "road_flags", "width_rules", "sources")


def in_their_words(c, v):
    """`road_surface` with the words that Overture's list lacks replaced by its own, so that the model still looks at all the rest of the row. Those without one are left out."""
    if c != "road_surface" or not v:
        return v
    return [r | {"value": overture.SURFACE[r["value"]]} for r in v if r["value"] in overture.SURFACE] or None


def without_nulls(x):
    if isinstance(x, dict):
        return {k: without_nulls(v) for k, v in x.items() if v is not None and v != {}}
    return [without_nulls(v) for v in x] if isinstance(x, list) else x


def model_errors(con, path, limit=None):
    """(rows read, {what is wrong: rows}) against overture.schema.transportation.RoadSegment."""
    from overture.schema.system.geometric import Geometry
    from overture.schema.transportation.segment import RoadSegment
    from pydantic import ValidationError
    have = overture.columns_of(con, f"read_parquet({lit(path)})")
    cols = [c for c in OVERTURES if c in have]
    cur = con.execute(f"select {', '.join(cols)}, {'ST_GeometryType(geometry)::varchar' if 'geometry' in have else 'null'} as kind from read_parquet({lit(path)}) {f'limit {limit}' if limit else ''}")
    line, wrong, n = Geometry.from_wkt("LINESTRING (0 0, 1 1)"), collections.Counter(), 0
    while rows := cur.fetchmany(20000):
        for *values, kind in rows:
            n += 1
            if kind != "LINESTRING":
                wrong[f"geometry: {kind}, and Overture takes only a LineString"] += 1
            try:
                RoadSegment.model_validate({"id": f"stand-in-{n}", "geometry": line, **STAND_IN, **without_nulls({c: w for c, v in zip(cols, values) if (w := in_their_words(c, v)) is not None})})
            except ValidationError as e:
                for x in e.errors():
                    wrong[f"{'.'.join(str(p) for p in x['loc'] if not isinstance(p, int))}: {x['msg']}"] += 1
    return n, dict(wrong)


def type_errors(con, path):
    """Columns of Overture's whose Parquet type is not the one in its release."""
    src = f"read_parquet({lit(path)})"
    want = {c: t for c, t, *_ in con.execute("describe select " + ", ".join(f"null::{t} as {c}" for c, t in overture.TYPES.items())).fetchall()}
    return {c: t for c, t in overture.columns_of(con, src).items() if c in want and t != want[c]}


def lost(con, old, new, where="true", area=None):
    """{column: rows that differ} between the old table and the one made back from the new file alone, row by row in the files' order.
    A direction that the old table leaves empty is `unknown` in the new one, and that counts as the same.
    where, area: for a file that has only a part of the old table."""
    con.execute("set preserve_insertion_order=true")
    a = f"(select *{f' replace ({lit(area)} as area)' if area else ''}, row_number() over () - 1 as file_row_number from read_parquet({lit(old)}) where {where})"
    b = f"read_parquet({lit(new)}, file_row_number=true)"
    have = overture.columns_of(con, f"read_parquet({lit(old)})")
    made = overture.back(con, f"read_parquet({lit(new)})")
    if gone := set(have) - set(overture.columns_of(con, f"({made})")):
        return {c: "column missing" for c in gone}
    made = made.replace(f"from read_parquet({lit(new)})", f", file_row_number from {b}")
    same = lambda c: f"(ST_AsWKB(o.{c}) is not distinct from ST_AsWKB(n.{c}) or n.{c} is null and list_contains(o.flags, 'geometry_missing'))" if c == "geometry" else "coalesce(o.direction, 'unknown') is not distinct from n.direction" if c == "direction" else f"o.{c}::varchar is not distinct from n.{c}::varchar"
    counts = con.execute(f"select count(*), {', '.join(f'count(*) filter (not ({same(c)}))' for c in have)} from {a} o full join ({made}) n using (file_row_number)").fetchone()
    return {"rows": counts[0]} | {c: k for c, k in zip(have, counts[1:]) if k}


if __name__ == "__main__":
    con, (old, new) = connect(), sys.argv[1:3]
    n, wrong = model_errors(con, new)
    print(json.dumps({"rows": n, "types_that_differ": type_errors(con, new), "model": wrong, "round_trip": lost(con, old, new)}, indent=1, ensure_ascii=False))
