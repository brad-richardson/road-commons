"""The table `controls`: stop signs, yield signs and traffic signals, one row per control and approach. Design: handback/controls.md. publish-check refuses it, see HELD_TABLES in provenance.py.

In a config, `tables: controls: columns:` has SQL for the names of COLUMNS that the source has. `approach` says how we know which traffic has to stop; a row without it gets the flag approach_unknown.
A heading or a place that looks odd stays and is only flagged, as in limits.py."""
from .limits import problems  # noqa: F401  the same tests of a file as there

WORDS = {"kind": ("stop", "yield", "signal"), "stands_at": ("junction", "pedestrian_crossing", "cycle_crossing", "rail_crossing", "one_lane_section", "unknown"),
         "basis": ("posted", "registered", "ordered", "planned", "inferred", "unknown"),  # a sign, a register's word, an order, a plan, a guess of the publisher
         "drawn_at": ("sign", "stop_line", "stop_line_or_junction", "junction", "crossing", "stretch", "unknown"), "approach": ("heading", "road_direction", "two_points", "side_road", "unknown")}
KNOWN = "approach not in ('side_road', 'unknown')"  # side_road: for traffic that comes out of a road that meets the one in route_id here; which one is not said
COLUMNS = {"controls": {"kind": "varchar", "kind_original": "varchar", "stands_at": "varchar", "basis": "varchar", "drawn_at": "varchar", "approach": "varchar", "bearing_deg": "double", "all_way": "boolean",
                        "signs": "integer", "vehicles": "varchar", "vehicles_original": "varchar", "exceptions": "varchar", "applies_when": "varchar", "seen_on": "date", "valid_from": "date", "valid_to": "date"}}
WARNING = {"controls": "A place without a row is not a place without a sign: no list of signs is complete. Never conclude from it that a road has priority or that nobody has to stop."}  # in the README beside the files, and in rst/README.md


def write(con, cfg, area, table, t, path, meta):
    """Writes one area's file of `controls` from the view `raw`."""
    from . import provenance, safely
    from .convert import COMMON, extra_json, flag_list, lit
    columns, given = COLUMNS[table], t["columns"]
    if odd := set(given) - set(columns) - set(COMMON):
        raise ValueError(f"{table}: not columns that a config gives: {sorted(odd)}")
    common = {**{c: "null" for c in COMMON}, "source_id": lit(provenance.area_id(cfg, area)), "area": "area", **cfg["columns"], **{c: s for c, s in given.items() if c in COMMON}}
    geometry = common.pop("geometry")
    common.pop("length_m")
    ours = {**{c: "null" for c in columns}, "stands_at": "'unknown'", **{c: s for c, s in given.items() if c in columns}}
    cols = [f"({common[c]})::{COMMON[c]} as {c}" for c in common] + [f"({ours[c]})::{ty} as {c}" for c, ty in columns.items()]
    con.execute(f"""create or replace temp table rows_ as select {', '.join(cols)}, {geometry} as geometry, {extra_json({**(cfg.get('extra') or {}), **(t.get('extra') or {})})} as extra,
        {flag_list({**(cfg.get('flags') or {}), **(t.get('flags') or {})})} as flags_ from raw where {t['where']}""")
    if not con.execute("select count(*) from rows_").fetchone()[0] and not t.get("may_be_empty"):
        raise ValueError(f"{area}, {table}: no rows were read")
    for c, words in WORDS.items():
        if odd := con.execute(f"select distinct {c} from rows_ where {c} not in {words} or {c} is null").fetchall():
            raise ValueError(f"{area}, {table}: {c} has to be one of {words}, not {odd}")
    known = "case approach when 'road_direction' then direction in ('forward', 'backward', 'both') when 'unknown' then bearing_deg is null and direction = 'unknown' when 'side_road' then bearing_deg is null and direction = 'unknown' and route_id is not null else bearing_deg >= 0 and bearing_deg < 360 end"
    if bad := con.execute(f"select approach, direction, bearing_deg, count(*) from rows_ where ({known}) is not true group by 1, 2, 3 limit 5").fetchall():
        raise ValueError(f"{area}, {table}: `approach` does not fit the direction or the heading: {bad}")
    if bad := con.execute("select signs, count(*) from rows_ where signs < 1 group by 1").fetchall():
        raise ValueError(f"{area}, {table}: a row stands for one sign or more: {bad}")
    rules = {"approach_unknown": "approach = 'unknown'", "for_side_road": "approach = 'side_road'", "geometry_missing": "geometry is null or ST_IsEmpty(geometry)"}
    path.parent.mkdir(parents=True, exist_ok=True)
    safely.table(con, f"""select {', '.join(COMMON)}, {', '.join(columns)}, list_concat(flags_, {flag_list(rules)}) as flags, extra, {provenance.added_columns(meta)}, ST_SetCRS(geometry, 'EPSG:4326') as geometry
        from (select *, case when ST_Dimension(geometry) = 1 then ST_Length_Spheroid(geometry) end as length_m from rows_)
        order by case when not ST_IsEmpty(ST_Centroid(geometry)) then ST_Hilbert(ST_Centroid(geometry), {{'min_x': -180, 'min_y': -90, 'max_x': 180, 'max_y': 90}}::BOX_2D) end, source_record_id""", path, provenance.parquet_options(meta or {'source_id': cfg['id']}))


def stats(con, path, table):
    """Rows of one area's file, by kind and basis. ok_rows: the approach that has to stop is known. No km: a sign is a point."""
    from .convert import lit
    src = f"read_parquet({lit(path)})"
    one = lambda sql: con.execute(sql).fetchall()
    rows, ids, ok, bad = one(f"select count(*), count(distinct source_record_id), count(*) filter ({KNOWN}), count(*) filter (geometry is null or ST_IsEmpty(geometry) or not ST_IsValid(geometry)) from {src}")[0]
    return {"rows_all": rows, "distinct_ids": ids, "ok_rows": ok, "ok_km": 0, "ok_geom_km": 0, "bad_geometry": bad, "flags": {f: {"rows": c, "km": 0} for f, c in one(f"select unnest(flags) f, count(*) from {src} group by 1 order by 1")},
            "kinds": {f"{k} {b}": {"rows": c, "approach_known": a, "side_road": s} for k, b, c, a, s in one(f"select kind, basis, count(*), count(*) filter ({KNOWN}), count(*) filter (approach = 'side_road') from {src} group by 1, 2 order by 1, 2")}}


def add_up(parts):
    out = {k: sum(p[k] for p in parts) for k in ("rows_all", "ok_rows", "ok_km", "ok_geom_km")} | {"flags": {}, "kinds": {}}
    for p in parts:
        for f, v in p["flags"].items(): out["flags"].setdefault(f, {"rows": 0, "km": 0})["rows"] += v["rows"]
        for k, v in p["kinds"].items():
            have = out["kinds"].setdefault(k, {"rows": 0, "approach_known": 0, "side_road": 0})
            for n in have: have[n] += v[n]
    return out


def original(table):
    """SQL for what the second column of a `sample` SQL has to be: `stop B7 forward 270`, with the direction and the heading (whole degrees) if there are any."""
    return "concat_ws(' ', kind, kind_original, nullif(direction, 'unknown'), round(bearing_deg)::int)"
