"""Raw files of one area -> one GeoParquet file per table, in the common schema."""
import contextlib, gzip, importlib, json, os, pathlib, re, shutil, tempfile, zipfile

from . import attributes, checked, controls, limits, offline, safely
from .checked import lit
from .fetch import fill, missing

COMMON = {  # column: SQL type, in output order. Described in rst/README.md.
    "source_id": "varchar", "source_record_id": "varchar", "area": "varchar", "county": "varchar",
    "road_name": "varchar", "road_ref": "varchar", "route_id": "varchar", "route_from": "double", "route_to": "double",
    "direction": "varchar", "road_type": "varchar",
    "functional_class": "varchar", "functional_class_original": "varchar",
    "length_source_m": "double", "length_m": "double", "year": "integer",
}
TABLES = {
    "speed_limits": {"speed_limit_original": "varchar", "speed_limit_unit": "varchar", "speed_limit": "double",
                     "speed_limit_kmh": "double", "basis": "varchar"},
    "traffic": {"aadt_original": "varchar", "aadt_unit": "varchar", "aadt": "double", "basis": "varchar",
                "measured_date": "date", "aadt_single_unit": "double", "aadt_combination": "double",
                "k_factor_pct": "double", "directional_factor_pct": "double"},
}
TABLES["observed_speeds"] = {"mean_speed_original": "varchar", "mean_speed_unit": "varchar", "mean_speed": "double", "mean_speed_kmh": "double", "basis": "varchar"}
TABLES["speed_limit_areas"] = TABLES["speed_limits"]  # limits for every road inside an outline; no lengths
TABLES["road_attributes"] = attributes.columns()  # several values a row, made by attributes.py
OWN = {t: m for m in (limits, controls) for t in m.COLUMNS}  # tables with a module of their own: restrictions and clearances (limits.py), controls (controls.py)
TABLES |= limits.COLUMNS | controls.COLUMNS
BASES = ("posted", "statutory_default", "counted", "estimated", "unknown")
# What stands behind an estimated volume. Every row of basis `estimated` has exactly one of these: a config gives the first two where the publisher says it, and the rest get the last. `given_to_group` (rst/grouped.py) is not one of them: that is our finding, and the basis of such a row stays `unknown`.
ESTIMATES = ("estimate_from_count", "estimate_without_count", "estimate_unexplained")
LENGTH = "coalesce(length_source_m, ST_Length_Spheroid(geometry))"
# The order of the rows in every file, stated only here. By place first, so that a row group covers a small area and a reader can skip the others; the public files keep this order. Thousands of rows can share
# a cell of that curve, so the rest makes it total: the same raw files give the same file, whatever the threads did. Rows that are alike to the end are the same row.
PLACE = "case when not ST_IsEmpty(ST_Centroid(geometry)) then ST_Hilbert(ST_Centroid(geometry), {'min_x': -180, 'min_y': -90, 'max_x': 180, 'max_y': 90}::BOX_2D) end"
ORDER = "route_id, route_from, route_to, source_record_id, direction, md5_number(to_json(whole)::varchar)"  # whole: the name that the query gives its rows, without the columns that added_columns adds, such as the day
KMH = {"mph": 1.609344, "km/h": 1.0}

# compass(line, 'north east' or 'North East'): `forward` if the traffic goes along the line as it is drawn, `backward` if against it. The bearing from the first point to the last has to be within 60 degrees of
# the word, or of its opposite; else null, as for a line in several parts where one does not begin at the end of the one before, because such a line has no one way. The parts are checked in the file's order.
COMPASS = ("""create or replace temp macro ends_of(line) as case when line is null or ST_IsEmpty(line) then [] else list_transform(ST_Dump(line), lambda d:
        [ST_X(ST_StartPoint(d.geom)), ST_Y(ST_StartPoint(d.geom)), ST_X(ST_EndPoint(d.geom)), ST_Y(ST_EndPoint(d.geom))]) end""",
    """create or replace temp macro turned_from(ends, word) as abs((degrees(atan2((ends[-1][3] - ends[1][1]) * cos(radians(ends[1][2])), ends[-1][4] - ends[1][2]))
        - 45 * (list_position(['north', 'north east', 'east', 'south east', 'south', 'south west', 'west', 'north west'], lower(word)) - 1) + 900) % 360 - 180)""",
    """create or replace temp macro way_of(ends, word) as case when len(ends) = 0 or (ends[-1][3] = ends[1][1] and ends[-1][4] = ends[1][2])
        or not coalesce(list_bool_and(list_transform(range(1, len(ends)), lambda k: abs(ends[k][3] - ends[k + 1][1]) < 1e-6 and abs(ends[k][4] - ends[k + 1][2]) < 1e-6)), true) then null
        when turned_from(ends, word) <= 60 then 'forward' when turned_from(ends, word) >= 120 then 'backward' end""",
    "create or replace temp macro compass(line, word) as way_of(ends_of(line), word)")


ASIDE = None  # in a process of side_by_side.py: a folder of its own. DuckDB gives what it puts aside the same names in every process, so two that share a folder, as `.tmp` where they were started, spoil each other's files


def connect(tmp=None, cfg=None):
    import duckdb
    # The setting, here and in every script that opens a connection of its own, keeps geometry columns from being repacked: after that DuckDB 2.0.0 and 2.0.1
    # lose rows of tables in memory where a function of the geometry filters them (duckdb#29554). It can go once pyproject.toml asks for a version with the mend
    # (2.0.2 if duckdb#29883 is in it, else 2.1) and `python handback/duckdb-rows/report.py` shows 0 lost with that version.
    con = duckdb.connect(config={"geometry_minimum_shredding_size": -1})
    con.execute(f"{offline.NO_HTTP}install spatial; load spatial; set memory_limit='{os.environ.get('RST_MEMORY', '6GB')}'; "
                f"set threads={int(os.environ.get('RST_THREADS', 3))}; set geometry_always_xy=true; set preserve_insertion_order=false; set timezone='UTC'")  # else a date depends on where the computer stands: Dordogne's orders were a day early on the Mac
    if not tmp and ASIDE:
        tmp = tempfile.mkdtemp(dir=ASIDE)
    if tmp:
        con.execute(f"set temp_directory={lit(tmp)}; set max_temp_directory_size='50GB'")
    # Instead of any_value, where a group can have only one value: stops if it has two. See picks.py.
    con.execute("create or replace temp macro the_one(x) as if(min(x) is distinct from max(x), error('two values where the config says there is one: ' || left(min(x)::varchar, 80) || ' and ' || left(max(x)::varchar, 80)), min(x))")
    for sql in COMPASS:
        con.execute(sql)
    for name in (cfg or {}).get("extensions", []):
        checked.name(name, f"{cfg.get('id')}: a name under extensions")
        con.execute(f"install {name}; load {name}")
    if "straight(" in str((cfg or {}).get("read")):  # lines with true curves
        from . import curves
        curves.register(con)
    return con


def flag_list(rules):
    """{flag: SQL condition} -> SQL for the list of flags that hold."""
    items = ", ".join(f"case when {cond} then {lit(name)} end" for name, cond in rules.items())
    return f"list_filter([{items}]::varchar[], lambda f: f is not null)"


def value_sql(t, where="the table"):
    """(normalised value, flag rules). A value that is a code or out of range becomes null and is flagged;
    the publisher's text always stays in *_original."""
    raw, (lo, hi) = f"trim({t.get('value_sql') or t['value']})", checked.span(t["valid_range"], f"{where}: valid_range")
    codes = [(checked.code(c, f"{where}: a code of no_value_codes"), f) for c, f in (t.get("no_value_codes") or {}).items()]
    is_code = f"{raw} in ({', '.join(c for c, _ in codes)})" if codes else "false"
    number = f"try_cast({raw} as double)"
    value = f"case when not ({is_code}) and {number} between {lo} and {hi} then {number} end"
    rules = {flag: f"{raw} in ({', '.join(c for c, f in codes if f == flag)})" for flag in dict.fromkeys(f for _, f in codes)}
    rules["not_a_number"] = f"not ({is_code}) and {raw} is not null and {number} is null"
    rules["out_of_range"] = f"not ({is_code}) and not ({number} between {lo} and {hi})"
    return value, rules


def extra_json(attributes):
    """{name: SQL expression} -> SQL for a JSON object of the values that are not null, or null if none is."""
    pairs = ", ".join(f"{lit(name)}, {sql}" for name, sql in (attributes or {}).items())
    return f"nullif(json_merge_patch('{{}}', json_object({pairs}))::varchar, '{{}}')::json" if pairs else "null::json"


def table_flags(table, t, where="the table"):
    if table == "observed_speeds":
        return {}
    if table != "traffic":
        rules = {"unusual_step": f"value % {5 if t['unit'] == 'mph' else 10} <> 0"}
        if t.get("usual_values"):
            rules["unusual_step"] += f" and value not in ({', '.join(str(checked.number(v, f'{where}: a value of usual_values')) for v in t['usual_values'])})"
        if t.get("applies_when"):
            rules["conditional_limit"] = "applies_when is not null"
        if t.get("other_limits"):
            rules["other_limit_on_line"] = "source_record_id in (select id from other_limits)"
        return rules
    return {"measured_date_missing": "measured_date is null",
            "measured_date_implausible": "year(measured_date) < 1980 or year(measured_date) > year + 1",
            "measured_over_5_years_old": "year(measured_date) between 1980 and year - 6",
            "trucks_exceed_total": "coalesce(aadt_single_unit, 0) + coalesce(aadt_combination, 0) > value",
            ESTIMATES[-1]: f"basis = 'estimated' and not list_has_any(flags_, {list(ESTIMATES[:-1])})"}


def suspected_class_defaults(con, rule, class_lengths):
    """{class: values} where nearly every km of a minor road class has a value and one or two values hold nearly all
    of it. Real signs and counts vary more, so these look filled in by class."""
    out = {}
    if rule and rule.get("network") == "rows":  # the source has a row for every road, with or without a value
        class_lengths = dict(con.execute(f"select functional_class_original, sum({LENGTH}) from rows_ group by 1").fetchall())
    for cls in rule["classes"] if rule else []:
        total = class_lengths.get(cls) or 0
        tops = con.execute(f"""select value, round(sum({LENGTH}), 3) m from rows_ where functional_class_original = ? and value
            is not null group by 1 order by 2 desc nulls last, 1""", [cls]).fetchall()
        have = sum(m or 0 for _, m in tops)
        top = tops[:rule["top_values"]]
        if total and have / total >= rule["min_coverage"] and sum(m or 0 for _, m in top) / have >= rule["min_share"]:
            out[cls] = [v for v, _ in top]
    return out


def repeated_values(con, rule):
    """{class: values} where one value holds an unlikely share of a class over many routes, as when a class average is
    copied to uncounted roads. Values below 100 or ending in 0 or 5 repeat naturally, so they need a larger share."""
    out = {}
    for cls, v in con.execute("""select cls, value from (select functional_class_original cls, value,
            sum(length_source_m) m, sum(m) over (partition by cls) total, count(distinct route_id) routes
            from rows_ where value is not null group by 1, 2)
            where routes >= ? and m >= total * case when value % 5 = 0 or value < 100 then ? else ? end order by cls, round(m, 3) desc, value""",
            [rule["min_routes"], rule["min_share_round"], rule["min_share"]]).fetchall() if rule else []:
        out.setdefault(cls or "", []).append(v)
    return out


NEAR, CELL, LONG = 0.00002, 0.0005, 4  # degrees: about 2 m; the side of a cell, some 50 m; and a piece of more than so many cells is looked for by its shape
PARALLEL = "abs(cos(a_heading - b_heading)) > 0.9"


def has_join(con, sql):
    """Whether DuckDB makes this query with a join, after which the rows come in any order, whatever preserve_insertion_order says. It makes one of a long IN (...) too, and a rule in release_known.yaml may have such."""
    return bool(re.search(r'(?i)"name":\s*"[^"]*(join|cross_product)', con.execute(f"explain (format json) {sql}").fetchall()[0][1]))


def pieces_beside(con, relation, strip=5_000_000):
    """relation(id, value, geometry) -> two temp tables. `line_pieces` (id, value, x1, y1, x2, y2, x, y, heading, m; its rowid is s): each two-point piece s of a line, its middle and its length in meters. `line_others` (s, a, b, differs, along, beside):
    for piece s of row a every other row b, or another value of the same id, whose line passes within NEAR of the middle; `along`: in nearly the same direction or the opposite one; `beside`: so that the middle lies between the ends of a piece of b.
    A piece lies on its own line, which is not said there. Nearly all pieces have no other line beside them, so this is much less than all pairs.
    Pieces are found by the cells of a grid, with plain numbers; ST_DWithin has the last word on what they find. Worked out for about `strip` pieces at a time, because the join has to fit in memory."""
    # The kind of shape is asked in the column and not in `where`: there DuckDB 2.0.1 loses rows of a table in memory (tests/test_repacked.py).
    deep = con.execute(f"select coalesce(bool_or(ST_HasZ(geometry) or ST_HasM(geometry)), false) from ({relation})").fetchone()[0]  # rare; two points of one place at two heights are a piece too
    points, x, y = ("json_extract(ST_AsGeoJSON(g), '$.coordinates')::double[][]", "[1]", "[2]") if deep else ("g::linestring_2d", ".x", ".y")
    con.execute(f"""create or replace temp table line_pieces as
        with p as (select id, value, unnest(if(ST_Dimension(geometry) = 1, ST_Dump(geometry), [])).geom g from ({relation}) where value is not null),
        q as (select id, value, {points} c from p),
        r as (select id, value, unnest(c[:-2]) u, unnest(c[2:]) v from q),
        t as (select id, value, u{x} x1, u{y} y1, v{x} x2, v{y} y2 from r where u <> v)
        select *, (x1 + x2) / 2 x, (y1 + y2) / 2 y, atan2(y2 - y1, (x2 - x1) * cos(radians(y1))) heading, ST_Distance_Spheroid(ST_Point(x1, y1), ST_Point(x2, y2)) m from t""")  # no row_number() here: DuckDB makes all of such a query with one thread
    con.execute("create or replace temp table line_others as select rowid s, id a, id b, true differs, true along, true beside from line_pieces limit 0")
    parts = con.execute("select count(*) from line_pieces").fetchone()[0] // strip + 1
    cuts = con.execute(f"select approx_quantile(y, {[k / parts for k in range(1, parts)]}) from line_pieces").fetchone()[0] if parts > 1 else []
    edges, wide = [-91.0, *sorted(set(cuts)), 91.0], NEAR * 1.001  # a little more than NEAR, so that rounding loses nothing
    span = lambda a, b: f"range(floor((least({a}, {b}) - {wide}) / {CELL})::int, floor((greatest({a}, {b}) + {wide}) / {CELL})::int + 1)"
    large = f"greatest(abs(x1 - x2), abs(y1 - y2)) > {LONG * CELL}"
    both = "a.s, a.id a, b.id b, a.value <> b.value differs, a.x, a.y, a.heading a_heading, b.heading b_heading, b.x1, b.y1, b.x2, b.y2"
    other = "(a.id <> b.id or a.value <> b.value)"
    line = "ST_MakeLine(ST_Point(x1, y1), ST_Point(x2, y2))"
    where_on = "((x - x1) * (x2 - x1) * pow(cos(radians(y1)), 2) + (y - y1) * (y2 - y1)) / (pow((x2 - x1) * cos(radians(y1)), 2) + pow(y2 - y1, 2))"  # 0 at the start of b's piece, 1 at its end
    for south, north in zip(edges, edges[1:]):
        here = f"(select rowid s, * from line_pieces where y >= {south!r} and y < {north!r})"
        there = f"(select * from line_pieces where greatest(y1, y2) >= {south - 0.0001!r} and least(y1, y2) <= {north + 0.0001!r} and"
        con.execute(f"""create or replace temp table line_near as
            select {both} from {here} a join (select *, unnest({span('y1', 'y2')}) cy from (select *, unnest({span('x1', 'x2')}) cx from {there} not {large}))) b
                on floor(a.x / {CELL})::int = b.cx and floor(a.y / {CELL})::int = b.cy
                where {other} and a.x between least(b.x1, b.x2) - {wide} and greatest(b.x1, b.x2) + {wide} and a.y between least(b.y1, b.y2) - {wide} and greatest(b.y1, b.y2) + {wide}
                    and abs((b.x2 - b.x1) * (a.y - b.y1) - (b.y2 - b.y1) * (a.x - b.x1)) <= {wide} * sqrt(pow(b.x2 - b.x1, 2) + pow(b.y2 - b.y1, 2))
            union all select {both} from (select *, ST_Point(x, y) middle from {here}) a join (select *, {line} line from {there} {large})) b on ST_DWithin(a.middle, b.line, {NEAR}) where {other}""")
        con.execute(f"""insert into line_others select s, a, b, bool_or(differs), bool_or({PARALLEL}), bool_or({PARALLEL} and {where_on} between -0.0001 and 1.0001)
            from (select * from (select *, ST_DWithin(ST_Point(x, y), {line}, {NEAR}) near from line_near) where near) group by all""")
    con.execute("drop table line_near")


def line_overlaps(con, relation, strip=5_000_000):
    """relation(id, value, geometry) -> temp table `line_pairs`: for each two-point piece s of row a, every row b whose line
    passes within about 2 m of its middle in nearly the same direction (or the opposite one). Lines digitised with different points still match; b includes a itself.
    `beside`: that middle also lies between the ends of a piece of b. False where b only begins or ends there, as the next section of the same road does.
    Where only the length counts, each stretch once, pieces_beside() gives it without this table, which has a row for every piece."""
    pieces_beside(con, relation, strip)
    con.execute("""create or replace temp table line_pairs as
        select o.s, o.a, o.b, p.m, o.differs, o.beside from line_others o join line_pieces p on p.rowid = o.s where o.along and o.a <> o.b
        union all select p.rowid, p.id, p.id, p.m, coalesce(o.differs, false), true from line_pieces p left join (select s, differs from line_others where a = b) o on o.s = p.rowid where p.y >= -91 and p.y < 91""")
    con.execute("drop table line_pieces; drop table line_others")


def find_other_limits(con):
    """Table `other_limits`: rows that share at least 20 m, or nearly all of a shorter length, with rows that have
    another value. Below 5 m it cannot be told from a road that merely crosses."""
    line_overlaps(con, "select source_record_id id, value, geometry from rows_")
    con.execute("""create or replace temp table other_limits as
        with shared as (select a id, sum(m) m from (select a, s, min(m) m from line_pairs where differs group by a, s)
                group by a union all select b, sum(m) from line_pairs where differs group by b),
        whole as (select source_record_id id, ST_Length_Spheroid(geometry) length_m from rows_)
        select distinct id from shared join whole using (id) where m >= greatest(5, least(20, 0.9 * length_m))""")


def any_of(suspects):
    return " or ".join(f"(coalesce(functional_class_original, '') = {lit(c)} and value in ({', '.join(map(str, v))}))"
                       for c, v in suspects.items()) or "false"


def place(sql, cfg, area, folder):
    """Fills in {dir}, the area's raw folder, and the area's values from the config. All paths stand between quotes in the SQL."""
    in_zip = lambda m: checked.inner(inside(pathlib.Path(folder) / m[1].replace("''", "'"), m[2].replace("''", "'")))  # the folders in a zip have the publisher's names
    return re.sub(r"\{in:([^:{}]+):([^:{}]+)\}", in_zip, checked.fill(sql, cfg, area)).replace("{dir}", checked.inner(folder))


def inside(archive, name):
    """GDAL's path of the one file called `name` in a zip, in whatever folder it is: {in:<zip>:<name>} in `read`. *.shp stands for the only .shp, for a zip whose names are in another alphabet and an old encoding."""
    with zipfile.ZipFile(archive) as z:
        files = [(n, n.rsplit("/", 1)[-1].lower()) for n in z.namelist()]
        found = [n for n, last in files if (last.endswith(name[1:].lower()) if name.startswith("*.") else last == name.lower())]
    if len(found) != 1:
        raise ValueError(f"{archive.name} has {len(found)} files called {name}, not one")
    return f"/vsizip/{archive}/{found[0]}"


def converters(cfg):
    """The modules named under `converter`: one name or a list."""
    names = cfg.get("converter") or []
    return [importlib.import_module(checked.name(n, f"{cfg.get('id')}: converter", r"rst\.[a-z_]+", "a program of ours, such as rst.outline")) for n in ([names] if isinstance(names, str) else names)]


def not_fetched_yet(con, cfg, source):
    """SQL for the columns that `fetch` asks a Socrata publisher for and that pages from before do not have: null until the next fetch. A wrong name never gets here, for the publisher refuses it."""
    f = cfg.get("fetch") or {}
    if cfg.get("read") or f.get("method") != "socrata":
        return ""
    there = {d[0].lower() for d in con.execute(f"select * from {source} limit 0").description}
    return "".join(f", null::varchar as {c}" for c in f["columns"].split() if checked.name(c, f"{cfg['id']}: a column of fetch").lower() not in there)


def convert_area(con, cfg, area, pages, out, class_lengths, meta=None, may_be_empty=True):
    """pages: a CSV glob or list, read as text; if the config has `read`, the folder that its {dir} stands for.
    Writes <out>/<table>/<area>.parquet, returns the suspect values it flagged."""
    for c in cfg["columns"]:
        checked.one_of(c, (*COMMON, "geometry"), f"{cfg['id']}: a name under columns")
    source = f"({place(cfg['read'], cfg, area, pages)})" if cfg.get("read") else \
        f"read_csv({pages if isinstance(pages, list) else lit(pages)}, header=true, all_varchar=true, nullstr='')"
    con.execute(f"create or replace temp view raw as select *{not_fetched_yet(con, cfg, source)}, {lit(area)} as area from {source}")
    for module in converters(cfg):  # optional: modules whose prepare(con, cfg, area, pages) replaces the view `raw`, one after the other
        module.prepare(con, cfg, area, pages)
    from . import provenance
    suspects = {}
    for table, t in cfg["tables"].items():
        checked.one_of(table, TABLES, f"{cfg['id']}: a name under tables")
        where = f"{cfg['id']}, {table}"
        if table == "road_attributes":
            suspects[table] = attributes.write(con, cfg, area, table, t, out / table / f"{area}.parquet", meta)
            continue
        if table in OWN:
            OWN[table].write(con, cfg, area, table, t, out / table / f"{area}.parquet", meta)
            suspects[table] = {}
            continue
        t = t | {"unit": fill(t["unit"], cfg, area)}  # one publisher's files can differ in unit
        if table != "traffic":
            checked.one_of(t["unit"], KMH, f"{where}: unit")
        value, value_rules = value_sql(t, where)
        own = t.get("columns") or {}  # measures, and common columns that differ in this table
        cols = {**{c: "null" for c in COMMON}, "source_id": lit(provenance.area_id(cfg, area)), "area": "area", **cfg["columns"],
                **{c: sql for c, sql in own.items() if c in COMMON}}
        cols.pop("length_m")
        drawn = cfg.get("geometry") != "none"  # else a table of sections whose lines are not published
        geometry = cols.pop("geometry") if drawn else "null::geometry"
        extra = {c: ty for c, ty in TABLES[table].items() if c in ("measured_date", "aadt_single_unit",
                 "aadt_combination", "k_factor_pct", "directional_factor_pct")}
        typed = [f"({cols[c]})::{COMMON[c]} as {c}" for c in cols]
        typed += [f"({own.get(c, 'null')})::{ty} as {c}" for c, ty in extra.items()]
        typed += [f"{extra_json({**(cfg.get('extra') or {}), **(t.get('extra') or {})})} as extra"]
        if t.get("applies_when"):
            typed.append(f"({t['applies_when']})::varchar as applies_when")
        con.execute(f"""create or replace temp table rows_ as select {', '.join(typed)},
            {t['value']} as original, {value} as value, {t['basis']} as basis, {geometry} as geometry,
            {flag_list({**(cfg.get('flags') or {}), **(t.get('flags') or {}), **value_rules})} as flags_ from raw where {t['where']}""")
        if not may_be_empty and not con.execute("select count(*) from rows_").fetchone()[0]:  # DuckDB reads some files, such as a GeoJSON it cannot make out, as empty
            raise ValueError(f"{area}, {table}: no rows were read")
        bad = con.execute(f"select distinct basis from rows_ where basis not in {BASES} or basis is null").fetchall()
        if bad:
            raise ValueError(f"{table}: basis must be one of {BASES}, got {bad}")
        if odd := con.execute(f"select count(*) from rows_ where len(list_intersect(flags_, {list(ESTIMATES)})) > if(basis = 'estimated', 1, 0)").fetchone()[0]:
            raise ValueError(f"{area}, {table}: {odd} rows have two of {ESTIMATES}, or one without being estimated")
        found = {"suspected_class_default": suspected_class_defaults(con, t.get("class_default"), class_lengths),
                 "repeated_value": repeated_values(con, t.get("repeated_value"))}
        suspects[table] = {flag: v for flag, v in found.items() if v}
        if t.get("other_limits"):
            find_other_limits(con)
        rules = {**table_flags(table, t, where), **{flag: any_of(v) for flag, v in found.items()},
                 **({"geometry_missing": "geometry is null or ST_IsEmpty(geometry)",
                     "length_mismatch": "abs(length_m - length_source_m) > greatest(50, 0.2 * length_source_m)"} if drawn else {})}
        if table == "observed_speeds":
            measures = f"original as mean_speed_original, {lit(t['unit'])} as mean_speed_unit, value as mean_speed, round(value * {KMH[t['unit']]}, 1) as mean_speed_kmh, basis"
        elif table != "traffic":
            measures = f"original as speed_limit_original, {lit(t['unit'])} as speed_limit_unit, value as speed_limit, " \
                       f"round(value * {KMH[t['unit']]}, 1) as speed_limit_kmh, basis" \
                       + (", applies_when" if t.get("applies_when") else "")
        else:
            measures = f"original as aadt_original, {lit(t['unit'])} as aadt_unit, value as aadt, basis, " + ", ".join(extra)
        path = out / table / f"{area}.parquet"
        path.parent.mkdir(parents=True, exist_ok=True)
        safely.table(con, f"""select {'* exclude (geometry)' if drawn else '*'}, {provenance.added_columns(meta)} {", ST_SetCRS(geometry, 'EPSG:4326') as geometry" if drawn else ''}
            from (select {', '.join(COMMON)}, {measures}, list_concat(flags_, list_filter({flag_list(rules)}, lambda f: not list_contains(flags_, f))) as flags, extra {', geometry' if drawn else ''}
                from (select *, case when ST_Dimension(geometry) = 1 then ST_Length_Spheroid(geometry) end as length_m from rows_)) whole
            order by {PLACE if drawn else 'source_record_id'}, {ORDER}""", path, provenance.parquet_options(meta or {"source_id": cfg["id"]}))
    con.execute("drop table if exists rows_")
    return suspects


def count_rows(con, cfg, area, out):
    """Where the rows of the view `raw` went: {read, table: {written, left_out, rule}}. The rule is the config's own `where`, the reason for what is left out."""
    account = {"read": con.execute("select count(*) from raw").fetchone()[0]}
    for table, t in cfg["tables"].items():
        written = con.execute(f"select count(*) from read_parquet({lit(out / table / f'{area}.parquet')})").fetchone()[0]
        rule = "a row without any of the attributes" if table == "road_attributes" else f"not ({t['where']})" if t["where"].strip() != "true" else None
        account[table] = {"written": written, "left_out": account["read"] - written, "rule": rule}
    return account


def account_problems(cfg, accounts, count):
    """Rows that went missing without a reason, from count_rows of every area. `whole` in the config, for a source cut into areas: {rows: SQL for the rows of the
    publisher's whole file, left_out: {reason: SQL for the rows it holds}}; count runs such SQL. An area that nobody listed is seen here."""
    out = [f"{area} {table}: {a['left_out']} of {account['read']} rows are left out and no rule says why" for area, account in accounts.items()
           for table, a in account.items() if table != "read" and a["left_out"] and not a["rule"]]
    if (whole := cfg.get("whole")) and set(cfg["areas"]) <= set(accounts):
        there, read = count(whole["rows"]), sum(a["read"] for a in accounts.values())
        left = {why: count(sql) for why, sql in (whole.get("left_out") or {}).items()}
        if there != read + sum(left.values()):
            out.append(f"the publisher's file has {there} rows; the areas read {read} and {sum(left.values())} are left out for a reason, so {there - read - sum(left.values())} are not accounted for")
    elif whole:
        out.append("rows of the whole file not compared: convert every area again")
    return out


@contextlib.contextmanager
def unpacked(cfg, folder, tmp):
    """The config with {unpacked} in `read` and in the SQL of `sample` filled in: a folder in tmp with the contents of the zips named in `unpack`, for as long as
    it is needed. For large databases, which cannot be read well inside a zip. `unpack_as: gzip` writes every file as <name>.gz there, for text that is many times larger than its zip."""
    if not cfg.get("unpack"):
        yield cfg
        return
    with tempfile.TemporaryDirectory(dir=tmp, prefix=f"{cfg['id']}_") as there:
        for name in cfg["unpack"]:
            with zipfile.ZipFile(folder / name) as z:
                if cfg.get("unpack_as") != "gzip":
                    z.extractall(there)
                    continue
                for member in (m for m in z.infolist() if not m.is_dir()):
                    to = pathlib.Path(z.extract(member, there))  # extract() keeps the name inside the folder, whatever it says
                    with open(to, "rb") as plain, gzip.open(f"{to}.gz", "wb", compresslevel=1) as packed:
                        shutil.copyfileobj(plain, packed, 1 << 20)
                    to.unlink()
        put = lambda x: {k: put(v) for k, v in x.items()} if isinstance(x, dict) else x.replace("{unpacked}", checked.inner(there)) if isinstance(x, str) else x
        yield cfg | {k: put(cfg[k]) for k in ("read", "sample") if k in cfg}


def convert(cfg, raw, out, areas, tmp, metadata=lambda area: None):
    """metadata(area): what to write in that area's files."""
    con = connect(tmp, cfg)
    totals = json.loads((raw / "totals.json").read_text()) if cfg["fetch"].get("totals") else {"rows": []}
    suspects_path = out / "suspected_values.json"
    suspects = json.loads(suspects_path.read_text()) if suspects_path.exists() else {}
    accounts_path = out / "rows.json"
    accounts = json.loads(accounts_path.read_text()) if accounts_path.exists() else {}
    for area in areas:
        state = json.loads((raw / area / "state.json").read_text())
        if not state["done"]:
            raise SystemExit(f"{area} is not fully fetched")
        if gone := missing(cfg, area, raw / area, state):
            raise SystemExit(f"{area}: {', '.join(gone)} is in the config but was not fetched; run fetch again")
        # Named one by one: macOS leaves ._ files on exFAT that a glob would pick up.
        pages = raw / area if cfg.get("read") else [
            str(raw / area / f"p{i:05}.csv.gz") for i in range(1, state["pages"] + 1)]
        lengths = {r["class"]: r["length"] * cfg["fetch"]["totals"]["length_unit_m"] for r in totals["rows"] if r["area"] == area}
        with unpacked(cfg, raw / area, tmp) as c:
            suspects[area] = convert_area(con, c, area, pages, out, lengths, metadata(area), may_be_empty=False)
            accounts[area] = count_rows(con, c, area, out)
        print("converted", area, {t: s for t, s in suspects[area].items() if s} or "", flush=True)
        safely.data(suspects_path, json.dumps(suspects, indent=1, sort_keys=True).encode())
        safely.data(accounts_path, json.dumps(accounts, indent=1, ensure_ascii=False).encode())
