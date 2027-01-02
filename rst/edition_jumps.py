"""uv run python -m rst.edition_jumps <folder> --edition 2027-01          compares every changed table of an edition with the edition before and prints what jumps
uv run python -m rst.edition_jumps --tables <old.parquet> <new.parquet>    two editions of one table, wherever they are

`rst.release check` calls it, so an edition with an odd jump cannot be sent. Not every jump is a fault: a publisher may have doubled its counts. Then `edition_jumps` in release_known.yaml says so, for
this edition only: {edition, source, area, theme, signs: [rows, km], reason}. A line there that fits nothing stops the check too, so that none is left over from an earlier try.

What it looks at, for a table that is in both editions with another fingerprint. LIMITS has the numbers, and rst/README.md what they were tried on:
- rows, km          how many have a value, up or down; km also as the publisher's own length, in case its unit changes
- empty             the share of rows without a value
- unit              another unit than before
- values            the share of km by value (limits as they are, volumes in classes that double, widths by half a meter), or one single value that grows
- level             volumes only: all of them higher or lower
- year              the data is older than before, from the future, or has lost its year
- basis             the share of km by posted, counted, estimated and so on
- same_line         where a line is drawn exactly as before, it now has another limit (a volume: less than half or more than twice the old one; a speed or a width: a quarter more or less). The others cannot see values that moved to the wrong roads
- gone              a table is no longer there, unless the source's other tables took its rows over or `leave_out` says why
- unread            the table of the edition before could not be read
Road attributes have rows, km, values, empty and same_line for each of their values.

Rows that `leave_out` keeps at home are left out of the older table too, and a withdrawn file is not compared: both have their reason in release_known.yaml.
It cannot see a fault that was there from the first edition, or one that creeps in slowly. A new table has nothing to be compared with. HPMS has a new source for each year: rst/hpms_jump.py compares these."""
import argparse, math, pathlib, re, sys, urllib.parse

import duckdb, yaml

from . import attributes, overture_form, public_names
from .convert import connect, lit

REPO = pathlib.Path(__file__).resolve().parent.parent
VALUES = {"speed_limits": "speed_limit", "speed_limit_areas": "speed_limit", "traffic": "aadt", "observed_speeds": "mean_speed"}
NEW_NAMES = {"lanes": "lane_count", "lanes_forward": "lane_count_forward", "lanes_backward": "lane_count_backward", "lanes_one_direction": "lane_count_one_direction"}  # an attribute has either name
ENOUGH = 100  # rows with a value, in both editions, before shares are compared: in a small table every row is a jump
LIMITS = {"rows": 1.25, "km": 1.25,  # times as many or as few, and at least FEWEST more or less
          "cut": 2,  # the same for the rows of a table of lines, which a publisher may cut anew without any change on the road
          "empty": 0.1, "values": 0.1, "one_value": 0.1, "basis": 0.1, "no_year": 0.1,  # difference of shares
          "level": 1.5, "level_same": 1.25,  # times the (geometric) mean volume, of all roads and on unchanged lines
          "older": 0.5,  # years that the mean year goes back
          "same_line": 0.1}  # share of the km on unchanged lines
FEWEST = {"rows": 50, "km": 20}
SIGNS = ("rows", "km", "empty", "unit", "values", "level", "year", "basis", "same_line", "gone", "unread")


def columns(con, src):
    return {c: t for c, t, *_ in con.execute(f"describe select * from {src}").fetchall()}


def measured(theme, have):
    """{name: SQL} of the values of a table: one for limits, volumes and speeds, one for each road attribute."""
    if theme != "road_attributes":
        return {"": VALUES[theme]}
    return {a: c for a in attributes.ATTRIBUTES for c in (NEW_NAMES.get(a, a), a) if c in have}


def profile(con, src, theme, value, have):
    """What is compared of one value of a table. Shares are of km, or of rows where the table is of points."""
    length = " , ".join(c for c in ("length_m", "length_source_m") if c in have) or "0"
    kind = "case when aadt > 0 then round(log2(aadt))::int::varchar else '0 vehicles' end" if theme == "traffic" else f"(round({value} * 2) / 2)::varchar" if have[value] == "DOUBLE" else f"{value}::varchar"
    unit = {"speed_limits": "speed_limit_unit", "speed_limit_areas": "speed_limit_unit", "traffic": "aadt_unit", "observed_speeds": "mean_speed_unit"}.get(theme)
    con.execute(f"""create or replace temp table seen_ as select {value} is not null as there, {value}::varchar as exact, {kind} as kind, {'case when aadt > 0 then ln(aadt) end' if theme == 'traffic' else 'null::double'} as log,
        coalesce({length}, 0) / 1000 as km, {'length_source_m' if 'length_source_m' in have else 'null::double'} / 1000 as km_source, year, {'basis' if 'basis' in have else 'null::varchar'} as basis, {unit or 'null::varchar'} as unit from {src}""")
    rows, there, km, km_source, units, log, level, year, no_year, last = con.execute("""select count(*), count(*) filter (there), coalesce(sum(km) filter (there), 0), coalesce(sum(km_source) filter (there), 0),
        list(distinct unit order by unit) filter (there and unit is not null), avg(log), sum(log * km) / nullif(sum(km) filter (log is not null), 0), avg(year) filter (there), count(*) filter (there and year is null) / nullif(count(*) filter (there), 0),
        max(year) filter (there) from seen_""").fetchone()
    by = "km" if km > 0 else "1"
    def shares(column):
        return dict(con.execute(f"select coalesce({column}, 'none'), sum({by}) / sum(sum({by})) over () from seen_ where there group by 1").fetchall())
    return {"rows": there, "km": km, "km_source": km_source, "empty": 1 - there / rows if rows else 0, "units": units or [], "level": level if km > 0 else log, "year": year, "no_year": no_year or 0, "last": last,
            "kinds": shares("kind"), "exact": shares("exact"), "basis": shares("basis")}


def moved(a, b):
    """The share that has to move from one distribution to make the other: 0 the same, 1 nothing in common."""
    return sum(abs(a.get(k, 0) - b.get(k, 0)) for k in a.keys() | b.keys()) / 2


def times(a, b):
    return float("inf") if min(a, b) <= 0 else max(a, b) / min(a, b)


def on_same_lines(con, old, new, value, theme, have):
    """(km on lines that did not change, share of them with another value, median of new by old). A line that has several rows of one direction and condition in either edition is left out: which is which is not known."""
    if any("geometry" not in h or value not in h for h in have):
        return 0, 0, None
    def lines(src, h):
        parts = ", ".join(f"{c}::varchar" for c in ("direction", "applies_when") if c in h and c in have[0] and c in have[1])
        length = " , ".join(c for c in ("length_m", "length_source_m") if c in h) or "0"
        return f"""select md5(concat_ws('|', hex(ST_AsWKB(ST_ReducePrecision(geometry, 0.00001))){', ' + parts if parts else ''})) as k, any_value({value}) as v, any_value(coalesce({length}, 0)) / 1000 as km
            from {src} where {value} is not null and geometry is not null and not ST_IsEmpty(geometry) group by 1 having count(*) = 1"""
    other = "greatest(a.v, b.v) > 2 * greatest(least(a.v, b.v), 25)" if theme == "traffic" else "greatest(a.v, b.v) > 1.25 * least(a.v, b.v)" if "limit" not in theme and have[0][value] == "DOUBLE" else "a.v <> b.v"
    n, km, off, off_rows, ratio = con.execute(f"select count(*), coalesce(sum(a.km), 0), coalesce(sum(a.km) filter ({other}), 0), count(*) filter ({other}), {'median(b.v / a.v) filter (a.v > 0)' if theme == 'traffic' else 'null'} from ({lines(old, have[0])}) a join ({lines(new, have[1])}) b using (k)").fetchone()
    return (km, off / km, ratio) if km > 0 else (n, off_rows / n, ratio) if n else (0, 0, None)


def percent(shares, keys):
    return ", ".join(f"{k} {shares.get(k, 0):.0%}" for k in keys)


def signs(a, b, theme, same=(0, 0, None), latest=None):
    """[(sign, in words)] of what jumped from profile a to profile b. latest: the last year that data of the new edition can have."""
    out = []
    if times(a["rows"], b["rows"]) >= LIMITS["cut" if a["km"] and b["km"] else "rows"] and abs(a["rows"] - b["rows"]) >= FEWEST["rows"]:
        out.append(("rows", f"{a['rows']:,} rows with a value before, {b['rows']:,} now"))
    for k, name in (("km", "km"), ("km_source", "km by the publisher's own length")):
        if times(a[k], b[k]) >= LIMITS["km"] and abs(a[k] - b[k]) >= FEWEST["km"] and (k == "km" or a[k] and b[k]) and "km" not in dict(out):
            out.append(("km", f"{a[k]:,.0f} {name} before, {b[k]:,.0f} now"))
    if a["units"] and b["units"] and a["units"] != b["units"]:
        out.append(("unit", f"unit {', '.join(a['units'])} before, {', '.join(b['units'])} now"))
    if latest and b["last"] and b["last"] > latest and (a["last"] or 0) <= latest:
        out.append(("year", f"data of {b['last']}"))
    if min(a["rows"], b["rows"]) < ENOUGH:
        return out
    if abs(b["empty"] - a["empty"]) >= LIMITS["empty"]:
        out.append(("empty", f"{a['empty']:.0%} of the rows without a value before, {b['empty']:.0%} now"))
    if (m := moved(a["kinds"], b["kinds"])) >= LIMITS["values"]:
        most = sorted(a["kinds"].keys() | b["kinds"].keys(), key=lambda k: (-round(abs(a["kinds"].get(k, 0) - b["kinds"].get(k, 0)), 9), k))[:3]  # by name where two moved as much, so that it says the same every time
        name = (lambda s: ", ".join(f"about {2 ** int(k):,} {s.get(k, 0):.0%}" if k.lstrip("-").isdigit() else f"{k} {s.get(k, 0):.0%}" for k in most)) if theme == "traffic" else (lambda s: percent(s, most))
        out.append(("values", f"{m:.0%} of the values are distributed otherwise: {name(a['kinds'])} before; {name(b['kinds'])} now"))
    elif (top := max(sorted(b["exact"]), key=lambda k: b["exact"][k] - a["exact"].get(k, 0), default=None)) and b["exact"][top] - a["exact"].get(top, 0) >= LIMITS["one_value"]:
        out.append(("values", f"the value {top} has {a['exact'].get(top, 0):.0%} before, {b['exact'][top]:.0%} now"))
    if theme == "traffic" and same[0] >= FEWEST["km"] and same[2]:  # what is new or gone does not count then
        if times(1, same[2]) >= LIMITS["level_same"]:
            out.append(("level", f"half of the volumes on unchanged lines are at least {same[2]:.2f} times what they were" if same[2] > 1 else f"half of the volumes on unchanged lines are at most {same[2]:.2f} times what they were"))
    elif theme == "traffic" and None not in (a["level"], b["level"]) and times(1, r := math.exp(b["level"] - a["level"])) >= LIMITS["level"]:
        out.append(("level", f"volumes are {r:.2f} times what they were, by their geometric mean"))
    if a["year"] and b["year"] and a["year"] - b["year"] >= LIMITS["older"]:
        out.append(("year", f"mean year {a['year']:.1f} before, {b['year']:.1f} now"))
    if b["no_year"] - a["no_year"] >= LIMITS["no_year"]:
        out.append(("year", f"{a['no_year']:.0%} without a year before, {b['no_year']:.0%} now"))
    if moved(a["basis"], b["basis"]) >= LIMITS["basis"]:
        keys = sorted(a["basis"].keys() | b["basis"].keys())
        out.append(("basis", f"{percent(a['basis'], keys)} before; {percent(b['basis'], keys)} now"))
    if same[0] >= FEWEST["km"] and same[1] >= LIMITS["same_line"]:
        out.append(("same_line", f"{same[1]:.0%} of {same[0]:,.0f} km whose line did not change have another value"))
    return out


def compare(con, old, new, theme, latest=None):
    """[(sign, in words)] for two editions of a table; old and new: SQL that can stand after `from`."""
    have = [columns(con, old), columns(con, new)]
    values, out = [measured(theme, h) for h in have], []
    for name in dict.fromkeys([*values[0], *values[1]]):
        if name not in values[0]:
            continue  # an attribute that is new has nothing to be compared with
        a = profile(con, old, theme, values[0][name], have[0])
        if name not in values[1]:
            if a["rows"]:
                out.append(("gone", f"{name}: {a['rows']:,} rows with a value before, no such column now"))
            continue
        b = profile(con, new, theme, values[1][name], have[1])
        src = [f"(select * rename ({v[name]} as value_) from {s})" if name else s for s, v in zip((old, new), values)]
        same = on_same_lines(con, *src, "value_" if name else VALUES[theme], theme, [h | {"value_": h[v[name]]} for h, v in zip(have, values)] if name else have) if min(a["rows"], b["rows"]) >= ENOUGH else (0, 0, None)
        out += [(s, f"{name}: {t}" if name else t) for s, t in signs(a, b, theme, same, latest)]
    return out


def place(folder, row, without=None):
    """Where a table of an edition can be read: beside the others here, or at the public address. without: SQL for rows that do not count, in the names of our own tables; released ones have others since schema 2.0."""
    if without and (row.get("schema_version") or "1.0") != "1.0":
        without = re.sub(r"\w+", lambda m: overture_form.RENAMED.get(m[0]) or overture_form.MOVED.get(m[0]) or m[0], without)
    here = pathlib.Path(folder) / row["path"]
    table = f"read_parquet({lit(here if here.exists() else urllib.parse.quote(row['url'], safe=':/%?=&'))})"
    return f"(select * from {table} where not coalesce(({without}), false))" if without else table


def key(r):
    return r["id"], r["country"], r["state"], r["theme"]


def area_of(r):
    return r["country"].upper() if r["state"] == "countrywide" else f"{r['country']}-{r['state']}".upper()


def compared(con, folder, o, r, without, latest, new=None):
    """compare() for the rows of two index.csv that name the same table. without: SQL for rows of the older one that do not count. new: SQL of the newer one, if it is not in the folder yet."""
    try:
        return compare(con, place(folder, o, without), new or place(folder, r), r["theme"], latest)
    except duckdb.Error as e:
        return [("unread", f"{o['path']}: {str(e).splitlines()[0]}")]


def left_home(known):
    """{(source, area, theme): SQL for the rows that `leave_out` keeps at home, None for a whole table}"""
    return {(k["source"], k["area"], k["theme"]): k.get("rows") for k in known.get("leave_out") or []}


def last_year(edition):
    """The last year that data of an edition can have."""
    return int(edition[:4]) + 1


def look(con, folder, index, previous, edition, known, each=None):
    """[(source, area, theme, sign, in words)] for an edition. index and previous: rows of the two index.csv.
    each: gives compared() for a list of (o, r, without, latest), in its order; the check has several processes for that."""
    before, now, out = {key(r): r for r in previous}, {key(r): r for r in index}, []
    latest, withdrawn = last_year(edition), {w["path"] for w in known.get("withdrawn") or []}
    home = left_home(known)
    name_of = lambda r: (r["id"], area_of(r), r["theme"])
    pairs = [(o, r, home.get(name_of(r)), latest) for k, r in now.items() if (o := before.get(k)) and o["fingerprint"] != r["fingerprint"] and o["path"] not in withdrawn]
    for (_, r, *_), found in zip(pairs, each(pairs) if each else [compared(con, folder, *p) for p in pairs]):
        out += [(*name_of(r), s, t) for s, t in found]
    km = lambda rows, i, t: sum(float(r["km"]) or int(r["rows_with_value"]) / 1000 for r in rows if (r["id"], r["theme"]) == (i, t))
    for k in before.keys() - now.keys():
        o = before[k]
        if o["path"] in withdrawn or home.get(name := (o["id"], area_of(o), o["theme"]), "") is None:  # the whole table is left out, and why is said there
            continue
        if (left := km(index, o["id"], o["theme"])) and times(km(previous, o["id"], o["theme"]), left) < LIMITS["km"] and {key(r) for r in index if (r["id"], r["theme"]) == (o["id"], o["theme"])} - before.keys():
            continue  # the source is laid out in other areas now, and has as much as before
        out.append((*name, "gone", f"{int(o['rows_with_value']):,} rows and {float(o['km']):,.0f} km with a value in the edition before, not in this one"))
    return sorted(out)


def problems(con, folder, index, previous, edition, known, each=None):
    """(reasons to stop, accepted jumps with their reason). known: release_known.yaml. each: see look()."""
    mine = [k for k in known.get("edition_jumps") or [] if str(k["edition"]) == edition]
    bad = [f"release_known.yaml, edition_jumps, {k['source']} {k['area']} {k['theme']}: {why}" for k in mine for why in
           (["no reason"] if not k.get("reason") else []) + [f"no sign called {s}" for s in k["signs"] if s not in SIGNS]]
    used, fine = set(), []
    for source, area, theme, sign, text in look(con, folder, index, previous, edition, known, each):
        i = next((i for i, k in enumerate(mine) if (k["source"], k["area"], k["theme"]) == (source, area, theme) and sign in k["signs"] and k.get("reason")), None)
        if i is None:
            bad.append(f"{source} {area} {theme}, {sign}: {text}")
        else:
            used.add((i, sign))
            fine.append(f"{source} {area} {theme}, {sign}: {text}; accepted: {mine[i]['reason']}")
    bad += [f"release_known.yaml, edition_jumps: {k['source']} {k['area']} {k['theme']} does not jump in {s}; take it out" for i, k in enumerate(mine) for s in k["signs"] if s in SIGNS and k.get("reason") and (i, s) not in used]
    return bad, fine


def before_path(folder, edition):
    """The index of the edition before, which `rst.release build` puts beside an edition."""
    return pathlib.Path(folder) / f"{edition}.previous.csv"


def read(path):
    return public_names.read(path)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("folder", nargs="?", type=pathlib.Path)
    p.add_argument("--edition")
    p.add_argument("--previous", help="index.csv of the edition before; else the copy that the build put beside the edition")
    p.add_argument("--tables", nargs=2, metavar=("OLD", "NEW"))
    a = p.parse_args()
    con = connect()
    if a.tables:
        theme = next(t for t in (*VALUES, "road_attributes") if t == pathlib.Path(a.tables[1]).parent.name or t == pathlib.Path(a.tables[1]).stem)
        bad = [f"{s}: {t}" for s, t in compare(con, *(f"read_parquet({lit(t)})" for t in a.tables), theme)]
        fine = []
    else:
        known = yaml.safe_load((REPO / "rst/release_known.yaml").read_text(encoding="utf-8"))
        bad, fine = problems(con, a.folder, read(a.folder / a.edition / "index.csv"), read(a.previous or before_path(a.folder, a.edition)), a.edition, known)
    print("\n".join([*(f"STOP: {b}" for b in bad), *(f"note: {n}" for n in fine)]) or "nothing jumps")
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
