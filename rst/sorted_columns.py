"""uv run python -m rst.sorted_columns [source ...]    looks in converted tables for a column that was sorted apart from its rows, and prints what it finds

A publisher can sort one column of a table and leave the others as they were. Every value is then a true value of some road, but not of the road beside it, so the usual tests see nothing. Missouri's
limits in HPMS 2025 look like that: by route number and begin point they rise from 15 to 70 mph with one exception.

The test puts the rows in the order of their routes, as text and as number, and looks at the places where the value changes from one row to the next. On real roads it goes up about as often as down, and it
changes far more often than there are different values. A sorted column goes one way, and has about one change for each value. A column is reported if
- it has at least VALUES different values, on at least ROUTES routes and ROWS rows,
- at most ONE_WAY of its changes go against the others, and
- it has at most PER_VALUE changes for each different value.
That stops the source in publish-check, and so in a release, until the table is left out in release_known.yaml (`leave_out`; rows left out there are not looked at), or the reason stands there under `sorted_columns`:
{source, area, theme, column, reason}. It does not see a column that was sorted within each route, shifted by a row, or sorted by the order in which the publisher keeps the rows if that is not the order of the routes."""
import pathlib, sys

from . import rules_file

REPO = pathlib.Path(__file__).resolve().parent.parent
VALUES, ROUTES, ROWS, ONE_WAY, PER_VALUE = 5, 20, 200, 0.15, 3  # of 987 columns and orders with that much in 108 sources, Missouri has 0.08 and the next 0.25 (two rows for each route)
PLACE = ("route_from", "route_to", "length_source_m", "length_m", "year", "speed_limit_kmh", "mean_speed_kmh")  # numbers that say where or when, and values that stand there twice
ORDERS = {"route as text": "route_id", "route as number": "try_cast(route_id as double)"}


def measure(con, table, without="false"):
    """[{column, order, rows, routes, values, changes, against}] of one converted table. against: how many changes go the rarer way. without: SQL for rows that a release leaves out."""
    table = "'" + str(table).replace("'", "''") + "'"
    kinds = {name: kind for name, kind, *_ in con.execute(f"describe select * from read_parquet({table})").fetchall()}
    if "route_id" not in kinds:
        return []
    out = []
    columns = [c for c, kind in kinds.items() if kind in ("DOUBLE", "SMALLINT", "INTEGER", "BIGINT") and c not in PLACE]
    for column in columns:
        for order, key in ORDERS.items():
            # a tie is broken by the record, not by the value: that would make a sorted column where there is none
            found = con.execute(f"""with t as (select {column} as v, route_id, {key} as k, route_from, source_record_id from read_parquet({table}) where {column} is not null and not coalesce(({without}), false)),
                  s as (select v, lag(v) over (order by k, route_id, route_from, source_record_id) as before from t where k is not null)
                select (select count(*) from t where k is not null), (select count(distinct route_id) from t where k is not null), count(distinct v), count(*) filter (v <> before), least(count(*) filter (v < before), count(*) filter (v > before)) from s""").fetchall()[0]
            out.append(dict(zip(("column", "order", "rows", "routes", "values", "changes", "against"), (column, order, *found))))
    return out


def is_sorted(r):
    return r["values"] >= VALUES and r["routes"] >= ROUTES and r["rows"] >= ROWS and r["against"] <= ONE_WAY * r["changes"] and r["changes"] <= PER_VALUE * r["values"]


def problems(source, files, con, repo=REPO):
    """(reasons not to publish, remarks). files: converted tables, <theme>/<area>.parquet."""
    known = rules_file.read(repo / "rst/release_known.yaml")
    bad, notes = [], []
    for path in map(pathlib.Path, files):
        area, theme = path.stem, path.parent.name
        rules = [k for k in known.get("leave_out") or [] if (k["source"], k["area"], k["theme"]) == (source, area, theme)]
        if not path.exists() or any(not k.get("rows") for k in rules):
            continue
        explained = {k["column"] for k in known.get("sorted_columns") or [] if (k["source"], k["area"], k["theme"]) == (source, area, theme) and k["reason"]}
        seen = {}
        for r in filter(is_sorted, measure(con, path, " or ".join(f"({k['rows']})" for k in rules) or "false")):
            seen.setdefault(r["column"], r)
        for column, r in seen.items():
            text = (f"{area} {theme}: `{column}` by {r['order']} changes {r['changes']:,} times on {r['rows']:,} rows of {r['routes']:,} routes with {r['values']:,} different values, "
                    f"and only {r['against']:,} of the changes go the other way")
            if column in explained:
                notes.append(f"{text}; explained in release_known.yaml")
            else:
                bad.append(f"a column looks sorted apart from its rows, compare it with another source (rst/sorted_columns.py): {text}")
    return bad, notes


if __name__ == "__main__":
    from . import places
    from .convert import connect
    out = places.folder("RST_DATA") / "out"
    con, stop = connect(), False
    for source in sys.argv[1:] or sorted(p.name for p in out.iterdir() if (p / "source.json").exists()):
        bad, notes = problems(source, sorted(f for f in (out / source).glob("*/*.parquet") if not f.name.startswith("._")), con)
        stop |= bool(bad)
        print("\n".join([source, *(f"  STOP: {b}" for b in bad), *(f"  note: {n}" for n in notes)]), flush=True)
    sys.exit(stop)
