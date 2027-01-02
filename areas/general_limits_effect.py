"""What the flag may_be_general_limit would do to the limits of HPMS 2025 and 2024, whose tables do not have it: writes areas/general_limits_effect.csv. Nothing else changes.

uv run --no-project --with duckdb,pyyaml,numpy,shapely python areas/general_limits_effect.py             all states
uv run --no-project --with duckdb,pyyaml,numpy,shapely python areas/general_limits_effect.py US-NC US-PA only these; the others keep their rows

Km by the publisher's own length of a row, as in areas/coverage.csv: without the other side of divided roads, unbuilt roads and rows that the pipeline flags as wrong or filled in, and without the states and classes where the
year is not used (rst/hpms_years.csv). HPMS 2024 is counted only where it fills a gap, by rst/hpms_years.py, as in a release.
  km_real_now       what counts as a real limit today
  km_general        of these: the value is one that the law may have given the road (rst/us_general_limits.csv), with all that HPMS says of the road (owner, urban area, median, lanes, surface; from the tables of attributes)
  km_general_coarse the same with only what the table of limits itself has: class, sign, county
  km_real_then      km_real_now less km_general
  km_known_elsewhere  km_general beside a real limit of another open source of ours, which would count in its place: a point for every 100 m, a line within 20 m
  main_values       the values of km_general"""
import csv, pathlib, sys, time

import duckdb, numpy as np, shapely

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT)]
from rst import general_limits as G, hpms_years  # noqa: E402

sys.path[:0] = [str(ROOT / "map")]
import lines  # noqa: E402
import coverage  # noqa: E402

FILE, RAW = pathlib.Path(__file__).with_suffix(".csv"), lines.DATA.parent / "raw"
FROM = ("ownership", "urban_id", "median_type", "through_lanes", "surface_type")  # facts that stand in the tables of attributes alone
BAD = "['suspected_class_default', 'non_inventory_direction', 'unbuilt', 'source_error_likely']"
COLUMNS = ["state", "source", "km_real_now", "km_general", "km_real_then", "km_general_coarse", "km_filled_in", "km_known_elsewhere", "main_values"]
WEAK = "['suspected_class_default', 'may_be_general_limit', 'default_doubtful', 'repeated_value', 'non_inventory_direction', 'unbuilt']"


def pages(source, state):
    folder = RAW / source / state
    return f"read_csv('{folder}/p*.csv.gz', all_varchar=true, union_by_name=true, header=true)" if list(folder.glob("p*.csv.gz")) else None


def others(state):
    """The tables of limits of a state that are open and not of HPMS."""
    cat, blocked = lines.catalogue(), coverage.access_blocked()
    return [f for i, rec in cat.items() if "fhwa_hpms" not in i and coverage.state(rec, blocked) == "open" for f in [lines.DATA / i / "speed_limits" / f"{state}.parquet"] if f.exists()]


def elsewhere(con, state):
    """Km of the table m with a general value that lie beside a real limit of another source."""
    ours = con.execute("select ST_AsWKB(ST_Force2D(geometry)) from m where fine and not bad and geometry is not null").fetchall()
    theirs = [g for f in others(state) for g in con.execute(f"""select ST_AsWKB(ST_Force2D(geometry)) from read_parquet('{f}') where speed_limit is not null and geometry is not null
        and coalesce(basis, '') not in ('statutory_default', 'modelled') and not list_has_any(coalesce(flags, []), {WEAK})""").fetchall()]
    if not ours or not theirs: return 0
    ours, theirs = (shapely.from_wkb([bytes(g) for g, in x]) for x in (ours, theirs))
    metres = np.array([np.cos(np.radians(np.mean(shapely.total_bounds(ours)[[1, 3]]))), 1]) * 111320  # by the state's middle, not by a row: their order changes
    parts, roads = (shapely.get_parts(shapely.transform(x, lambda c: c * metres)) for x in (ours, theirs))
    length = shapely.length(parts)
    n = np.maximum(1, np.round(length / 100)).astype(int)
    at, share = np.repeat(np.arange(len(parts)), n), (np.concatenate([np.arange(k) for k in n]) + 0.5) / np.repeat(n, n)
    found, _ = shapely.STRtree(roads).query_nearest(shapely.line_interpolate_point(parts[at], share, normalized=True), max_distance=20, all_matches=False)
    return round((length / n)[at][found].sum() / 1000)


def measure(con, year, state):
    source = hpms_years.SOURCES["speed_limits"][year]
    table, raw, more = lines.DATA / source / "speed_limits" / f"{state}.parquet", pages(source, state), pages(hpms_years.ATTRIBUTES[year], state)
    if not table.exists() or not raw: return None
    con.execute(f"create or replace temp table a as " + (f"select shapeid, {', '.join(FROM)} from {more}" if more else "select null::varchar shapeid, " + ", ".join(f"null::varchar {c}" for c in FROM)))
    con.execute(f"""create or replace temp table r as select l.shapeid, l.f_system, l.route_signing, l.stateid, l.county_id, l.year_record, l.speed_limit, {', '.join('a.' + c for c in FROM)} from {raw} l left join a using (shapeid)
        where l.speed_limit is not null""")
    con.execute(f"create or replace temp table k as select r.*, {G.general(state)} as fine from (select distinct {', '.join(G.FACTS)} from r) r")
    con.execute(f"create or replace temp table c as select r.*, {G.general(state)} as coarse from (select distinct f_system, route_signing, stateid, county_id, year_record, speed_limit, {', '.join(f'null::varchar {f}' for f in FROM)} from r) r")
    same = lambda t, cols: " and ".join(f"{t}.{x} is not distinct from r.{x}" for x in cols)
    use = "true"
    if year != "2025":
        both = [str(f) for y in ("2025", year) for f in [lines.DATA / hpms_years.SOURCES["speed_limits"][y] / "speed_limits" / f"{state}.parquet"] if f.exists()]
        hpms_years.rows_to_use(con, both)
        use = f"exists (select 1 from hpms_use_speed_limits u where u.source_id = '{source}' and u.area = '{state}' and u.source_record_id = t.source_record_id and u.part = 'used')"
    elif hpms_years.wrong(source, state):
        classes = [w["road_class"] for w in hpms_years.wrong(source, state)]
        use = "false" if hpms_years.OTHERS in classes else f"coalesce(functional_class, '') not in ({', '.join(repr(c) for c in classes)})"
    con.execute(f"""create or replace temp table m as select t.speed_limit v, t.geometry, coalesce(t.length_source_m, t.length_m) / 1000 km, list_contains(coalesce(t.flags, []), 'suspected_class_default') filled, list_has_any(coalesce(t.flags, []), {BAD}) bad, k.fine, c.coarse
        from read_parquet('{table}') t join r on r.shapeid = t.source_record_id join k on {same('k', G.FACTS)} join c on {same('c', ('f_system', 'route_signing', 'stateid', 'county_id', 'year_record', 'speed_limit'))}
        where t.speed_limit is not null and {use}""")
    now, fine, coarse, filled = (round(x or 0) for x in con.execute("select sum(km) filter (not bad), sum(km) filter (not bad and fine), sum(km) filter (not bad and coarse), sum(km) filter (filled) from m").fetchone())
    top = con.execute("select v::int, sum(km) from m where fine and not bad group by 1 order by 2 desc limit 4").fetchall()
    return dict(zip(COLUMNS, (state, source, now, fine, now - fine, coarse, filled, elsewhere(con, state), "; ".join(f"{v} on {round(km):,}" for v, km in top))))


if __name__ == "__main__":
    con = duckdb.connect(config={"geometry_minimum_shredding_size": -1}); con.execute("install spatial; load spatial; set threads=4; set memory_limit='7GB'")
    only = sys.argv[1:]
    done = {(r["state"], r["source"]): r for r in csv.DictReader(FILE.open(encoding="utf-8"))} if FILE.exists() else {}
    for year in ("2025", "2024"):
        for f in sorted((lines.DATA / hpms_years.SOURCES["speed_limits"][year] / "speed_limits").glob("US-*.parquet")):
            state, start = f.stem, time.time()
            if state == "US-PR" or only and state not in only or year == "2024" and state not in hpms_years.states(): continue
            if row := measure(con, year, state):
                done[state, row["source"]] = row
                print(*row.values(), f"{time.time() - start:.0f} s", flush=True)
            with FILE.open("w", newline="", encoding="utf-8") as out:
                w = csv.DictWriter(out, COLUMNS, lineterminator="\n"); w.writeheader(); w.writerows(done[k] for k in sorted(done))
