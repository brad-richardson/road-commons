"""The same raw files have to give the same tables, row for row in the same order: an edition calls a table changed when its rows are others, and everybody downloads it again."""
import pathlib, sys

import pytest, yaml

ROOT = pathlib.Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))
from rst import convert, picks

KNOWN = {
    "se_nvdb_hastighetsgrans": 1, "se_nvdb_slitlager": 1,  # distinct on: the rows that stand twice are the same in every column
    "mx_sict_capacity_sections": 4, "mx_sict_capacity_sections_attributes": 4,  # any_value: being rewritten on another branch
}


@pytest.mark.parametrize("path", sorted((ROOT / "pipelines").glob("*.yaml")), ids=lambda p: p.stem)
def test_no_pick_without_an_order(path):
    found = picks.found(yaml.safe_load(path.read_text()))
    assert len(found) <= KNOWN.get(path.stem, 0), f"these can give another row each time, see rst/picks.py: {found}"


@pytest.mark.parametrize("sql, n", [
    ("select any_value(x) from t", 1), ("select the_one(x) from t", 0), ("select first(x order by y) from t", 0), ("select first(x) from t", 1),
    ("select list(x) from t", 1), ("select list(x order by x) from t", 0), ("select list_sort(list(distinct x)) from t", 0), ("select list_first(x) from t", 0),
    ("select row_number() over () as n, * from read_csv('a')", 0), ("select row_number() over () as n from a join b", 1), ("select row_number() over (partition by a) from t", 1),
    ("select row_number() over (partition by a order by b) from t", 0), ("select lag(x) over w from t window w as (partition by a order by b)", 0), ("select lag(x) over w from t window w as (partition by a)", 1),
    ("select * from t limit 1", 1), ("select * from t order by a, greatest(b, 1) limit 1", 0), ("select distinct on (a) * from t", 1), ("select distinct on (a) * from t order by a, b", 0), ("select mode(x) from t", 1)])
def test_what_counts_as_a_pick(sql, n):
    assert len(picks.unordered(sql)) == n


def test_the_one_stops_at_two_values():
    con = convert.connect()
    assert con.execute("select the_one(x) from (values (1), (null), (1)) t(x)").fetchone() == (1,)
    with pytest.raises(Exception, match="two values where the config says there is one: 1 and 2"):
        con.execute("select the_one(x) from (values (1), (2)) t(x)").fetchall()


CFG = """
id: xx_test
areas: {XX: XX}
read: "select * from read_parquet('{dir}/raw.parquet')"
columns: {source_record_id: id, route_id: road, direction: "'both'", geometry: geom}
extra: {note: note}
tables:
  speed_limits: {where: 'true', unit: km/h, value: v, basis: "'posted'", valid_range: [5, 130]}
"""


def test_the_order_of_the_raw_rows_and_the_threads_do_not_matter(tmp_path, monkeypatch):
    """Rows in one cell of the curve, with the same road and the same id, in two orders and with one and three threads."""
    made = []
    for n, (threads, order) in enumerate((("1", "i"), ("3", "hash(i)"), ("3", "i desc"))):
        monkeypatch.setenv("RST_THREADS", threads)
        folder, out = tmp_path / f"raw{n}", tmp_path / f"out{n}"
        folder.mkdir()
        con = convert.connect()
        con.execute("pragma verify_parallelism")
        con.execute(f"""copy (select 'r' || (i % 40) as id, 'A' || (i % 3) as road, ((i % 9 + 3) * 10)::varchar as v, 'n' || (i % 700) as note,
            ST_MakeLine(ST_Point(10 + (i % 5) / 1000, 50), ST_Point(10 + (i % 5) / 1000, 50.001)) as geom from range(150000) t(i) order by {order}) to '{folder}/raw.parquet'""")
        convert.convert_area(con, yaml.safe_load(CFG), "XX", folder, out, {})
        made.append(f"select *, file_row_number from read_parquet('{out}/speed_limits/XX.parquet', file_row_number = true)")
    # not the bytes: with several threads DuckDB ends a row group a little earlier or later, in 2 of 320 runs. The rows and their order stay, and release.py goes by the rows (fingerprint)
    con = convert.connect(); rows = [con.execute(f"select count(*) from ({sql})").fetchone()[0] for sql in made]; assert rows == [150000] * 3
    for other in made[1:]:
        assert con.execute(f"select count(*) from (({made[0]} except {other}) union all ({other} except {made[0]}))").fetchone()[0] == 0
