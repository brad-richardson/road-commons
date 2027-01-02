"""uv run python -m rst.combined <folder of a finished edition> <folder to write to> [--type speed_limits] [--rows 50000] [--mb 700]

All tables of an edition as one data set, a folder for each kind and sorted by place: <out>/type=speed_limits/00.parquet, 01.parquet ...; type=traffic, type=road_attributes, type=speed_limit_areas. **Every file has the columns of all kinds**, in one order, those of the other kinds empty:
so any reader takes the folder for one table, with `type` out of its folders' names. With only the columns of its own kind in each file pandas, pyarrow and GeoPandas left out the others without a word, and Polars and plain DuckDB stopped. It costs 0.2 MB in a
file of 650. Why the kinds are not mixed in the files, or put side by side in one row for each road: handback/combined-kinds.md. The tables of one kind in an edition as one table, sorted by place: <out>/type=speed_limits/00.parquet, 01.parquet ...
A table under a share-alike license is never in it. Only editions up to 2026-12-25.0 have such tables; the program names those that it leaves out.
Of the others nothing is merged, chosen, averaged or left out: a row is the row of the file by source, with the same values, and in front of them `dataset`, `publisher`, `license`, `license_url`, `attribution` and `source_file`,
the path of the file it comes from, and `geometry_hash`, a mark of the line or point. Where two publishers have the same road, both rows are there. `source_file` and `row_key` together name a row; `row_key` alone does not, as HPMS has the same key in each of its years.

**`geometry_hash`** joins the kinds: a publisher's limit, volume and surface on the same line have the same one. It says only that two rows are drawn alike, to about a centimeter; no road was matched. It follows from the shape alone, so it is
another one when the publisher draws the line anew: to follow a stretch from edition to edition there is `row_key`.

**The order** is that of a Hilbert curve over the world, by the middle of `bbox`; rows in the same cell by country, dataset, file and row_key, so that the same edition gives the same files. A file holds a range of
the curve, so no row can be in two. **Rows without a line or point** (road number and kilometer only) come after all others, at the end of the last file, by country, state, dataset and row_key. Their `bbox` is empty, so a question
about a place never finds them; the list says how many there are.

<out>/combined.json is the list of the files (nobody can list the bucket over https), with their boxes, rows, bytes and sha256 and an example that works as it stands. It is made anew for each type and keeps the others.
Beside the folder, and not for the public, <out>.<type>.checks.csv: each table of the index with its rows, km and keys in the combined files.

The edition's folder is only read. A table that did not change stands in the folder of the edition before, as the index says; that folder has to lie beside this one. RST_THREADS, RST_MEMORY and RST_TMP hold as everywhere."""
import argparse, json, math, pathlib, shutil, sys, tempfile, time

import duckdb

from . import attributes, geoparquet, hosting, overture_form, places, release, safely
from .checked import lit
from .convert import connect

ANY = [overture_form.RENAMED.get(a, a) for a in attributes.ATTRIBUTES]  # the columns of road attributes, by their released names
TYPES = {"speed_limits": ["speed_limit"], "speed_limit_areas": ["speed_limit"], "traffic": ["aadt"], "road_attributes": ANY}  # the columns of which one has to be filled for the km that the index has
LIST = "combined.json"
ADDED = {"dataset": "id", "publisher": "publisher", "license": "license", "license_url": "license_url", "attribution": "attribution", "source_file": "path"}  # column in front of each row: column of the index
DECIMALS = 7  # of a degree, about 1 cm. Of the publishers with several kinds, without FHWA, 3.7 million lines have the same shape to the last digit in two kinds, and 5.6 million at 7 decimals, with none that differ by a meter in length; 6 find hardly more
SHAPE = f"left(md5(ST_AsWKB(if(ST_IsEmpty(ST_ReducePrecision(geometry, 1e-{DECIMALS})), geometry, ST_ReducePrecision(geometry, 1e-{DECIMALS})))), 16)"  # a line shorter than that would be empty, and all of them alike
SHAPE_BYTES = 9.4  # that the id adds to a row in the file, which the index does not know; measured on 110 million rows. Without it every kind was cut and written twice
KEY = "ST_Hilbert((bbox.xmin::double + bbox.xmax) / 2, (bbox.ymin::double + bbox.ymax) / 2, {'min_x': -180, 'min_y': -90, 'max_x': 180, 'max_y': 90}::BOX_2D)::bigint"
ORDER = "hilbert nulls last, country nulls last, region nulls last, dataset, source_file, row_key"
END, CELL = 1 << 32, 1 << 8  # the curve has 32 bits; files are cut at multiples of CELL, some 10 km wide
MOST, LEAST, FULL = 1000, 5 / 7, 9 / 7  # MB of a file, never more; and shares of the size aimed at, of which better not less and not more: from 500 to 900 MB for 700
ROWS = 50_000  # in a row group, as in the files by source. Of 10, 25, 50 and 100 thousand it read the least for one city: handback/combined-limits.md


def cells(tables):
    return "[" + ", ".join(lit(t) for t in tables) + "]"


def name(c):
    return '"' + c.replace('"', '""') + '"'


def columns_of(con, tables):
    """{column: type} of every column that any table has, each behind the one it follows in its own table, but `bbox`. Stops where two tables mean different things by one name: a cast could change a value unseen."""
    out, first = [], {}
    for t in tables:
        at = 0
        for c, type_ in release.columns_of(con, t):
            if c == "bbox":  # rows() has it: tables from before 2.3 have none
                continue
            if c not in first:
                first[c] = (type_, t)
                out.insert(at, c)
            elif first[c][0] != type_:
                raise SystemExit(f"{c} is {type_} in {t} and {first[c][0]} in {first[c][1]}")
            at = out.index(c) + 1
    if clash := {*ADDED, "geometry_hash", "type", "hilbert"} & set(out):
        raise SystemExit(f"the tables have columns of their own by the names {', '.join(sorted(clash))}")
    return {c: first[c][0] for c in out}


def tables_in(home, type_, needed=True):
    """The rows of the index for a type, with `file`, where the table lies. Stops if one is missing or not the one that the index names, and, if needed, if there is none."""
    if not (home / "index.csv").exists():
        raise SystemExit(f"{home} is no finished edition: it has no index.csv")
    index = [r | {"file": home.parent / r["path"]} for r in release.read_index(home / "index.csv") if r["theme"] == type_]
    if alike := [r["path"] for r in index if release.is_alike(r)]:
        if needed: print(f"left out, because their license is share-alike: {', '.join(alike)}", flush=True)
        index = [r for r in index if r["path"] not in alike]
    if not index and needed:
        raise SystemExit(f"{home} has no table of the type {type_}")
    if lost := [r for r in index if not r["file"].exists() or r["file"].stat().st_size != int(r["bytes"])]:
        raise SystemExit(f"{len(lost)} tables of the index are not there or have another size; those of earlier editions have to lie beside {home}: " + ", ".join(r["path"] for r in lost[:5]))
    return index


class Table:
    """All tables of a type. every: the files of all types of the edition, whose columns each file gets."""

    def __init__(self, con, type_, index, every=()):
        self.con, self.type, self.index, self.files = con, type_, index, [r["file"] for r in index]
        self.here = columns_of(con, self.files)
        self.columns = columns_of(con, every or self.files)
        self.boxed = {i for i, f in enumerate(self.files) if "bbox" in dict(release.columns_of(con, f))}
        if missing := {"row_key", "sources"} - set(self.here) or not set(TYPES[type_]) & set(self.here) and set(TYPES[type_]):
            raise SystemExit(f"the tables have no {', '.join(sorted(missing))}: this needs an edition of schema 2.2 or later")
        self.lines = "geometry" in self.columns
        self.values = [c for c in TYPES[type_] if c in self.here]
        there = [f"{c}::varchar" for c in self.values] + [attributes.in_extra("width_class")] * (type_ == "road_attributes")  # a width only known as a class is a value too, as in the index
        self.value = f"coalesce({', '.join(there)})"

    def rows(self, some=None):
        """SQL of the rows as they go out, with `hilbert`, in no order. some: numbers of the tables to read, all if None."""
        some = range(len(self.index)) if some is None else some
        given = ", ".join(f"[{', '.join(lit(self.index[i][k]) for i in some)}][file_index::bigint + 1] as {c}" for c, k in ADDED.items())
        own = ", ".join(name(c) for c in self.columns)
        have = {c for i in some for c, _ in release.columns_of(self.con, self.files[i])} if len(some) < len(self.index) else set(self.here)
        there = ", ".join(name(c) if c in have else f"null::{t} as {name(c)}" for c, t in self.columns.items())
        made = geoparquet.box("geometry") if "geometry" in have else f"null::{geoparquet.TYPE}"
        shape = f"{SHAPE if 'geometry' in have else 'null::varchar'} as geometry_hash"
        box = f"case when bbox is not null then bbox else {made} end" if self.boxed & set(some) else made  # that of the table by source where it has one: the same
        return f"""(select *, {KEY} as hilbert from (select {given}, {shape}, {own}, box_ as bbox from (select {there}, file_index, {box} as box_
            from read_parquet({cells(self.files[i] for i in some)}, union_by_name=true, hive_partitioning=false))))"""

    def out(self):
        """The columns of a combined file."""
        return [*ADDED, "geometry_hash", *self.columns, "bbox"]

    def load(self):
        """A temp table: what lies in each cell of the curve, for the cuts and the papers of the files. `cell` is null for rows without a line."""
        shape = geoparquet.kinds_of() if self.lines else "null::integer"
        weight = "100 + coalesce(octet_length(ST_AsWKB(geometry)), 0)" if self.lines else "100"
        self.con.execute(f"""create or replace temp table load as select source_file, hilbert // {CELL} as cell, count(*) as n, sum({weight})::double as weight, {shape} as kinds,
            min(bbox.xmin) as x0, min(bbox.ymin) as y0, max(bbox.xmax) as x1, max(bbox.ymax) as y1 from {self.rows()} group by all""")
        # bytes of a cell: its share of the file it comes from
        self.con.execute(f"""create or replace temp table load as select l.*, l.weight / sum(l.weight) over (partition by source_file) * b.bytes + if(l.cell is null, 0, l.n * {SHAPE_BYTES}) as bytes
            from load l join (select unnest({cells(r['path'] for r in self.index)}) as source_file, unnest([{', '.join(str(int(r['bytes'])) for r in self.index)}]) as bytes) b using (source_file)""")

    def sums(self, src):
        """{source_file: (rows, km, a number for each column and one for whole rows)}, whatever the order of the rows. Every value is read. A value that is missing from one row, or stands in another, changes a number."""
        types = {**dict.fromkeys([*ADDED, "geometry_hash"], "VARCHAR"), **self.columns, "bbox": "STRUCT"}
        one = lambda c: f"hash(ST_AsWKB({name(c)}))" if types[c].startswith("GEOMETRY") else f"hash({name(c)}::varchar)" if types[c] == "JSON" else f"hash({name(c)})"
        hashes = ", ".join(f"{one(c)} as h{i}" for i, c in enumerate(self.out()))
        numbers = range(len(self.out()))
        length = {k: f"sum(if(coalesce(list_contains(quality_flags, 'second_side'), false), 0, {k})) filter ({self.value} is not null) / 1000" for k in ("length_m", "length_source_m")}
        return {f: (n, (drawn or 0, said or 0), tuple(s)) for f, n, drawn, said, *s in self.con.execute(f"""select source_file, count(*), {length['length_m']}, {length['length_source_m']},
            sum(hash({', '.join(f'h{i}' for i in numbers)})::hugeint), {', '.join(f'sum(h{i}::hugeint)' for i in numbers)}
            from (select source_file, quality_flags, length_m, length_source_m, extra, {', '.join(self.values)}, {hashes} from {src}) group by 1""").fetchall()}


# ---- the cuts

def how_many(mb, aim):
    """Files for this many MB: near `aim`, and none expected below LEAST or above FULL if that can be."""
    fit = [n for n in range(1, math.ceil(mb / aim / LEAST) + 1) if mb / n <= aim * FULL and (n == 1 or mb / n >= aim * LEAST)]
    return min(fit, key=lambda n: abs(math.log(mb / n / aim))) if fit else max(1, math.ceil(mb / aim / FULL))


def cut(load, aim):
    """[(from, to)] on the curve, `to` not included, for [(cell, bytes)] in order; rows without a line have the cell END // CELL. The files get about the same number of bytes; a cell stays whole."""
    total = sum(b for _, b in load)
    n, at, seen = how_many(total / 1e6, aim), [0], 0
    for cell, b in load:
        if len(at) < n and seen + b / 2 >= total * len(at) / n and at[-1] < cell * CELL < END:
            at.append(cell * CELL)
        seen += b
    return list(zip(at, at[1:] + [END]))


def within(lo, hi, last, of="hilbert"):
    return f"({of} >= {lo} and {of} < {hi}{f' or {of} is null' if last else ''})"


def corrected(con, ranges, sizes):
    """Puts what the files really weigh into the estimate."""
    for i, ((lo, hi), size) in enumerate(zip(ranges, sizes)):
        where = within(lo // CELL, hi // CELL, i == len(ranges) - 1, "cell")
        con.execute(f"update load set bytes = bytes * {size} / (select sum(bytes) from load where {where}) where {where}")


# ---- the files

def metadata(type_, edition, number, of):
    return {"collection": f"Road Commons, {hosting.SITE}", "release": edition, "type": type_, "file": f"{number + 1} of {of}",
            "license": "each row has its own: columns license, license_url and attribution. More about each source, by the column dataset, stands in SOURCES.csv of the release",
            "sorted": "by place, along a Hilbert curve over the world, by the middle of bbox; rows without a line or point come last",
            "changes": release.CHANGES, "no_warranty": f"{release.NO_WARRANTY} {release.NO_CONDITION}", "schema_version": release.SCHEMA_VERSION} | overture_form.metadata()


def write(t, folder, edition, aim, row_group, tries=3):
    """Writes the files under names that end in .part and returns [{part, lo, hi, box, rows_without_line, bytes}]. Where one comes out too large, or needlessly small, all are cut again with what was learned."""
    con = t.con
    con.execute("set preserve_insertion_order=true")  # else the sorted rows are written in another order
    for attempt in range(1, tries + 1):
        ranges, made = cut(con.execute(f"select coalesce(cell, {END // CELL}) as c, sum(bytes) from load group by 1 order by 1").fetchall(), aim), []
        for i, (lo, hi) in enumerate(ranges):
            t0, last, part = time.time(), i == len(ranges) - 1, folder / f"{i:02}.parquet.part"
            here = f"load where {within(lo // CELL, hi // CELL, last, 'cell')}"
            x0, y0, x1, y1, kinds, n, bare = con.execute(f"select min(x0), min(y0), max(x1), max(y1), bit_or(kinds), sum(n), sum(n) filter (cell is null) from {here}").fetchone()
            box = [x0, y0, x1, y1] if x0 is not None else None
            source = {f for f, in con.execute(f"select distinct source_file from {here}").fetchall()}
            meta = metadata(t.type, edition, i, len(ranges)) | ({"geo": geoparquet.geo(box, kinds)} if t.lines else {})
            # safely.table compares the file with this query; compare() then holds all files against the tables by source and the index
            written = safely.table(con, f"""select {', '.join(f'{geoparquet.stored()} as geometry' if c == 'geometry' else name(c) for c in t.out())} from {t.rows([k for k, r in enumerate(t.index) if r['path'] in source])} where {within(lo, hi, last)} order by {ORDER}""",
                part, release.provenance.parquet_options(meta).replace('row_group_size 50000', f'row_group_size {row_group}') + geoparquet.OPTIONS)
            made.append({"part": part, "lo": lo, "hi": hi, "box": box, "rows": int(n), "rows_without_line": int(bare or 0), "bytes": written["bytes"]})
            print(f"  {part.name.removesuffix('.part')}: {made[-1]['rows']:,} rows, {made[-1]['bytes'] / 1e6:,.0f} MB, {time.time() - t0:.0f} s", flush=True)
        sizes = [m["bytes"] / 1e6 for m in made]
        if max(sizes) <= MOST and (len(sizes) == 1 or min(sizes) >= aim * LEAST * 0.9 or attempt == tries):  # one file more or less than how_many() would say now is no reason to write 16 GB again
            for old in set(folder.glob("*.part")) - {m["part"] for m in made}:
                old.unlink()  # of a cut before, with more files
            return made
        print(f"  {', '.join(f'{s:,.0f}' for s in sizes)} MB: cut again", flush=True)
        corrected(con, ranges, [m["bytes"] for m in made])
    raise SystemExit(f"{folder}: no cut keeps every file under {MOST} MB")


def compare(t, made, want):
    """(rows of the checks, [what is wrong]): the files as the disk gives them back against the index and against the tables by source."""
    con, wrong, got, where = t.con, [], {}, {}
    for i, m in enumerate(made):
        safely.flush(m["part"])
        safely.fresh(m["part"])
        src = f"read_parquet({lit(m['part'])}, hive_partitioning=false)"
        there = con.execute(f"select count(*), count(*) filter (not {within(m['lo'], m['hi'], i == len(made) - 1, KEY)}) from {src}").fetchone()
        if there != (m["rows"], 0):
            wrong.append(f"{m['part'].name}: {there[0]} rows, of which {there[1]} belong into another file; {m['rows']} were meant")
        for f, (n, km, sums) in t.sums(src).items():
            a = got.get(f, (0, (0, 0), (0,) * len(sums)))
            got[f] = (a[0] + n, tuple(x + y for x, y in zip(a[1], km)), tuple(x + y for x, y in zip(a[2], sums)))
            where.setdefault(f, []).append(i)
    keys = {f: (d, n) for f, d, n in con.execute(f"select source_file, count(distinct row_key), count(row_key) from read_parquet({cells(m['part'] for m in made)}, hive_partitioning=false) group by 1").fetchall()}
    twice = {d: n for d, n in con.execute(f"""select dataset, count(*) from (select dataset, row_key from read_parquet({cells(m['part'] for m in made)}, hive_partitioning=false) group by all having count(*) > 1)
        group by 1""").fetchall()}
    checks = []
    for r in t.index:
        n, km, sums = got.pop(r["path"], (0, (0, 0), ()))
        km = km[r["shape"] == "none"]  # as in the index: by the drawn line, and by the publisher's own length only where there is none
        distinct, filled = keys.get(r["path"], (0, 0))
        faults = [f"{n} rows, {r['rows']} in the index"] * (n != int(r["rows"])) + [f"{km:.2f} km, {r['km']} in the index"] * (abs(km - float(r["km"])) > 0.051) + [f"{distinct} different keys in {filled} rows with one"] * (not distinct == filled == n)
        if r["path"] not in want or want[r["path"]][2] != sums:
            other = [c for c, a, b in zip(t.out(), want.get(r["path"], (0, 0, ()))[2][1:], sums[1:]) if a != b]
            faults.append(f"other values than in the table by source, in {', '.join(other) or 'whole rows'}")
        wrong += [f"{r['path']}: {x}" for x in faults]
        checks.append({"dataset": r["id"], "source_file": r["path"], "rows_index": r["rows"], "rows": n, "km_index": r["km"], "km": round(km, 1), "keys": distinct, "keys_in_two_tables": twice.get(r["id"], 0), "files": " ".join(f"{i:02}" for i in where.get(r["path"], [])), "wrong": "; ".join(faults)})
    wrong += [f"{f}: rows of a table that the index does not name" for f in got]
    for d, n in sorted(twice.items()):  # ROW-KEY.md promises a key once in a table, not once in a source: three limits of Japan's police that say neither road nor place have one key, in three prefectures
        print(f"  note: {n} row_key of {d} stand in more than one of its tables; there only source_file and row_key together name a row", flush=True)
    return checks, wrong


# ---- the list

PLACE = "SET VARIABLE lon = -71.0806; SET VARIABLE lat = 42.35328;  -- the place, in degrees"
START = f"INSTALL httpfs; LOAD httpfs; INSTALL spatial; LOAD spatial; SET geometry_always_xy = true;\n{PLACE}\n"
NEAR = ("WHERE bbox.xmin < getvariable('lon') + 0.001 AND bbox.xmax > getvariable('lon') - 0.001 AND bbox.ymin < getvariable('lat') + 0.001 AND bbox.ymax > getvariable('lat') - 0.001\n")
AWAY = "round(ST_Length_Spheroid(ST_ShortestLine(geometry, ST_Point(getvariable('lon'), getvariable('lat')))))"
ALL_KINDS = {"speed_limits", "traffic", "road_attributes"}  # an edition without one of them has no such columns, and the two queries over all kinds do not work


def example(urls):
    """A query that works as it stands: the limits next to one place, on Beacon Street in Boston. By place and not by name, because a third of the rows, and all of some publishers, have no street name."""
    return (f"{START}SELECT {AWAY} AS meters_away, names.primary AS street, routes[1].ref AS road_number,\n"
            "       speed_limit, speed_limit_unit, direction, applies_when, basis, quality_flags, publisher, license, attribution\n"
            f"FROM read_parquet([{', '.join(map(lit, urls))}])\n{NEAR}ORDER BY meters_away LIMIT 20;")


def reach(url):
    """SQL that takes the files of all kinds that reach the place from the list itself: 30 addresses would hide the query."""
    return (f"SET VARIABLE files = (  -- of all kinds, those that reach the place\n  SELECT list(f.url) FROM (SELECT unnest(t.files) AS f FROM (SELECT unnest(tables) AS t FROM {lit(url)}))\n"
            "  WHERE getvariable('lon') BETWEEN f.box[1] AND f.box[3] AND getvariable('lat') BETWEEN f.box[2] AND f.box[4]);\n")


ONE_TABLE = "FROM read_parquet(getvariable('files'), hive_partitioning = true)\n"


def example_all(url):
    """All kinds near the place as one table."""
    return (f"{START}{reach(url)}SELECT type, {AWAY} AS meters_away, names.primary AS street, speed_limit, speed_limit_unit, aadt, aadt_unit, surface, lane_count, year, quality_flags, publisher, license, attribution\n"
            f"{ONE_TABLE}{NEAR}ORDER BY meters_away, type LIMIT 40;")


def example_side_by_side(url):
    """One row for each line of a publisher. Lists and not single values, because a line can have several rows of a kind."""
    return (f"{START}{reach(url)}SELECT publisher, geometry_hash, {AWAY.replace('geometry', 'any_value(geometry)')} AS meters_away, any_value(names.primary) AS street,\n"
            "       list(DISTINCT speed_limit || ' ' || speed_limit_unit) FILTER (speed_limit IS NOT NULL) AS limits, list(DISTINCT aadt) FILTER (aadt IS NOT NULL) AS volumes,\n"
            "       list(DISTINCT surface) FILTER (surface IS NOT NULL) AS surfaces, list(DISTINCT lane_count) FILTER (lane_count IS NOT NULL) AS lanes\n"
            f"{ONE_TABLE}{NEAR}GROUP BY publisher, geometry_hash ORDER BY meters_away LIMIT 20;")


HOW_TO = {  # what holds for one kind only; it stands with the files of that kind
    "speed_limits": [
        "speed_limit is the number and speed_limit_unit is km/h or mph. applies_when: the limit holds only then. direction: which traffic it is for, along (forward) or against (backward) the line as drawn.",
        "basis says whether the limit was set for this road (posted), is a general rule (statutory_default), was worked out by the publisher (estimated), or that the publisher does not say (unknown). The most common quality_flags: may_be_general_limit and general_limit_likely, the value is that of the general rule, and the publisher does not say that it was set here; suspected_class_default, it looks filled in by kind of road; differs_from_general_limit, a good sign, as somebody must have set it.",
        "An empty speed_limit means that no limit is known here. It does not mean that the street has none. In the Netherlands most rows with an empty speed_limit are cycle paths and footpaths, which can have the name of the street."],
    "speed_limit_areas": ["Zones drawn as areas and not as roads: the limit holds for the roads inside. The columns are those of speed_limits."],
    "traffic": [
        "aadt is the number of vehicles on an average day of the year. aadt_unit names the unit, vehicles/day.",
        "year is the year that the volume is for, and it can be old; count_year is the year of the count behind it, where the publisher says so. basis is counted, estimated or unknown.",
        "Many rows are points, the place of a counter, and say nothing about how far along the road the volume holds. The flag given_to_group: the volume was given to a group of roads and not counted on this one."],
    "road_attributes": [
        "One row has several values: surface, lane_count, iri_m_per_km (roughness), widths, shoulder, median, access_control. Most rows have only some of them, and an empty cell means that the publisher does not say.",
        "lane_count is for both directions together, or for the one direction that the line stands for. Each width means something else (lane_width_m, carriageway_width_m, paved_width_m, road_width_m and others): see the address under columns before you compare them.",
        "Flags that end in _one_value or _suspected_default: the value was probably filled in, such as two lanes on every road of a class."]}


def paper(edition, base, lists):
    """The text of combined.json."""
    first, url = next((x for x in lists if x["type"] == "speed_limits"), None), f"{base}/{edition}/{LIST}"
    every = ALL_KINDS <= {x["type"] for x in lists}
    return {"release": edition, "collection": f"Road Commons, {hosting.SITE}",
            "about": "Speed limits, traffic volumes and road attributes such as surface and lanes, as road agencies publish them: all sources in one data set, with a folder for each kind (type). Take one kind, or read all as one table. A row is what one publisher says about one stretch of road (or one sign or counter), for one kind. Where two publishers have the same road there are two rows, and they can differ: nothing was merged or chosen.",
            "how_to_read": [f"Read only the rows near your place: compare the column bbox ({', '.join(geoparquet.SIDES)}, in degrees) with your own box, as in the examples. Then a query needs some MB and not the whole files. Files whose box here (west, south, east, north) does not touch your place can be left out.",
                            "Only one kind: take the files of that type. Several kinds: read their files together, as one table. Every file has the same columns, and those of the other kinds are empty in a row. type says what a row is about; it stands in the name of the folder, and most programs make a column of it (in DuckDB hive_partitioning = true). year, basis, direction and quality_flags speak only of the kind of their own row.",
                            f"geometry_hash is the same in all rows drawn on the same line or point, to about 1 cm. Within one publisher it brings a limit, a volume and a surface together. A line can have several rows of a kind, for each direction, condition or year. Most lines have only one kind, and two publishers hardly ever draw a road alike, so it does not match their roads. It changes when a line is drawn anew; row_key follows a stretch from release to release.",
                            "Search by place, not only by name: many publishers give no street names (names.primary is empty), often the very ones whose limits are posted. A row without a name at the same distance as one with a name is most likely the same street; a side street runs at another angle. For a whole street, ask at several points along it.",
                            "No row means that nothing is known here, not that there is no limit, no traffic or no pavement. quality_flags are warnings, each explained at the address under columns. What to know about each kind stands with its files, under how_to_read.",
                            "In the United States the federal table is here for more than one year (dataset us_fhwa_hpms_2025, us_fhwa_hpms_2024 and older), and many states have a table of their own: the same road can have several rows. So never add up the length of rows from different datasets or of different kinds. Which year to take in which state is in the README.",
                            "rows_without_line: given only by road number and kilometer. They have no bbox and no geometry_hash, so ask for them by country and routes.",
                            "Name the publisher and the license of the rows you use: columns publisher, license, license_url and attribution. What else a publisher asks for is in SOURCES.csv, column conditions, by the column dataset."],
            "readme": f"{base}/{edition}/README.md", "columns": f"{base}/{edition}/FIELDS.md", "sources": f"{base}/{edition}/SOURCES.csv", "credits": f"{base}/{edition}/ATTRIBUTION.md", "no_warranty": f"{release.NO_WARRANTY} {release.NO_CONDITION}",
            **({"example_for_duckdb": example([f["url"] for f in first["files"]])} if first else {}),
            **({"example_all_kinds": example_all(url), "example_kinds_side_by_side": example_side_by_side(url)} if every else {}),
            "tables": [{"type": x["type"], "how_to_read": HOW_TO[x["type"]]} | {k: v for k, v in x.items() if k not in ("type", "how_to_read")} for x in lists]}


def run(home, out, type_, row_group=ROWS, aim=700, con=None):
    """Returns the rows of the checks. Raises SystemExit, and gives no file its name, if anything differs."""
    home, out = pathlib.Path(home).resolve(), pathlib.Path(out).resolve()
    if places.inside(out, home) or places.inside(home, out):
        raise SystemExit(f"{out}: a finished edition never changes, so the combined files go into a folder of their own")
    there = json.loads((out / LIST).read_text(encoding="utf-8")) if (out / LIST).exists() else None
    if there and there.get("release") != home.name:
        raise SystemExit(f"{out} has the files of the edition {there.get('release')}")
    index, folder = tables_in(home, type_), out / f"type={type_}"
    if any(folder.glob("*.parquet")):
        raise SystemExit(f"{folder} has files already")
    edition, base, checks, tmp = home.name, hosting.BASE, [], None
    if not con:
        places.folder("RST_TMP").mkdir(parents=True, exist_ok=True)
        con = connect(tmp := tempfile.mkdtemp(prefix="combined.", dir=places.folder("RST_TMP")))
    try:
        t0 = time.time()
        folder.mkdir(parents=True, exist_ok=True)
        t = Table(con, type_, index, [r["file"] for k in TYPES for r in (index if k == type_ else tables_in(home, k, False))])
        print(f"{type_}: {len(index)} tables, {sum(int(r['rows']) for r in index):,} rows, {sum(int(r['bytes']) for r in index) / 1e6:,.0f} MB, {len(t.out())} columns", flush=True)
        t.load()
        want = t.sums(t.rows())
        print(f"  read once: {time.time() - t0:.0f} s", flush=True)
        made = write(t, folder, edition, aim, row_group)
        t0 = time.time()
        checks, wrong = compare(t, made, want)
        print(f"  read back and compared: {time.time() - t0:.0f} s", flush=True)
        if wrong:
            raise SystemExit("\n".join([f"{folder}: the files keep the ending .part, because", *wrong]))
        files = []
        for m in made:
            path = m["part"].relative_to(out).as_posix().removesuffix(".part")
            files.append({"url": f"{base}/{edition}/{path}", "path": path, "rows": m["rows"], "rows_without_line": m["rows_without_line"], "box": m["box"] and [round(x, 5) for x in m["box"]], "bytes": m["bytes"],
                          "sha256": safely.sha256(m["part"])})
        mine = {"type": type_, "datasets": len({r["id"] for r in index}), "rows": sum(m["rows"] for m in made), "rows_without_line": sum(m["rows_without_line"] for m in made), "bytes": sum(m["bytes"] for m in made), "files": files}
        for m in made:  # only when all are right
            safely.place(m["part"], m["part"].with_name(m["part"].name.removesuffix(".part")))
        lists = sorted([x for x in (there or {}).get("tables", []) if x["type"] != type_] + [mine], key=lambda x: list(TYPES).index(x["type"]))
        release.write(out / LIST, json.dumps(paper(edition, base, lists), indent=1, ensure_ascii=False) + "\n")
        return checks
    finally:
        if checks:
            release.write(out.with_name(f"{out.name}.{type_}.checks.csv"), release.as_csv(checks, list(checks[0])))
        if tmp:
            con.close()
            shutil.rmtree(tmp, ignore_errors=True)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("edition", type=pathlib.Path)
    p.add_argument("out", type=pathlib.Path)
    p.add_argument("--type", choices=TYPES, help="all that the edition has, if not given")
    p.add_argument("--rows", type=int, default=ROWS, help="rows in a row group")
    p.add_argument("--mb", type=int, default=700, help="MB of a file to aim at")
    a = p.parse_args()
    t0, checks = time.time(), []
    there = {r["theme"] for r in release.read_index(a.edition / "index.csv")} if (a.edition / "index.csv").exists() else TYPES
    try:
        for type_ in [a.type] if a.type else [t for t in TYPES if t in there]:
            checks += run(a.edition, a.out, type_, a.rows, a.mb)
    except duckdb.Error as e:
        sys.exit(f"DuckDB: {e}")
    if not checks:
        sys.exit(f"{a.edition} has no table of the types {', '.join(TYPES)}")
    print(f"{a.out}: {len(checks)} tables, {sum(c['rows'] for c in checks):,} rows, {sum(c['km'] for c in checks):,.0f} km as in the index, in {(time.time() - t0) / 60:.1f} min")


if __name__ == "__main__":
    main()
