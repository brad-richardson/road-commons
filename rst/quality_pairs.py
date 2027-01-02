"""Do two tables of one edition say the same about the same road? Called by rst/quality.py after its metrics.

Of each table up to POINTS places are drawn, the middle of a row, a long row more often than a short one, always the same ones for the same rows. Each is held against every other table of the same country and theme
whose box holds it: the nearest line within 15 m that runs the same way within 25 degrees. Lines up to 1.5 m farther count too, and the two agree if one of them does. Counting stations have no direction and take the nearest line within 25 m.
A row of the result: the places of table `a` against the lines of table `b` for one value, `equal` (share), the ratio b/a and how much of it lies at 0.5, 2, 1.609 and so on, and the most frequent pairs that differ."""
import collections, hashlib, json, re, time

from .convert import lit

POINTS, NEAR, NEAR_POINT, LEAST = 6000, 15, 25, 20   # LEAST: fewer places say nothing
SHOW = {"speed_limits": {"limit_kmh": "round(speed_limit * if(speed_limit_unit = 'mph', 1.609344, 1.0), 1)"},
        "traffic": {"aadt": "aadt", "trucks": "coalesce(aadt_single_unit_trucks, 0) + aadt_combination_trucks", "heavy_share_pct": "heavy_share_pct", "k_factor_pct": "k_factor_pct", "directional_factor_pct": "directional_factor_pct"},
        "road_attributes": {"lane_count": "case when not list_contains(quality_flags, 'lane_count_directions_not_stated') then lane_count end", "lane_count_one_direction": "coalesce(lane_count_one_direction, lane_count_forward, lane_count_backward)",
                            **{c: c for c in ("iri_m_per_km", "lane_width_m", "carriageway_width_m", "paved_width_m", "road_width_m", "road_reserve_width_m", "median_width_m", "shoulder_width_right_m", "shoulder_width_left_m")}}}
TEXT = {"road_attributes": {"surface": "case when surface not in ('paved', 'unpaved') then surface end",
                            "paved": "case when surface in ('asphalt', 'concrete', 'chipseal', 'paving_stones', 'sett', 'metal', 'wood', 'paved') then 'paved' when surface in ('compacted', 'gravel', 'dirt', 'unpaved') then 'unpaved' end",
                            "access_control": "access_control", "median": "median", "shoulder": "shoulder"}}
READS = re.compile(r"\b(?:speed_limit_unit|speed_limit|aadt_\w+|aadt|[a-z_]+_m|iri_m_per_km|lane_count\w*|surface|access_control|median|shoulder|k_factor_pct|heavy_share_pct|directional_factor_pct)\b")
DEFAULTS = "coalesce(list_has_any(quality_flags, ['suspected_class_default', 'source_error_likely', 'may_be_general_limit', 'general_limit_likely']), false)"
FACTORS = (0.1, 0.305, 0.5, 0.621, 1, 1.609, 2, 3.281, 10)
COLUMNS = ("country", "theme", "value", "a", "b", "places_of_a", "near_b", "compared", "equal", "compared_no_defaults", "equal_no_defaults", "median_m_apart", "ratio_median", "ratio_p10", "ratio_p90", *(f"at_{x}" for x in FACTORS), "differ_most", "examples")


def agree(value, x, y):
    """Limits within 1 km/h (rounding of miles), volumes and trucks within a tenth, lanes and words exactly, all else within 0.31 (a foot)."""
    if value in ("aadt", "trucks"):
        return abs(x - y) <= 0.1 * max(x, y)
    if value == "limit_kmh":
        return abs(x - y) < 1.01
    return x == y if isinstance(x, str) or value.startswith("lane_count") else abs(x - y) <= 0.31


def partners(rows, box):
    """{key: the tables that can lie on the same roads}: the same country and theme, another source, the same state or one of the two countrywide, boxes that meet."""
    meet = lambda p, q: p[0] <= q[2] and q[0] <= p[2] and p[1] <= q[3] and q[1] <= p[3]
    return {k: [j for j, s in rows.items() if (s["country"], s["theme"]) == (r["country"], r["theme"]) and s["id"] != r["id"] and (s["state"] == r["state"] or "countrywide" in (s["state"], r["state"])) and meet(box[k], box[j])]
            for k, r in rows.items()}


def rows_of(con, tables, r):
    """(SQL of a table with the values that are compared, SQL: whether a row has one)."""
    con.execute("create or replace temp view w as " + tables.sql(r))
    have = {c for c, *_ in con.execute("describe w").fetchall()}
    num, text = SHOW[r["theme"]], TEXT.get(r["theme"], {})
    there = lambda sql: sql if set(READS.findall(re.sub(r"'[^']*'", "''", sql))) <= have else "null"
    if r["theme"] == "road_attributes":  # any of the three columns will do
        num = num | {"lane_count_one_direction": f"coalesce({', '.join([c for c in ('lane_count_one_direction', 'lane_count_forward', 'lane_count_backward') if c in have] + ['null'])})"}
    values = ", ".join([f"({there(e)})::double as {c}" for c, e in num.items()] + [f"({there(e)})::varchar as {c}" for c, e in text.items()])
    return f"select sources[1].record_id as rid, {DEFAULTS if 'quality_flags' in have else 'false'} as dflt, {values}, length_m, geometry from w", " or ".join(f"{c} is not null" for c in (*num, *text))


def draw_points(con, tables, r, name, names):
    sql, some = rows_of(con, tables, r)
    con.execute(f"""insert into places select {lit(name)}, n, ST_X(p), ST_Y(p), case when l is not null then degrees(atan2((ST_X(p2) - ST_X(p1)) * cos(radians(ST_Y(p))), ST_Y(p2) - ST_Y(p1))) end, dflt, rid, {', '.join(names)}
        from (select *, case when l is null then ST_PointOnSurface(geometry) else ST_LineInterpolatePoint(l, 0.5) end as p, ST_LineInterpolatePoint(l, 0.49) as p1, ST_LineInterpolatePoint(l, 0.51) as p2
        from (select *, case when ST_GeometryType(geometry)::varchar = 'LINESTRING' then geometry when ST_Dimension(geometry) = 1 then ST_Dump(geometry)[1].geom end as l
        from (select row_number() over () as n, * from (select * from ({sql}) where ({some}) and geometry is not null and not ST_IsEmpty(geometry)
            order by -ln((hash(rid) % 1000003 + 1) / 1000005.0) / greatest(coalesce(length_m, 0), 1), rid limit {POINTS}))))""")


def against(con, tables, r, mine, box, names):
    """({(table, n): its place and values}, {(table, n): the values of the lines of r there}, {table: places in the box of r})."""
    sql, some = rows_of(con, tables, r)
    x0, y0, x1, y1 = box
    con.execute(f"create or replace temp table ask as select * from places where a in ({', '.join(map(lit, mine))}) and x between {x0 - .001} and {x1 + .001} and y between {y0 - .001} and {y1 + .001}")
    asked = dict(con.execute("select a, count(*) from ask group by 1").fetchall())
    if not asked:
        return {}, {}, {}
    got = con.execute(f"""with b as (select * from ({sql}) where ({some}) and geometry is not null and ST_Dimension(geometry) = 1),
        near as (select k.a, k.n, k.x, k.y, k.h, b.*, ST_Distance(ST_Affine(geometry, cos(radians(k.y)), 0, 0, 1, 0, 0), ST_Point(k.x * cos(radians(k.y)), k.y)) * 111320 as d
            from (select a, n, x, y, h, ST_Buffer(ST_Point(x, y), {NEAR_POINT} / 111320.0 / cos(radians(y))) as wide from ask) k join b on ST_Intersects(b.geometry, k.wide)),
        placed as (select *, case when ST_GeometryType(geometry)::varchar = 'LINESTRING' then ST_LineLocatePoint(geometry, ST_Point(x, y)) end as pos, least(0.05, 5 / greatest(coalesce(length_m, 0), 1)) as step from near where d <= if(h is null, {NEAR_POINT}, {NEAR})),
        ends as (select *, case when pos is not null then ST_LineInterpolatePoint(geometry, greatest(0, pos - step)) end as q1, case when pos is not null then ST_LineInterpolatePoint(geometry, least(1, pos + step)) end as q2 from placed),
        turned as (select *, degrees(atan2((ST_X(q2) - ST_X(q1)) * cos(radians(y)), ST_Y(q2) - ST_Y(q1))) as way from ends),
        best as (select *, min(d) over (partition by a, n) as least_d from turned where h is null or way is null or abs(sin(radians(way - h))) < 0.43)
        select a, n, min(d), bool_or(dflt), min(rid), {', '.join(f'list({c} order by d) filter ({c} is not null)' for c in names)} from best where d <= least_d + 1.5 group by a, n""").fetchall()
    sent = {(p[0], p[1]): p[2:] for p in con.execute(f"select a, n, x, y, dflt, rid, {', '.join(names)} from ask").fetchall()}
    return sent, {(p[0], p[1]): p[2:] for p in got}, asked


def said(value, both):
    """The figures for one value. both: [(x, [the numbers there, nearest first], place, answer)]."""
    hit = [any(agree(value, x, y) for y in ys) for x, ys, *_ in both]
    real = [h for h, (_, _, m, p) in zip(hit, both) if not m[2] and not p[1]]  # without limits that look filled in, on either side
    differ = collections.Counter((x, ys[0]) for h, (x, ys, *_) in zip(hit, both) if not h)
    out = {"compared": len(both), "equal": round(sum(hit) / len(both), 3), "compared_no_defaults": len(real), "equal_no_defaults": round(sum(real) / len(real), 3) if real else "",
           "median_m_apart": round(sorted(p[0] for *_, p in both)[len(both) // 2], 1)}
    if ratio := sorted(ys[0] / x for x, ys, *_ in both if not isinstance(x, str) and x > 0):
        out |= {f"ratio_{k}": round(ratio[int(len(ratio) * q)], 3) for k, q in (("median", 0.5), ("p10", 0.1), ("p90", 0.9))}
        out |= {f"at_{w}": round(sum(abs(z / w - 1) < 0.03 for z in ratio) / len(ratio), 3) for w in FACTORS}
    return out | {"differ_most": json.dumps([[*k, n] for k, n in sorted(differ.items(), key=lambda x: (-x[1], str(x[0])))[:6]]),
                  "examples": json.dumps([[m[3], p[2], x, ys[0], round(m[0], 5), round(m[1], 5)] for h, (x, ys, m, p) in zip(hit, both) if not h][:3])}


def run(con, tables, index, results, cache):
    """The rows of pairs.csv. results: what quality.measure() found, by key; the boxes come from there."""
    from .quality import key
    cache.mkdir(parents=True, exist_ok=True)
    rows = {key(r): r for r in index if r["theme"] in SHOW and r["shape"] not in ("none", "areas") and results[key(r)].get("table", {}).get("box")}
    box = {k: list(map(float, results[k]["table"]["box"].split())) for k in rows}
    partner, out, at = partners(rows, box), [], time.time()
    groups = collections.defaultdict(list)
    for k in rows:
        if partner[k]:
            groups[rows[k]["country"], rows[k]["theme"]].append(k)
    for (country, theme), keys in sorted(groups.items()):
        stamp = hashlib.sha256((open(__file__).read() + "".join(k + results[k]["stamp"] for k in sorted(keys))).encode()).hexdigest()[:20]
        kept = cache / f"{country}.{theme}.json"
        if kept.exists() and (d := json.loads(kept.read_text()))["stamp"] == stamp:
            out += d["rows"]
            continue
        num, names, found = SHOW[theme], [*SHOW[theme], *TEXT.get(theme, {})], []
        con.execute(f"create or replace temp table places (a varchar, n integer, x double, y double, h double, dflt boolean, rid varchar, {', '.join(f'{c} {"double" if c in num else "varchar"}' for c in names)})")
        for k in keys:
            draw_points(con, tables, rows[k], k, names)
        for k in keys:
            if rows[k]["shape"] == "points":
                continue
            sent, theirs, asked = against(con, tables, rows[k], partner[k], box[k], names)
            for a in sorted(asked):
                pairs = [(sent[i], p) for i, p in sorted(theirs.items()) if i[0] == a]
                for i, c in enumerate(names):
                    both = [(m[4 + i], p[3 + i], m, p) for m, p in pairs if m[4 + i] is not None and p[3 + i]]
                    if len(both) >= LEAST:
                        found.append({"country": country, "theme": theme, "value": c, "a": a, "b": k, "places_of_a": asked[a], "near_b": len(pairs)} | said(c, both))
        kept.write_text(json.dumps({"stamp": stamp, "rows": found}))
        out += found
        print(f"pairs {country} {theme}: {len(keys)} tables, {len(found)} rows, {time.time() - at:.0f} s", flush=True)
    return out
