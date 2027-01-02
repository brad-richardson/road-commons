"""Which release of HPMS gives the limit, the volume or an attribute of a road. The rule stands in hpms_years.csv, by theme, state and road class: first_year
goes first, second_year is used where the first has no value, third_year where neither has one, and `none` means that the other years are wrong there and are not
used at all. A state that is not listed for a theme has 2025 only. A road has one year for one thing: its limit, or each of its attributes. It can have its surface from
one year and its lanes from another; `year` in the row says which year a value is for.

The release (rst/release.py), the map (map/lines.py) and the example queries in the release's README all take it from here. No table in out/ is changed.
The first two read the tables in out/, the queries read released ones, whose columns are those of overture_form.py.
A stretch is the same one in two years if a row's middle lies in a row of the other year, by route id and milepoint.

The sources in FILLS are there for the gaps alone. A release has only those of their rows, and in a row only those attributes, that no year before them has: see only_new(). So nobody who puts the tables together
gets two values for one road, also where a state gave its routes new ids (Arizona), which a query cannot see. The other tables go out whole."""
import csv, io, pathlib

from . import attributes, safely

FILE = pathlib.Path(__file__).with_suffix(".csv")
SOURCES = {"speed_limits": {"2024": "us_fhwa_hpms_2024", "2025": "us_fhwa_hpms_2025", "2022": "us_fhwa_hpms_2022"}, "traffic": {"2024": "us_fhwa_hpms_2024_traffic", "2025": "us_fhwa_hpms_2025"}}
ATTRIBUTES = {"2024": "us_fhwa_hpms_2024_attributes", "2025": "us_fhwa_hpms_2025_attributes", "2022": "us_fhwa_hpms_2022_attributes", "2016": "us_fhwa_hpms_2016_attributes"}
FILLS = ("us_fhwa_hpms_2022", "us_fhwa_hpms_2022_attributes", "us_fhwa_hpms_2024_attributes", "us_fhwa_hpms_2016_attributes")
ONLY_NEW = {"speed_limits": "only the roads for which no later year of HPMS has a limit", "road_attributes": "only what no later year of HPMS has: a value that a later year gives for the same road is empty here"}
VALUE = {"speed_limits": "speed_limit", "traffic": "aadt", "road_attributes": "has"}
OTHERS, NEVER, NEAR_M, SIDE_M = "all others", "none", 20, 100
THREE = (0.25, 0.5, 0.75)
SPOTS = {"us_fhwa_hpms_2024": (0.5,)}  # where on a row's line its position is compared, THREE if not named here; more than half of the spots have to lie near


def group(name):
    """What a road has once: all counts of lanes are one thing, and so are the widths of both shoulders."""
    return "lanes" if name.startswith("lanes") else "shoulder_width" if name.startswith("shoulder_width") else attributes.base(name)


# the line on which a row's position is compared: of a line in several parts the longest
SPINE = "if(ST_GeometryType(geometry)::varchar = 'MULTILINESTRING', list_max(list_transform(ST_Dump(geometry), lambda d: {'m': ST_Length(d.geom), 'line': d.geom})).line, geometry)"
GROUPS = {g: [a for a in attributes.ATTRIBUTES if group(a) == g] for g in dict.fromkeys(map(group, attributes.ATTRIBUTES))}


def has(columns):
    """SQL: the GROUPS of which a row has a value, among the columns that the tables have. One that was converted before a new attribute came in lacks its column."""
    there = {g: [a for a in names if a in columns] for g, names in GROUPS.items()}
    return "nullif(list_filter([" + ", ".join(f"if(coalesce({', '.join(f'{a}::varchar' for a in names)}) is not null, '{g}', null)" for g, names in there.items() if names) + "], lambda x: x is not null), []) as has, "



# turn 1: a year chosen for this road class; 2: the first year of the state; 3 and 4: the years that fill the gaps; empty: wrong there, not used.
# HPMS 2022 and 2024 have a row for the other side of divided roads as well, 2025 hardly ever; only one side is used.
ROWS = """WITH rule AS (FROM read_csv('{rule}', all_varchar = true) WHERE type = '{theme}'),
hpms AS (
  SELECT l.*, (l.route_from + l.route_to) / 2 AS middle,
    CASE l.hpms_year WHEN coalesce(c.first_year, s.first_year, '2025') THEN if(c.state IS NULL, 2, 1)
                   WHEN coalesce(c.second_year, s.second_year) THEN 3
                   WHEN coalesce(c.third_year, s.third_year) THEN 4 END AS turn
  FROM (SELECT *, {names}regexp_extract({source}, 'hpms_(....)', 1) AS hpms_year FROM read_parquet({tables})) l
  LEFT JOIN rule c ON c.state = l.area AND c.road_class = l.functional_class
  LEFT JOIN rule s ON s.state = l.area AND s.road_class = 'all others'
  WHERE l.{value} IS NOT NULL
    AND NOT (l.hpms_year < '2025' AND list_has_any(l.flags, ['non_inventory_direction', 'unbuilt'])))"""
COVERED = """EXISTS (
  SELECT 1 FROM hpms f WHERE f.turn < l.turn AND f.source_id <> l.source_id
    AND f.area = l.area AND f.route_id = l.route_id AND l.middle >= f.route_from AND l.middle < f.route_to)"""
COLUMNS = {"speed_limits": "l.speed_limit, l.speed_limit_unit, l.year", "traffic": "l.aadt, l.year, l.basis"}
OURS = {"names": "", "source": "source_id"}
RELEASED = {"names": "sources[1].dataset AS source_id, coalesce(region, country) AS area, quality_flags AS flags, names.primary AS road_name,\n    ", "source": "sources[1].dataset"}


def rules(theme="speed_limits"):
    with open(FILE, newline="", encoding="utf-8") as fh:
        return [r for r in csv.DictReader(fh) if r["type"] == theme]


def of_edition(there):
    """The text of hpms_years.csv for an edition that has these sources: without the years that it lacks, and without the rules that are left with 2025 alone."""
    with open(FILE, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    for r in rows:
        r |= {k: "" for k in ("second_year", "third_year") if r[k] not in ("", NEVER) and sources(r["type"])[r[k]] not in there}
    out = csv.DictWriter(text := io.StringIO(), list(rows[0]), lineterminator="\n")
    out.writeheader()
    out.writerows(r for r in rows if r["second_year"] or r["third_year"])
    return text.getvalue()


def sources(theme):
    """{year: source} of a theme, also of road_attributes, which has no doubtful years and no query."""
    return ATTRIBUTES if theme == "road_attributes" else SOURCES[theme]


def states(theme="speed_limits"):
    return list(dict.fromkeys(r["state"] for r in rules(theme)))


def wrong(source, area=None, theme="speed_limits"):
    """The rules by which this source's values are wrong, in one state or in all."""
    years = SOURCES[theme]
    return [r for r in rules(theme) if r["second_year"] == NEVER and years[r["first_year"]] != source and source in years.values() and area in (None, r["state"])]


def query(tables, theme="speed_limits", rule="hpms_years.csv"):
    """For people, on released tables: the values to use from all years, each stretch once. Attributes need none: nothing in the tables of the years before stands there twice."""
    return (ROWS.format(rule=rule, tables=tables, theme=theme, value=VALUE[theme], **RELEASED) +
            f"\nSELECT l.source_id, l.area, l.road_name, l.functional_class, {COLUMNS[theme]}, l.flags, l.geometry\nFROM hpms l\nWHERE l.turn IS NOT NULL AND NOT {COVERED};")


def rows_to_use(con, files, theme="speed_limits"):
    """Makes the temporary table hpms_use_<theme>(source_id, area, source_record_id, part, taken) for the tables of the listed states. part is `used`, `doubtful` (the
    other year is right there), `other_year` (a year that goes before has this stretch, or it is the other side of the road) or `renumbered`: as other_year, but only
    seen by position. The route has another id then, and the row lies less than 20 m from a line with a value of a year that goes before: its middle for the limits of 2024, two of
    three points for all else, because the middle of a long local road can lie on a crossing. Or, for volumes, it is the second carriageway of a road that the
    first year draws once: a one-way line less than 100 m from one with the same volume (within 10%) or twice as much (within 25%).
    taken: the attributes (GROUPS) of a row that a year before has on this road. A row whose attributes are not all taken is `used`."""
    use, value = f"hpms_use_{theme}", VALUE[theme]
    of_road, tables = theme == "road_attributes", "[" + ", ".join("'" + str(f).replace("'", "''") + "'" for f in files) + "], union_by_name=true"
    groups = has({c for c, *_ in con.execute(f"describe select * from read_parquet({tables})").fetchall()}) if of_road else "[$$v$$] as has, "
    names = OURS | {"names": groups} if of_road else OURS
    con.execute("create or replace temp table hpms_rows as " + ROWS.format(rule=str(FILE).replace("'", "''"), tables=tables, theme=theme, value=value, **names) +
                f" select source_id, area, source_record_id, route_id, route_from, route_to, middle, turn, road_type, {'null' if of_road else value}::double as v, {'has' if of_road else '[$$v$$]'} as has, {SPINE} as geometry, coalesce(ST_GeometryType({SPINE})::varchar = 'LINESTRING', false) as is_line from hpms")
    con.execute(f"""create or replace temp table {use} as with seen as (
        select l.source_id, l.area, l.source_record_id, list_distinct(flatten(list(list_intersect(l.has, f.has)))) as taken from hpms_rows l join hpms_rows f
        on f.turn < l.turn and f.source_id <> l.source_id and f.area = l.area and f.route_id = l.route_id and l.middle >= f.route_from and l.middle < f.route_to group by all)
        select l.source_id, l.area, l.source_record_id, l.has, coalesce(s.taken, []) as taken, case when l.turn is null then 'doubtful' when len(coalesce(s.taken, [])) = len(l.has) then 'other_year' else 'used' end as part
        from hpms_rows l left join seen s using (source_id, area, source_record_id)""")
    line = "ST_Scale(ST_Force2D(geometry), {}, 1.0)"  # a degree of longitude is made as long as one of latitude, so that 20 m are 20 m each way
    for area, turn, source, squeeze in con.execute("select area, turn, any_value(source_id), any_value(squeeze) from (select *, cos(radians(avg(ST_YMin(geometry)) over (partition by area))) as squeeze from hpms_rows where geometry is not null) "
                                                   "where turn > 2 group by 1, 2 order by 1, 2").fetchall():
        con.execute(f"create or replace temp table hpms_lines as select {line.format(squeeze)} as line, v, has from hpms_rows where area = '{area}' and turn < {turn} and source_id <> '{source}'")
        same, spots = "s.road_type = 'one_way' and (abs(s.v / l.v - 1) <= 0.1 or abs(2 * s.v / l.v - 1) <= 0.25)", SPOTS.get(source, THREE)
        for metres, test in [(NEAR_M, "true")] + [(SIDE_M, same)] * (theme == "traffic"):
            # two tables, or DuckDB compares every spot with every line. is_line is a column of the table, because DuckDB 2.0.1 loses rows where a function of the geometry filters a table in memory (tests/test_repacked.py)
            con.execute(f"""create or replace temp table hpms_spots as select source_record_id as id, road_type, v, fraction, ST_Buffer(ST_LineInterpolatePoint({line.format(squeeze)}, fraction), {metres / 111320}) as spot
                from (select unnest({list(spots)}::double[]) as fraction) cross join hpms_rows join {use} using (source_id, area, source_record_id) where area = '{area}' and turn = {turn} and part = 'used' and is_line""")
            con.execute(f"create or replace temp table hpms_near as select id, list(g) as near from (select id, g from (select s.id, s.fraction, unnest(l.has) as g from hpms_spots s join hpms_lines l on ST_Intersects(l.line, s.spot) where {test}) "
                        f"group by id, g having count(distinct fraction) > {len(spots) / 2}) group by id")
            con.execute(f"update {use} u set taken = list_distinct(list_concat(u.taken, list_intersect(u.has, n.near))) from hpms_near n where u.source_id = '{source}' and u.area = '{area}' and u.part = 'used' and u.source_record_id = n.id")
            con.execute(f"update {use} set part = 'renumbered' where source_id = '{source}' and area = '{area}' and part = 'used' and len(taken) = len(has)")
    con.execute(f"insert into {use} select source_id, area, source_record_id, has, has, 'other_year' from (select *, {groups} from read_parquet({tables})) t where {value if not of_road else 'has'} is not null "
                f"and not exists (select 1 from {use} u where u.source_id = t.source_id and u.area = t.area and u.source_record_id = t.source_record_id)")
    con.execute(f"alter table {use} drop column has")
    for t in ("rows", "spots", "lines", "near"):
        con.execute(f"drop table if exists hpms_{t}")


def only_new(con, table, theme, new):
    """Writes `new`: what a table of FILLS adds to the years before it, by the temp table that rows_to_use() made. The rows that are not used stay out. An attribute that a year before has on this road is empty, with its
    text, unit, date and flags, for the row stays for the sake of another one."""
    use, path, out = f"hpms_use_{theme}", str(table).replace("'", "''"), "* exclude (file_row_number, part, taken)"
    if theme == "road_attributes":
        have, given = {c: t for c, t, *_ in con.execute(f"describe select * from read_parquet('{path}')").fetchall()}, {}
        for g, names in GROUPS.items():
            for a in names:
                given |= {c: g for c in (a, f"{attributes.base(a)}_original", f"{attributes.base(a)}_unit") if c in have}
        given |= {"iri_date": group("iri_m_per_km")} if "iri_date" in have else {}
        flag = {attributes.base(a): g for g, names in GROUPS.items() for a in names} | {"lane_count": "lanes"}  # lane_count_total_of_both_sides
        which = f"regexp_extract(x, '^({'|'.join(sorted(flag, key=len, reverse=True))})_', 1)"
        theirs = "case " + " ".join(f"when {which} = '{b}' then '{g}'" for b, g in flag.items()) + " else '' end"
        out += " replace (" + ", ".join([*(f"case when not list_contains(taken, '{g}') then {c} end as {c}" for c, g in given.items()), f"list_filter(flags, lambda x: not list_contains(taken, {theirs})) as flags"]) + ")"
    safely.table(con, f"""select {out} from read_parquet('{path}', file_row_number = true) join {use} using (source_id, area, source_record_id) where part = 'used' order by file_row_number""", new, "format parquet, compression zstd")
