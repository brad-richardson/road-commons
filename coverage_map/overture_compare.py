"""Trial, step 2: our speed limits beside those that Overture has from OpenStreetMap. Kept apart: nothing here enters our totals, sources or downloads.

uv run --no-project --with duckdb,pyyaml,numpy,numba,pandas,shapely,pyarrow,pmtiles python coverage_map/overture_compare.py strokes
uv run --no-project --with duckdb,pyyaml,numpy,numba,pandas,shapely,pyarrow,pmtiles python coverage_map/overture_compare.py match tables     (apart from strokes: numba in the new processes would find areas/coverage.py)

strokes  our lines with a limit once more, now with the value: $COVERAGE_MAP/overture_compare/strokes/{key,xy,bits,kmh,way}.npy
match    $COVERAGE_MAP/overture_compare/tiles14/<file>.parquet, tenths of a metre by square of zoom 14 and class, one column for each of COLUMNS, and pairs/<file>.parquet, the two values where both have one and they can be compared
tables   overture-limits.csv (world, countries, US states), overture-agreement.csv (by country and class), and for the page overture.pmtiles and overture.json

At a point where Overture has a limit, ours is that of our nearest line in reach (match.py has the distances). Roads are not matched one by one, so the agreement is a rough figure.
Where their limit differs by direction, ours is compared with theirs for the same direction if our line says for which one it is. Otherwise the point is counted under `differ` and left out of the agreement.
"""
import csv, json, pathlib, sys, time
from concurrent.futures import ProcessPoolExecutor
import duckdb, numpy as np, pyarrow as pa, pyarrow.parquet as pq, shapely
import geo
from match import ANGLE, DIVIDED, HOME, NEAR, QUIET, WIDE, strokes_near
from points import CLASSES, MAIN, RELEASE

OUT = HOME / "overture_compare"
COLUMNS = ["all", "both", "ours", "theirs", "filled_theirs", "filled", "unclear", "one_way", "differ", "by_way"]
# both, only ours, only theirs; filled_theirs and filled: a filled-in value of ours beside a limit of theirs, and beside none (the first is part of theirs, the second of neither)
# unclear: Overture has a limit but names another origin than OpenStreetMap for that stretch: not counted as theirs. one_way: their limit is given for one direction only
# differ and by_way are parts of both: their limits for the two directions differ, and ours cannot be compared with either, or it can
VARIABLE = 255


def strokes():
    from strokes import connect, key
    import attributes as A
    from attributes import lines
    from rst import hpms_years
    con, cat, t0 = connect("1.5GB"), lines.catalogue(), time.time(); xy, bits, kmh, ways = [], [], [], []
    for source in json.loads((HOME / "public_ids.json").read_text()):
        if not lines.files(source, "speed_limits"): continue
        years = lines.hpms_rows(con, cat, "speed_limits") if source in hpms_years.SOURCES["speed_limits"].values() else None
        if not A.rows(con, source, "speed_limits", years): continue
        for d in con.execute("select (bits & 3)::usmallint b, case when bits & 1 > 0 then least(250, greatest(1, round(kmh)))::usmallint else 0::usmallint end v, (way + 1)::usmallint way, g from rows where bits & 3 > 0").to_arrow_reader(50_000):
            g, i = shapely.get_parts(shapely.from_wkb(d["g"].to_numpy(zero_copy_only=False)), return_index=True)
            if not len(g): continue
            _, c, (off,) = shapely.to_ragged_array(g); both = (d["b"].to_numpy() | d["way"].to_numpy() << 2 | d["v"].to_numpy() << 8)[i].astype(np.uint16)  # the tag of a piece carries the value and the direction too
            p, b = geo.pieces(c, off.astype(np.int64), both, 1000.0); xy.append(p.copy()); bits.append((b & 3).astype(np.uint16)); kmh.append((b >> 8).astype(np.uint8)); ways.append((b >> 2 & 3).astype(np.int8) - np.int8(1))
        print(source, sum(map(len, xy)), round(time.time() - t0), "s", flush=True)
    con.close(); f = OUT / "strokes"; f.mkdir(parents=True, exist_ok=True); k = np.concatenate([key(p) for p in xy]); order = np.argsort(k, kind="stable"); np.save(f / "key.npy", k[order])
    all_, i = np.empty((len(k), 4), np.uint32), len(k)
    while xy: p = xy.pop(); i -= len(p); all_[i:i + len(p)] = p  # from the end, so that each part is let go once it is copied
    out = np.lib.format.open_memmap(f / "xy.npy", "w+", np.uint32, all_.shape)
    for i in range(0, len(k), 10_000_000): out[i:i + 10_000_000] = all_[order[i:i + 10_000_000]]
    del all_
    for n, parts in (("bits", bits), ("kmh", kmh), ("way", ways)): np.save(f / f"{n}.npy", np.concatenate(parts)[order])
    print(len(k), "pieces", round(time.time() - t0), "s")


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


def classes(filled, ours, ahead, back, origin, way):
    """One column of true or false for each of COLUMNS."""
    any_ = (ahead | back) > 0; clear = origin == 1; theirs = any_ & clear; real = ours > 0; fill = filled & ~real
    return np.column_stack([np.ones(len(ours), bool), real & theirs, real & ~theirs, ~real & theirs, fill & theirs, fill & ~theirs, any_ & ~clear, theirs & ((ahead == 0) | (back == 0)),
                            real & theirs & differ(ahead, back) & (way == 0), real & theirs & differ(ahead, back) & (way != 0)])


def one_file(name):
    while QUIET.exists(): time.sleep(20)
    S = [np.load(OUT / "strokes" / f"{n}.npy", mmap_mode="r") for n in ("key", "xy", "bits", "kmh", "way")]; angle = int(round(ANGLE / 180 * 256)); sums, pairs = [], []
    points, limits = (pq.ParquetFile(HOME / k / "world" / name) for k in ("points", "overture_limits"))
    for g in range(points.metadata.num_row_groups):
        x, y, d, c, dm = (points.read_row_group(g, use_threads=False)[k].to_numpy() for k in ("x", "y", "turn", "class", "dm")); ahead, back, origin = (limits.read_row_group(g, use_threads=False)[k].to_numpy() for k in ("ahead", "back", "origin"))
        P, b, v, w = strokes_near(S, x, y); reach = np.where(c < DIVIDED, WIDE, NEAR); real = b & 1 > 0
        which = geo.nearest(x, y, d, P[real], v[real], reach, angle); found = which >= 0; ours = np.zeros(len(x), np.uint8); ours[found] = v[real][which[found]]
        filled = geo.nearest(x, y, d, P[~real], np.zeros((~real).sum(), np.uint8), reach, angle) >= 0
        way = np.zeros(len(x), np.int8); i = np.flatnonzero(found & differ(ahead, back)); q = P[real][which[i]].astype(np.float64); way[i] = same_way(sense(x, y, c, dm, i), q[:, 2:] - q[:, :2]) * w[real][which[i]]
        theirs = compared(ahead, back, way); is_ = classes(filled, ours, ahead, back, origin, way); tile = (x.astype(np.uint64) >> 18) << 17 | (y.astype(np.uint64) >> 18) << 3 | c
        u, i = np.unique(tile, return_inverse=True); sums.append((u, np.column_stack([np.bincount(i, weights=dm * is_[:, k]) for k in range(len(COLUMNS))])))
        k = is_[:, 1] & (theirs > 0); theirs = theirs[k]; u, i = np.unique(tile[k] << 16 | ours[k].astype(np.uint64) << 8 | theirs, return_inverse=True); pairs.append((u, np.bincount(i, weights=dm[k], minlength=len(u))[:, None]))
    place = lambda u: {"x": (u >> 17).astype(np.uint16), "y": ((u >> 3) & 16383).astype(np.uint16), "class": (u & 7).astype(np.uint8)}
    def once(parts):
        u, i = np.unique(np.concatenate([p[0] for p in parts]), return_inverse=True); v = np.concatenate([p[1] for p in parts]); return u, np.column_stack([np.bincount(i, weights=v[:, k], minlength=len(u)) for k in range(v.shape[1])]).astype(np.uint32)
    u, v = once(sums); pq.write_table(pa.table({**place(u), **{n: v[:, k] for k, n in enumerate(COLUMNS)}}), OUT / "tiles14" / name, compression="zstd")
    u, v = once(pairs); pq.write_table(pa.table({**place(u >> 16), "ours": ((u >> 8) & 255).astype(np.uint8), "theirs": (u & 255).astype(np.uint8), "dm": v[:, 0]}), OUT / "pairs" / name, compression="zstd")
    return name, points.metadata.num_rows


def match():
    t = time.time(); names = sorted(p.name for p in (HOME / "points" / "world").glob("[0-9]*.parquet"))
    for k in ("tiles14", "pairs"): (OUT / k).mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(3) as ex:
        for name, n in ex.map(one_file, names): print(name, n, round(time.time() - t), "s", flush=True)


FIELDS = ["a", "m", "ba", "bm", "oa", "om", "ea", "em", "fa", "fm"]  # km of all and of main roads: in total, with both, only ours, only theirs, and with neither but a filled-in value of ours


def tables():
    import pyramid as Y
    t0 = time.time(); con = duckdb.connect(config={"geometry_minimum_shredding_size": -1}); con.execute(f"set threads=3; set memory_limit='1GB'; set enable_progress_bar=false; set temp_directory='{HOME}/tmp'"); lands, states = Y.shapes(con); wide = [f"{k}_{r}" for k in COLUMNS for r in ("all", "main")]
    cols = ", ".join(f'sum("{k}")::uinteger {k}_all, coalesce(sum("{k}") filter(class < {len(MAIN)}), 0)::uinteger {k}_main' for k in COLUMNS)
    con.execute(f"create temp table s as select x::int x, y::int y, {cols} from '{OUT}/tiles14/[0-9]*.parquet' group by 1, 2"); n = con.execute("select count(*) from s").fetchone()[0]
    x, y, v, i = np.empty(n, np.int64), np.empty(n, np.int64), np.empty((n, len(wide)), np.uint32), 0; got = con.execute(f"select x, y, {', '.join(wide)} from s")
    while len(t := got.fetch_df_chunk(250)):
        j = i + len(t); x[i:j], y[i:j] = t["x"], t["y"]
        for k, f in enumerate(wide): v[i:j, k] = t[f]
        i = j
    con.execute("drop table s"); by, mine = Y.by_place(x, y, v, lands); us = np.isin(mine, [i for i, r in enumerate(lands) if r[0] == "US"]); by_state, his = Y.by_place(x[us], y[us], v[us], states); print(n, "squares", round(time.time() - t0), "s", flush=True)
    keys = np.array([r[0] for r in lands] + [""], object); keys2 = np.array([r[0] for r in states] + [""], object); names = {k: q[0] for k, q in (*by.items(), *by_state.items())}
    con.register("a1", pa.table({"x": x.astype(np.int32), "y": y.astype(np.int32), "key": pa.array(keys[mine]).dictionary_encode()})); con.register("a2", pa.table({"x": x[us].astype(np.int32), "y": y[us].astype(np.int32), "key": pa.array(keys2[his]).dictionary_encode()}))
    con.execute(f"create temp table p as select x::int x, y::int y, class, ours::int ours, theirs::int theirs, dm / 1e4 km from '{OUT}/pairs/[0-9]*.parquet'")
    con.execute("create temp table k as select key::varchar as place, class, ours, theirs, sum(km) km from p join a1 using (x, y) group by all union all select key::varchar, class, ours, theirs, sum(km) from p join a2 using (x, y) where key <> '' group by all union all select 'world', class, ours, theirs, sum(km) from p group by all")
    con.execute("copy (select place, class, ours, theirs, round(km, 2) km from k order by place, class, km desc) to '" + str(OUT / "values.csv") + "' (header)")
    agree = con.execute(f"""with g as (select place, unnest(['all', c, case when class < {len(MAIN)} then 'main' end]) road, ours, theirs, km from (select *, {CLASSES!r}[class + 1] c from k)),
        h as (select place, road, ours, theirs, sum(km) km from g where road is not null group by all)
        select place, road, sum(km) km, sum(km) filter(ours = theirs) same, sum(km) filter(abs(ours - theirs) <= 10) near, sum(km) filter(ours > theirs) higher, sum(km) filter(ours < theirs) lower,
        arg_max(ours || ' / ' || theirs, km) filter(ours <> theirs) most from h group by 1, 2""").fetchall()
    con.execute(f"create temp table d as select x::int x, y::int y, class, differ / 1e4 km from '{OUT}/tiles14/[0-9]*.parquet' where differ > 0")
    apart = {(r[0], r[1]): r[2] for r in con.execute(f"""with g as (select key::varchar place, class, km from d join a1 using (x, y) union all select key::varchar, class, km from d join a2 using (x, y) where key <> '' union all select 'world', class, km from d),
        h as (select place, unnest(['all', {CLASSES!r}[class + 1], case when class < {len(MAIN)} then 'main' end]) road, km from g) select place, road, sum(km) from h where road is not null group by 1, 2""").fetchall()}; con.close(); print("pairs", round(time.time() - t0), "s", flush=True)
    world = sum(q for _, q in by.values()); rows = [("world", ("World", world)), *sorted([*by.items(), *by_state.items()], key=lambda q: -q[1][1][0])]; at = {f: i for i, f in enumerate(wide)}; same = {(r[0], r[1]): r for r in agree}
    share = lambda a, b: round(100 * float(a) / float(b), 1) if b else ""
    with open(OUT / "overture-limits.csv", "w", newline="") as o:
        w = csv.writer(o); parts = ("both", "ours", "theirs", "neither"); w.writerow(["key", "name", *[f"{r}_{h}" for r in ("all", "main") for h in ("roads_km", *[f"{p}_km" for p in parts], *[f"{p}_pct" for p in parts], "theirs_beside_our_filled_in_km", "only_our_filled_in_km", "unclear_origin_km", "their_limit_one_way_km", "directions_differ_km", "compared_by_direction_km", "compared_km", "same_value_pct")]])
        for key, (name, q) in rows:
            line = [key, name]
            for r in ("all", "main"):
                g = lambda c: float(q[at[f"{c}_{r}"]]); km = [g("both"), g("ours"), g("theirs")]; km.append(g("all") - sum(km)); s = same.get((key, r))
                line += [round(g("all"), 1), *[round(k, 1) for k in km], *[share(k, g("all")) for k in km], *[round(g(c), 1) for c in COLUMNS[4:]], round(s[2], 1) if s else 0, share(s[3] or 0, s[2]) if s else ""]
            w.writerow(line)
    order = {c: i for i, c in enumerate(["all", "main", *CLASSES])}; rank = {k: i for i, (k, _) in enumerate(rows)}
    with open(OUT / "overture-agreement.csv", "w", newline="") as o:
        w = csv.writer(o); w.writerow(["key", "name", "roads", "directions_differ_km", "compared_km", "same_pct", "within_10_kmh_pct", "ours_higher_pct", "ours_lower_pct", "most_common_difference_ours_theirs_kmh"])
        for r in sorted(agree, key=lambda r: (rank.get(r[0], 999), order[r[1]])):
            if r[2] >= 10: w.writerow([r[0], {"world": "World"}.get(r[0], names.get(r[0], "")), r[1], round(apart.get((r[0], r[1]), 0), 1), round(r[2], 1), *[share(k or 0, r[2]) for k in r[3:7]], r[7]])
    pick = [at[f"{c}_{r}"] for c in ("all", "both", "ours", "theirs", "filled") for r in ("all", "main")]; tiles = {}; v = v[:, pick]; Y.levels(tiles, x, y, v, FIELDS, t0)
    sizes = Y.save({at: Y.gz(d) for at, d in tiles.items()}, OUT / "overture.pmtiles", "Speed limits: ours beside those of OpenStreetMap in Overture", "OpenStreetMap contributors (ODbL), Overture Maps Foundation", {"squares": FIELDS})
    def numbers(key, q):
        out = {f: round(float(q[i]), 1) for f, i in zip(FIELDS, pick) if q[i] >= .05}
        for r, f in (("all", "a"), ("main", "m")):
            if s := same.get((key, r)): out |= {f"k{f}": round(s[2], 1), f"q{f}": round(s[3] or 0, 1)}  # km compared, km with the same value
        return out
    (OUT / "overture.json").write_text(json.dumps({"release": RELEASE, "world": numbers("world", world), "places": {k: {"name": n, **numbers(k, q)} for k, (n, q) in rows[1:] if k}}, ensure_ascii=False, separators=(",", ":")))
    print("MB by zoom", {z: round(b / 1e6, 1) for z, b in sorted(sizes.items())}, round(time.time() - t0), "s")


if __name__ == "__main__":
    for step in sys.argv[1:]: globals()[step]()
