"""What coverage_map/osm_check.py found when it held our lines against OpenStreetMap's roads: osm_checks.csv, one row per file with lines. publish-check asks here; this module compares nothing itself.

A row holds for the lines it was made for (`lines`, `lines_hash`): new metadata change nothing, a new line does. A table converted again on another processor has the same lines with other last digits (1e-14 degrees), and so another hash.
osm_lines.csv tells the two apart: it has sums over all points of the lines that the row was made for, and `like()` says that they are the same lines if no sum moved by more than NEAR. One point moved by 1e-7 degrees (1 cm) moves a sum by twice that.
A hash of rounded coordinates would not do: in a table of 10 million coordinates it is a coin toss whether one of them lies on the edge between two rounded values and goes to the other side. `finding` is the command's word: `no`; `yes`, more lines lie on OpenStreetMap's roads to the centimetre than chance
gives; `too few`, not enough lines beside a road to tell. After a `yes` a person says in `verdict` who took from whom, and why in `reason`:
- shared     not from OpenStreetMap: it took them from this publisher, or both have them from a third file
- unclear    cannot be told; `reason` has the rows and km, and publish-check repeats it as a remark
- from_osm   from OpenStreetMap, whose license is another one: the file stays at home (`leave_out` in release_known.yaml, or the rows are taken out of the table and the check is run again)"""
import csv, pathlib

from . import rules_file
from .convert import lit

FILE = pathlib.Path(__file__).with_name("osm_checks.csv")
FIELDS = ["source", "table", "area", "checked_on", "lines", "lines_hash", "tested", "on_road_pct", "step_m", "on_road_without_step_pct", "written_with_7_decimals", "of_them_on_road", "of_them_on_road_km", "finding", "verdict", "reason"]
VERDICTS = ("", "shared", "unclear", "from_osm")
SUMS = FILE.with_name("osm_lines.csv")  # beside osm_checks.csv and not in it, as every line there would have changed
OF = ["source", "table", "area", "lines_hash", "sums"]
UNIT, NEAR = 1e-15, 5e-8  # degrees: the unit of the sums, and how far each may be from what it was. The last digits of Estonia's 9.6 million coordinates, changed at random, moved them by 1e-11, and by 7e-9 where 6 of 10 went the same way
COMMAND = "uv run --with pyarrow,numpy,numba,shapely python coverage_map/osm_check.py"


def read(path=None):
    path = path or FILE
    if not path.exists():
        return {}
    with open(path, encoding="utf-8", newline="") as f:
        return {(r["source"], r["table"], r["area"]): r for r in csv.DictReader(f)}


def write(rows, path=None):
    with open(path or FILE, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, FIELDS, lineterminator="\n"); w.writeheader(); w.writerows(rows[k] for k in sorted(rows))


def lines_of(con, path):
    """(how many lines, a hash of them that does not depend on their order), or (0, '0') for a table of points or without places."""
    kind = dict(con.execute(f"select column_name, column_type from (describe select * from read_parquet({lit(path)}))").fetchall()).get("geometry", "")
    if not kind.startswith("GEOMETRY"):
        return 0, "0"
    n, h = con.execute(f"select count(*), coalesce(sum(hash(ST_AsWKB(geometry))::hugeint), 0) from read_parquet({lit(path)}) where ST_Dimension(geometry) = 1").fetchone()
    return n, str(h)


def sums_of(con, path):
    """Sums over all points of the lines of a table, as text: how many points, then in UNIT the sums of x, of y, of the squares of their fractions (or two lines that moved in opposite directions would go unseen) and of the lengths. Whole numbers, so the order of the rows does not matter."""
    unit = lambda sql: f"coalesce(sum(round(({sql}) / {UNIT})::hugeint), 0)"
    whole = {c: f"floor({c} + 0.2718281828)" for c in "xy"}  # the fraction keeps more digits; no publisher cuts its data at such a number
    lines = f"from read_parquet({lit(path)}) where ST_Dimension(geometry) = 1"
    found = con.execute(f"""select count(*), {', '.join(f"coalesce(sum({w}::hugeint), 0) * {round(1 / UNIT)}::hugeint + {unit(f'{c} - {w}')}" for c, w in whole.items())}, {', '.join(unit(f'({c} - {w}) * ({c} - {w})') for c, w in whole.items())}
        from (select ST_X(p.geom) as x, ST_Y(p.geom) as y from (select unnest(ST_Dump(ST_Points(geometry))) as p {lines}))""").fetchone()
    return " ".join(map(str, (*found, con.execute(f"select {unit('ST_Length(geometry)')} {lines}").fetchone()[0])))


def like(a, b):
    """Whether two tables have the same lines but for the last digits, by what sums_of() gave."""
    (n, *a), (m, *b) = (list(map(int, x.split())) for x in (a, b))
    return n == m and len(a) == len(b) and all(abs(x - y) * UNIT <= NEAR for x, y in zip(a, b))


def sums(path=None):
    """{(source, table, area, lines_hash): sums}"""
    path = path or SUMS
    if not path.exists():
        return {}
    with open(path, encoding="utf-8", newline="") as f:
        return {(r["source"], r["table"], r["area"], r["lines_hash"]): r["sums"] for r in csv.DictReader(f)}


def write_sums(found, rows, path=None):
    """Only those of rows that count today, one for each table."""
    with open(path or SUMS, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n"); w.writerow(OF); w.writerows([*k, found[k]] for k in sorted(found) if rows.get(k[:3], {}).get("lines_hash") == k[3])


def problems(source, files, con, path=None, known=None):
    """(reasons not to publish, remarks) for the converted files of a source."""
    rows, bad, notes, kept = read(path), [], [], sums(path and pathlib.Path(path).with_name(SUMS.name))
    if known is None:
        known = rules_file.read(pathlib.Path(__file__).with_name("release_known.yaml"))
    home = {(k["source"], k["theme"], k["area"]) for k in known.get("leave_out") or [] if not k.get("rows")}
    for f in files:
        key = (source, f.parent.name, f.stem); at = f"{f.parent.name}/{f.name}"; r = rows.get(key)
        n, h = lines_of(con, f)
        if not n:
            continue
        if r and str(n) == r["lines"] and h != r["lines_hash"] and (was := kept.get((*key, r["lines_hash"]))) and like(sums_of(con, f), was):
            notes.append(f"{at}: the lines differ in the last digits from those held against OpenStreetMap's on {r['checked_on']}")
            h = r["lines_hash"]
        if not r:
            bad.append(f"{at}: its lines were not held against OpenStreetMap's ({COMMAND} {source})")
        elif (str(n), h) != (r["lines"], r["lines_hash"]):
            bad.append(f"{at}: the lines are others than those held against OpenStreetMap's on {r['checked_on']} ({COMMAND} {source} --areas {f.stem})")
        elif r["verdict"] == "from_osm" and key not in home:
            bad.append(f"{at}: lines from OpenStreetMap, {r['reason']}")
        elif r["finding"] == "yes" and not r["verdict"]:
            bad.append(f"{at}: lines lie on OpenStreetMap's roads to the centimetre; find out who took them from whom (README.md, \"Whose lines are these\")")
        elif r["finding"] == "yes" and r["verdict"] == "unclear":
            notes.append(f"{at}: some lines may be OpenStreetMap's, {r['reason']}")
        elif r["finding"] == "too few":
            notes.append(f"{at}: too few lines beside a road to tell whether they are OpenStreetMap's ({r['tested']} tested)")
    return bad, notes
