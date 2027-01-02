"""python handback/on-linux/alike.py <old folder> <new folder>     two conversions of one source (out/<source>), or two folders of such: are they the same but for the last digits?

Another processor and another C library give other last digits of lengths and of changed coordinates, so the files' SHA-256 and the fingerprints differ though nothing is wrong. This compares each table's columns, rows and
values, matched by record id and the order among equal ids: numbers to 1 in a billion, places to 1e-8 degrees (a millimeter), all else exactly. The day of the download and the license are left out. Reads only. Exit code 1: something differs."""
import os, pathlib, sys

sys.path[:0] = [str(pathlib.Path(__file__).resolve().parents[2])]
from rst.convert import connect, lit  # noqa: E402

LEFT_OUT = {"licence", "retrieved_on"}


def table(con, a, b):
    """[what differs]"""
    cols = [{c: t for c, t, *_ in con.execute(f"describe select * from read_parquet({lit(f)})").fetchall()} for f in (a, b)]
    if cols[0] != cols[1]:
        other = [f"columns: {sorted(set(cols[0].items()) ^ set(cols[1].items()))}"]  # an older schema: said, and the rest is compared
    else:
        other = []
    n, m = (con.execute(f"select count(*) from read_parquet({lit(f)})").fetchone()[0] for f in (a, b))
    if n != m:
        return other + [f"{n} rows and {m}"]
    def same(c, t):
        x, y = f'x."{c}"', f'y."{c}"'
        if t.startswith("GEOMETRY"):
            flat = lambda g: f"flatten(list_transform(ST_Dump(ST_Points({g})), lambda d: [ST_X(d.geom), ST_Y(d.geom)]))"
            near = f"len({flat(x)}) = len({flat(y)}) and coalesce(list_max(list_transform(list_zip({flat(x)}, {flat(y)}), lambda p: abs(p[1] - p[2]))), 0) <= 1e-8"
            return f"({x} is null and {y} is null or ST_AsWKB({x}) = ST_AsWKB({y}) or coalesce(ST_GeometryType({x}) = ST_GeometryType({y}) and {near}, false))"
        if t in ("DOUBLE", "FLOAT"):
            return f"({x} is not distinct from {y} or coalesce(abs({x} - {y}) <= 1e-9 * greatest(abs({x}), abs({y}), 1), false))"
        return f"{x} is not distinct from {y}"
    use = {c: t for c, t in cols[0].items() if c not in LEFT_OUT and cols[1].get(c) == t}
    order = ", ".join(f'"{c}"' for c in ("source_record_id", "route_id", "route_from", "route_to", "direction", "year") if c in use)
    src = lambda f: f"(select *, row_number() over (partition by source_record_id order by {order}, flags::varchar, extra::varchar, round(length_m, 3)) as nth from read_parquet({lit(f)}))"
    counts = con.execute(f"select count(*), {', '.join(f'count(*) filter (not {same(c, t)})' for c, t in use.items())} from {src(a)} x join {src(b)} y on x.source_record_id is not distinct from y.source_record_id and x.nth = y.nth").fetchone()
    return other + ([f"{n - counts[0]} rows have no partner"] if counts[0] != n else []) + [f"{k} rows differ in {c}" for c, k in zip(use, counts[1:]) if k]


def main(old, new):
    con, bad = connect(os.environ.get("RST_TMP")), 0
    files = [{p.relative_to(f).as_posix(): p for p in sorted(f.glob("**/*.parquet")) if not p.name.startswith("._")} for f in (old, new)]
    for k in sorted(files[0].keys() | files[1].keys()):
        found = table(con, files[0][k], files[1][k]) if k in files[0] and k in files[1] else [f"only in the {'old' if k in files[0] else 'new'}"]
        bad += bool(found)
        print(f"{'DIFFERS' if found else 'same   '} {k}" + "".join(f"\n        {x}" for x in found), flush=True)
    print(f"{len(files[0].keys() | files[1].keys())} tables, {bad} differ")
    return bad


if __name__ == "__main__":
    sys.exit(1 if main(*map(pathlib.Path, sys.argv[1:3])) else 0)
