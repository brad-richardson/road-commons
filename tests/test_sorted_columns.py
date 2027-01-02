"""The test that stops a table in which one column was sorted apart from its rows, as Missouri's limits seem to be in HPMS 2025."""
import pytest, yaml

from rst import provenance, sorted_columns
from rst.convert import connect

RULE = {"source": "aa", "area": "XX", "theme": "speed_limits", "name": "x", "reason": "x"}
REAL = "[25, 30, 35, 45, 55, 65, 70][1 + (hash(i // 3) % 7)::int]"  # 100 routes of 10 rows; each value stands on three rows


@pytest.fixture
def look(tmp_path):
    """look(SQL for the limit in row i, extra lists of release_known.yaml): what is said about 1,000 rows on 100 routes."""
    con, path = connect(), tmp_path / "speed_limits/XX.parquet"
    path.parent.mkdir()
    (tmp_path / "rst").mkdir()

    def run(value=REAL, routes="i // 10", rows=1000, **known):
        (tmp_path / "rst/release_known.yaml").write_text(yaml.safe_dump(known))
        con.execute(f"""copy (with t as (select i, {value} as v from range({rows}) r(i)), planted as (select row_number() over (order by v) - 1 as i, v from t)
            select 'aa-' || i as source_record_id, ({routes})::varchar as route_id, (i % 10)::double as route_from, i % 10 + 1.0 as route_to, t.v::double as speed_limit, planted.v::double as sorted_limit,
            if(i = 500, 25, planted.v)::double as with_exception, 1000.0 as length_source_m from t join planted using (i)) to '{path}' (format parquet)""")
        return sorted_columns.problems("aa", [path, tmp_path / "speed_limits/missing.parquet"], con, tmp_path)
    return run


def test_a_planted_fault_is_found_and_the_true_column_is_not(look):
    bad, notes = look()
    assert notes == [] and [b.split("`")[1] for b in bad] == ["sorted_limit", "with_exception"]
    assert "XX speed_limits: `sorted_limit` by route as number changes 6 times on 1,000 rows of 100 routes with 7 different values, and only 0 of the changes" in bad[0]
    down, _ = look(value=f"-({REAL})")  # sorted downwards on the same routes
    assert len(down) == 2


def test_left_out_or_explained_columns_do_not_stop_it(look):
    assert look(leave_out=[RULE]) == ([], [])
    assert len(look(leave_out=[RULE | {"rows": "speed_limit = 25"}])[0]) == 2 and look(leave_out=[RULE | {"rows": "route_from >= 0"}]) == ([], [])
    assert len(look(leave_out=[RULE | {"theme": "traffic"}])[0]) == 2
    bad, (note,) = look(sorted_columns=[RULE | {"column": "sorted_limit"}])
    assert len(bad) == 1 and "sorted_limit" in note and "explained" in note


def test_too_little_to_tell_is_not_reported(look):
    assert look(rows=150) == ([], [])  # few rows
    assert look(routes="i // 100") == ([], [])  # few routes: a road into town
    assert look(value="if(i % 7 < 3, 50, 80)") == ([], [])  # two values
    assert look(routes="null") == ([], [])  # no routes


def test_missouri_would_have_been_found():
    """With the numbers of the two releases: 2025 is found, 2024 is not."""
    assert sorted_columns.is_sorted({"rows": 81235, "routes": 838, "values": 12, "changes": 13, "against": 1})
    assert not sorted_columns.is_sorted({"rows": 114784, "routes": 840, "values": 12, "changes": 1941, "against": 957})


def test_publish_check_asks_it(monkeypatch, tmp_path):
    monkeypatch.setattr(sorted_columns, "problems", lambda source, *_: ([f"sorted in {source}"], ["remark"]))
    monkeypatch.setattr(provenance.robots, "problems", lambda *_: ([], []))
    bad, notes = provenance.publish_problems({"id": "aa", "tables": {"speed_limits": {}}, "areas": [], "fetch": {"url": "https://example.org"}}, None, [], tmp_path, tmp_path)
    assert "sorted in aa" in bad and "remark" in notes
