"""DuckDB 2.0.1 loses rows of a table in memory, without an error, where three things meet:
  its geometry column has a coordinate system in the type, as every column read from our Parquet files has,
  a checkpoint has packed the table anew (from 30,000 rows; with the 1.58 million rows of HPMS DuckDB did that by itself, after nine small tables),
  and a filter compares a function of the geometry with a constant: where ST_Dimension(geometry) = 1.
Every thread then leaves out the first block of up to 122,880 rows that it reads. Files are read right, and so is the value of the function in a column.
It is the same if the function stands in a column of a subquery and the filter outside: DuckDB moves it in. So ask in a column of a table, or in if(...) or case.
It is duckdb#29554, mended after 2.0.1. handback/duckdb-rows.md has the measurements, handback/duckdb-rows/report.py shows the fault by itself."""
import ast, re, subprocess

from rst import convert
from tests.test_provenance import REPO

N = 5_000  # rows go missing in packets of 2,048, so the small tables of the other tests never show it


class Repacked:
    """A connection whose tables are packed anew before every statement."""
    def __init__(self, size):
        self.con = convert.connect()
        self.con.execute(f"set geometry_minimum_shredding_size={size}")  # -1: never

    def execute(self, sql, *args):
        self.con.execute("checkpoint")
        return self.con.execute(re.sub(r"\btemp table\b", "table", sql), *args)


def test_other_limits_on_repacked_tables():
    def found(size):
        con = Repacked(size)
        con.execute(f"""create table rows_ as select i::varchar as source_record_id, 50 + i % 2 * 10 as value, ST_SetCRS(ST_MakeLine(ST_Point(i // 2 % 200 * 0.01, i // 400 * 0.01),
            ST_Point(i // 2 % 200 * 0.01 + 0.006, i // 400 * 0.01)), 'EPSG:4326') as geometry from range({N}) t(i)""")
        convert.find_other_limits(con)
        return con.execute("select count(*) from other_limits").fetchone()[0]
    assert found(-1) == found(0) == N  # with `where ST_Dimension(geometry) = 1` it found 904


def test_connections_do_not_repack():
    """The setting stands in the connection of the converter, and nobody opens one without it."""
    assert convert.connect().execute("select value from duckdb_settings() where name = 'geometry_minimum_shredding_size'").fetchone()[0] == "-1"
    con = convert.connect()
    con.execute("create table t as select ST_SetCRS(ST_MakeLine(ST_Point(i, 0), ST_Point(i, 1)), 'EPSG:4326') as g from range(200000) r(i)")
    con.execute("checkpoint")
    assert con.execute("select count(*) from t where ST_NPoints(g) = 2").fetchone()[0] == 200_000  # without the setting 77,120 with one thread, fewer with more
    without = {f for f in tracked("*.py") for call in re.findall(r"duckdb\.connect\(.*", (REPO / f).read_text(encoding="utf-8")) if not call.startswith('duckdb.connect(config={"geometry_minimum_shredding_size": -1}')}
    assert without == {"website/addresses.py", "website/programs.py"}  # they download as a reader does, with no setting of ours; they make no table


CLAUSE = re.compile(r"\b(?:where|having|on|qualify)\b(?=[\s({])", re.I)
STOP = re.compile(r"\b(?:group by|order by|union|select|from|limit|window|join|left join|qualify|having|where)\b|;", re.I)
TWO_SHAPES = {"ST_Intersects", "ST_DWithin", "ST_Contains", "ST_Within", "ST_Covers"}  # joins; no rows were lost with them
FILES, RUN = "reads Parquet files, which come out right", "run on repacked tables: nothing lost"
KNOWN = {  # (file, functions in the filter): why it is right
    ("areas/new_km.py", "ST_GeometryType"): FILES,
    ("map/lines.py", "ST_GeometryType"): FILES,
    ("map/lines.py", "ST_IsEmpty"): FILES,
    ("map/pictures.py", "ST_XMax ST_XMin ST_YMax ST_YMin"): FILES,
    ("rst/border_check.py", "ST_GeometryType"): FILES,
    ("rst/edition_jumps.py", "ST_IsEmpty"): FILES,
    ("rst/opposite_lanes.py", "ST_GeometryType"): FILES,
    ("rst/osm_checks.py", "ST_Dimension"): FILES,
    ("rst/quality_pairs.py", "ST_Dimension"): FILES,
    ("rst/quality_pairs.py", "ST_IsEmpty"): FILES,
    ("coverage_map/attributes.py", "ST_GeometryType"): FILES,
    ("coverage_map/outlines.py", "ST_Area"): FILES,
    ("rst/release.py", "ST_Point"): "a join of two shapes",
    ("rst/outline.py", "ST_IsEmpty"): RUN,
    ("rst/row_key.py", "ST_IsEmpty"): RUN,
    ("rst/row_key.py", "ST_X ST_Y"): RUN,
    ("rst/zones.py", "ST_IsEmpty"): RUN,
    ("rst/zones.py", "ST_Length"): RUN,
}


def filters(sql):
    """The functions of a geometry in each where, on, having and qualify."""
    for m in CLAUSE.finditer(sql):
        depth, end = 0, len(sql)
        for i in range(m.end(), len(sql)):
            depth += (sql[i] == "(") - (sql[i] == ")")
            if depth < 0 or depth == 0 and STOP.match(sql, i):
                end = i
                break
        if names := set(re.findall(r"\b(ST_\w+)\s*\(", sql[m.end():end])) - TWO_SHAPES:
            yield " ".join(sorted(names))


def texts(code):
    """The strings of a Python file, with {} where an f-string has a value."""
    tree = ast.parse(code)
    inside = {id(v) for node in ast.walk(tree) if isinstance(node, ast.JoinedStr) for v in node.values}
    for node in ast.walk(tree):
        if id(node) in inside:
            continue
        if isinstance(node, ast.JoinedStr):
            yield "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in node.values)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            yield node.value


def tracked(kind):
    return [f for f in subprocess.run(["git", "ls-files", kind], cwd=REPO, capture_output=True, text=True, check=True).stdout.split("\n") if f and not f.startswith(("tests/", "handback/"))]


def test_the_reader_sees_the_faults_of_before():
    assert list(filters("select id from (select * from rows_) where value is not null and ST_Dimension(geometry) = 1), q as (select 1)")) == ["ST_Dimension"]
    assert list(filters("from a join b using (x) where part = 'used' and ST_GeometryType(geometry)::varchar = 'LINESTRING'")) == ["ST_GeometryType"]
    assert not list(filters("select if(ST_Dimension(g) = 1, 1, 0) from t where is_line")) and not list(filters("from a join b on ST_Intersects(a.g, b.g) where a.x = 1"))


def test_no_new_filter_by_a_function_of_the_geometry():
    """A new one: does it read a table in memory? Then ask in a column. Does it read files? Then put it into KNOWN.
    Not seen: a condition put together from pieces without its `where`, as in coverage_map/attributes.py, which reads files."""
    found = {(f, names) for f in tracked("*.py") for text in texts((REPO / f).read_text(encoding="utf-8")) for names in filters(text)}
    assert found - set(KNOWN) == set() and {k for k in KNOWN if (REPO / k[0]).exists()} - found == set()  # a copy without the notes by agency lacks map/pictures.py


def test_configs_make_no_tables():
    """The SQL in pipelines/ may filter by what it likes, because it reads files."""
    assert not [f for f in tracked("pipelines/*.yaml") if re.search(r"\bcreate\s+(?:or\s+replace\s+)?(?:temp\w*\s+)?table\b", (REPO / f).read_text(encoding="utf-8"), re.I)]
