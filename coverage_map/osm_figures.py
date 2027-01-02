"""Where our speed limits and those of OpenStreetMap lie, as km by square of zoom 14. website/osm_comparison.py makes the file for the site from it. Kept apart: nothing here enters our totals, sources or downloads.

uv run --no-project --with duckdb,pyyaml,numpy,numba,shapely,pyarrow,certifi,protego python coverage_map/osm_figures.py strokes
uv run --no-project --with duckdb,pyyaml,numpy,numba,shapely,pyarrow,pmtiles python coverage_map/osm_figures.py match     (apart from strokes: numba in the new processes would find areas/coverage.py)

Reads  $RST_DATA/out/<source>/speed_limits, $COVERAGE_MAP/public_ids.json, points/world (points.py), overture_limits/world (overture_limits.py)
Writes $COVERAGE_MAP/osm_figures/strokes/{key,xy,tag,source}.npy, our lines with a limit, and sources.json, the names behind source
       tiles14/<file>.parquet  tenths of a metre by square and road class, one column for each of COLUMNS
       pairs/<file>.parquet    the same where both have a value that can be compared: ours, theirs (km/h), kind and source of ours

A point of Overture road stands for up to 50 m. Ours is the nearest line with a real limit within 25 m, or 40 m for motorways and trunk roads, that runs the same way within 30 degrees (match.py).
Where OpenStreetMap's limit differs by direction, ours is compared with the one for its own direction if our line says which that is. Otherwise the point is counted under `differ` and not compared.
"""
import json, sys, time
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pyarrow as pa, pyarrow.parquet as pq, shapely
import geo
from match import ANGLE, DIVIDED, HOME, NEAR, QUIET, WIDE, strokes_near

OUT = HOME / "osm_figures"
# Kinds of our limits, map/lines.py. The first two are real limits. 2: the agency has posted and general limits in one column and does not say which is which
POSTED, MIXED, GENERAL = 1, 2, 3  # 3: the limit that the law gives to a kind of road where no sign stands. 4 modeled, 5 looks like a default, 6 doubtful
VARIABLE = 255  # overture_limits.py: a variable limit without a number
COLUMNS = ["all", "both_posted", "both_mixed", "ours_posted", "ours_mixed", "theirs", "theirs_general", "theirs_filled", "general", "filled", "one_way", "differ", "by_way", "variable"]
# theirs: only OpenStreetMap has a limit. theirs_general, theirs_filled: the part of it where we hold only a general or a filled-in limit. general, filled: the same where OpenStreetMap has none
# one_way: OpenStreetMap has a limit for one direction only. differ, by_way: parts of both, where its two directions differ and ours can or cannot be compared. variable: a part of both, no number to compare


def rows_of(con, A, cat, source):
    """The rows of a source that count, for strokes() here and for agree_check.py: SQL for the table (with filename and file_row_number), its columns, SQL for the kind of a limit, and the condition. None if it has no lines with a limit."""
    from rst import hpms_years
    lines = A.lines; files = lines.files(source, "speed_limits")
    if not files: return None
    years = lines.hpms_rows(con, cat, "speed_limits") if source in hpms_years.SOURCES["speed_limits"].values() else None
    t = f"read_parquet({files!r}, union_by_name=true, filename=true, file_row_number=true)"; cols = {r[0] for r in con.execute(f"describe select * from {t}").fetchall()}
    if "geometry" not in cols: return None
    if years: t = f"(select t.*, u.part from {t} t left join {years} u using (source_id, area, source_record_id))"
    kind = A.kind_of_limit(source, files)
    where = f"speed_limit_kmh is not null and geometry is not null and not list_has_any(flags, {lines.SKIP!r}) and ST_GeometryType(geometry)::varchar like '%LINE%'" + (" and applies_when is null" if "applies_when" in cols else "") + (" and coalesce(part, 'used') = 'used'" if years else "") + lines.stays(source, "speed_limits")
    return t, cols, kind, where


def strokes():
    from strokes import connect, key
    import attributes as A
    from attributes import lines
    con, cat, t0, names = connect("2GB"), lines.catalogue(), time.time(), []; xy, tag, src = [], [], []
    lines.BESIDE.update(json.loads((HOME / "public_records.json").read_text()))
    for source in json.loads((HOME / "public_ids.json").read_text()):
        if (chosen := rows_of(con, A, cat, source)) is None: continue
        t, cols, kind, where = chosen
        # speed_limit_kmh is rounded to 80.5 for 50 mph, and a second rounding would make that 81
        got = con.execute(f"""select least(250, greatest(1, round(case when speed_limit_unit = 'mph' then speed_limit * 1.609344 else speed_limit_kmh end)))::usmallint v, ({kind})::usmallint k,
            {"case direction when 'forward' then 2 when 'backward' then 0 else 1 end" if "direction" in cols else "1"}::usmallint w, ST_AsWKB(ST_Simplify(ST_GeomFromWKB(ST_AsWKB(ST_Force2D(geometry))), 0.00002)) g from {t} where {where}"""); n = 0
        for d in got.to_arrow_reader(50_000):
            g, i = shapely.get_parts(shapely.from_wkb(d["g"].to_numpy(zero_copy_only=False)), return_index=True)
            if not len(g): continue
            _, c, (off,) = shapely.to_ragged_array(g); p, b = geo.pieces(c, off.astype(np.int64), (d["v"].to_numpy() << 8 | d["k"].to_numpy() << 2 | d["w"].to_numpy())[i].astype(np.uint16), 1000.0); xy.append(p.copy()); tag.append(b.copy()); n += len(p)
        if n: src.append(np.full(n, len(names), np.uint8)); names.append(source); print(source, n, round(time.time() - t0), "s", flush=True)
    con.close(); f = OUT / "strokes"; f.mkdir(parents=True, exist_ok=True); xy = np.concatenate(xy); k = key(xy); order = np.argsort(k, kind="stable")
    for n, a in (("key", k), ("xy", xy), ("tag", np.concatenate(tag)), ("source", np.concatenate(src))): np.save(f / f"{n}.npy", a[order])
    (OUT / "sources.json").write_text(json.dumps(names)); print(len(k), "pieces", round(time.time() - t0), "s")


def beside(x, y, d, P, value, reach, angle):
    """The nearest piece for each point, -1 for none. Of two that are equally near, the one with the higher value."""
    return geo.nearest(x, y, d, P, value, reach, angle)


def differ(ahead, back):
    """Their limits for the two directions are both numbers, and not the same."""
    return (ahead > 0) & (back > 0) & (ahead != back) & (ahead != VARIABLE) & (back != VARIABLE)


def sense(x, y, c, dm, i):
    """Which way the road of each point i was drawn, as dx, dy; 0, 0 where that cannot be told. The points of one road follow each other in this way, all with the same metres and class; a road with one point has no neighbor."""
    out = np.zeros((len(i), 2)); X, Y = x.astype(np.float64), y.astype(np.float64)
    for step in (1, -1):
        j = np.clip(i + step, 0, len(x) - 1); dx, dy = X[j] - X[i], Y[j] - Y[i]; far = np.hypot(dx, dy) * np.array([geo.metres(v) for v in Y[i]]) * 10  # tenths of a metre, as dm
        ok = (j != i) & (dm[j] == dm[i]) & (c[j] == c[i]) & (far < dm[i] * 1.02 + 5) & (far > dm[i] * .5) & (out == 0).all(axis=1); out[ok] = np.column_stack([dx, dy])[ok] * step
    return out


def same_way(a, b):
    """1 where two directions agree, -1 where they are opposite, 0 where they are neither or one is not known."""
    dot = (a * b).sum(axis=1); size = np.hypot(*a.T) * np.hypot(*b.T); return np.where(np.abs(dot) > .7 * size, np.sign(dot), 0).astype(np.int8)


def compared(ahead, back, way):
    """Their limit to hold against ours, 0 where there is none: the one for both directions, or for the only one given, or, where the two differ, for the direction that ours is for (way: 1 ahead, -1 back, 0 not known)."""
    one = np.where((ahead == 0) | (ahead == VARIABLE), back, ahead); one = np.where(one == VARIABLE, 0, one)
    return np.where(differ(ahead, back), np.where(way > 0, ahead, np.where(way < 0, back, 0)), one).astype(np.uint8)


def classes(kind, other, ahead, back, way):
    """One column of true or false for each of COLUMNS. kind: of our nearest real limit, 0 for none. other: of our nearest limit of another kind."""
    theirs = (ahead | back) > 0; real = kind > 0; posted = kind == POSTED; general = ~real & (other == GENERAL); filled = ~real & (other > GENERAL); two = real & differ(ahead, back); value = compared(ahead, back, way) > 0
    return np.column_stack([np.ones(len(kind), bool), theirs & posted, theirs & real & ~posted, posted & ~theirs, real & ~posted & ~theirs, theirs & ~real, theirs & general, theirs & filled, general & ~theirs, filled & ~theirs,
                            theirs & ((ahead == 0) | (back == 0)), two & (way == 0), two & (way != 0), real & theirs & ~value & ~differ(ahead, back)])


def once(parts):
    u, i = np.unique(np.concatenate([p[0] for p in parts]), return_inverse=True); v = np.concatenate([p[1] for p in parts]); return u, np.column_stack([np.bincount(i, weights=v[:, k], minlength=len(u)) for k in range(v.shape[1])]).astype(np.uint32)


def one_file(name):
    while QUIET.exists(): time.sleep(20)
    S = [np.load(OUT / "strokes" / f"{n}.npy", mmap_mode="r") for n in ("key", "xy", "tag", "source")]; angle = int(round(ANGLE / 180 * 256)); sums, pairs = [], []
    points, limits = (pq.ParquetFile(HOME / k / "world" / name) for k in ("points", "overture_limits"))
    for g in range(points.metadata.num_row_groups):
        x, y, d, c, dm = (points.read_row_group(g, use_threads=False)[k].to_numpy() for k in ("x", "y", "turn", "class", "dm")); ahead, back = (limits.read_row_group(g, use_threads=False)[k].to_numpy() for k in ("ahead", "back"))
        P, tag, src = strokes_near(S, x, y); reach = np.where(c < DIVIDED, WIDE, NEAR); k = tag >> 2 & 7; real = (k == POSTED) | (k == MIXED); Q, T, Z = P[real], tag[real], src[real]
        i = beside(x, y, d, Q, (T >> 8).astype(np.int64), reach, angle); on = i >= 0; ours, kind, source, other = (np.zeros(len(x), np.uint8) for _ in range(4)); ours[on], kind[on], source[on] = T[i[on]] >> 8, T[i[on]] >> 2 & 7, Z[i[on]]
        j = beside(x, y, d, P[~real], -k[~real].astype(np.int64), reach, angle); other[j >= 0] = k[~real][j[j >= 0]]
        way = np.zeros(len(x), np.int8); e = np.flatnonzero(on & differ(ahead, back)); q = Q[i[e]].astype(np.float64); way[e] = same_way(sense(x, y, c, dm, e), q[:, 2:] - q[:, :2]) * ((T[i[e]] & 3).astype(np.int8) - 1)
        is_ = classes(kind, other, ahead, back, way); theirs = compared(ahead, back, way); tile = (x.astype(np.uint64) >> 18) << 17 | (y.astype(np.uint64) >> 18) << 3 | c
        u, n = np.unique(tile, return_inverse=True); sums.append((u, np.column_stack([np.bincount(n, weights=dm * is_[:, m]) for m in range(len(COLUMNS))])))
        m = on & (theirs > 0); u, n = np.unique(tile[m] << 32 | source[m].astype(np.uint64) << 24 | kind[m].astype(np.uint64) << 16 | ours[m].astype(np.uint64) << 8 | theirs[m], return_inverse=True); pairs.append((u, np.bincount(n, weights=dm[m], minlength=len(u))[:, None]))
    place = lambda u: {"x": (u >> 17).astype(np.uint16), "y": ((u >> 3) & 16383).astype(np.uint16), "class": (u & 7).astype(np.uint8)}
    u, v = once(sums); pq.write_table(pa.table({**place(u), **{n: v[:, m] for m, n in enumerate(COLUMNS)}}), OUT / "tiles14" / name, compression="zstd")
    u, v = once(pairs); b = lambda s: (u >> s & 255).astype(np.uint8); pq.write_table(pa.table({**place(u >> 32), "ours": b(8), "theirs": b(0), "kind": b(16), "source": b(24), "dm": v[:, 0]}), OUT / "pairs" / name, compression="zstd")
    return name, points.metadata.num_rows


def match():
    t = time.time(); names = sorted(p.name for p in (HOME / "points" / "world").glob("[0-9]*.parquet"))
    for k in ("tiles14", "pairs"): (OUT / k).mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(3) as ex:
        for name, n in ex.map(one_file, names): print(name, n, round(time.time() - t), "s", flush=True)


if __name__ == "__main__":
    for step in sys.argv[1:]: globals()[step]()
