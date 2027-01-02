"""Trial, step 1: the speed limits that Overture has at the points of points.py, in the same order. Kept apart: nothing here enters our totals, sources or downloads.

uv run --no-project --with pyarrow,numpy,numba,shapely python coverage_map/overture_limits.py world

Reads  Overture transportation, type segment (class, geometry, speed_limits, sources), and $COVERAGE_MAP/points/<area> to make sure that the points are the same
Writes $COVERAGE_MAP/overture_limits/<area>/<file>.parquet: ahead and back, the limit in km/h for each direction (0 none, 255 a variable limit without a number),
       and origin, the bits of ORIGINS that Overture names for this stretch; <file>.json with counts of what `sources` names

A limit counts at a point if its `between` range holds the point and it is meant for all vehicles at all times. A limit for one direction counts, and stands above one for both.
"""
import collections, json, pathlib, sys, time
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pyarrow as pa, pyarrow.compute as pc, pyarrow.fs as fs, pyarrow.parquet as pq
import geo
from points import AREAS, BUCKET, HOME, QUIET, groups, numbers, store, walked

ORIGINS = {"OpenStreetMap": 1, "TomTom": 2}  # 4 is any other
VARIABLE = 255
ONLY_SOME = ("during", "using", "recognized", "mode", "vehicle")  # a limit with one of these holds for some vehicles or times only
KMH = 1.609344


def flat(t, column):
    """The entries of a list column in one row: their rows, and a function that returns a field."""
    c = t[column].combine_chunks(); s = c.flatten()
    return pc.list_parent_indices(c).to_numpy(), lambda *f: pc.struct_field(s, list(f))


def whole(field):
    """`between` as two numbers, the whole length where it is missing."""
    end = lambda i, other: pc.fill_null(pc.list_element(field, i), other).to_numpy(zero_copy_only=False).astype(np.float64)
    return end(0, 0.0), end(1, 1.0)


def limits(t):
    """row, from, to, km/h, direction (0 both, 1 ahead, -1 back) of the limits that hold for all."""
    row, f = flat(t, "speed_limits"); some = np.zeros(len(row), bool)
    for k in ONLY_SOME:
        v = f("when", k); some |= pc.fill_null(pc.is_valid(v) if pa.types.is_string(v.type) else pc.greater(pc.list_value_length(v), 0), False).to_numpy(zero_copy_only=False)
    value = pc.fill_null(f("max_speed", "value"), 0).to_numpy(zero_copy_only=False); mph = pc.fill_null(pc.equal(f("max_speed", "unit"), "mph"), False).to_numpy(zero_copy_only=False)
    changing = pc.fill_null(f("is_max_speed_variable"), False).to_numpy(zero_copy_only=False); kmh = np.clip(np.rint(np.where(mph, value * KMH, value)), 0, 250); kmh = np.where((kmh == 0) & changing, VARIABLE, kmh).astype(np.uint8)
    heading = f("when", "heading"); way = np.where(pc.fill_null(pc.equal(heading, "forward"), False).to_numpy(zero_copy_only=False), 1, np.where(pc.fill_null(pc.equal(heading, "backward"), False).to_numpy(zero_copy_only=False), -1, 0))
    lo, hi = whole(f("between")); k = ~some & (kmh > 0); return row[k], lo[k], hi[k], kmh[k], way[k]


def at_points(t, line, n):
    """ahead, back and origin for each point; `line` is the row of each of the n points."""
    count = np.bincount(line, minlength=len(t)); start = np.r_[0, np.cumsum(count)[:-1]]; ahead, back, origin = (np.zeros(n, np.uint8) for _ in range(3))
    row, lo, hi, kmh, way = limits(t)
    for ways, over in (((0,), False), ((1, -1), True)):
        for slot, this in ((ahead, 1), (back, -1)):
            k = np.isin(way, [w for w in ways if w in (0, this)]); geo.paint(slot, start, count, row[k], lo[k], hi[k], kmh[k], over)
    row, f = flat(t, "sources"); data, about = (np.asarray(pc.fill_null(f(k), "").to_pylist(), object) for k in ("dataset", "property")); lo, hi = whole(f("between")); road = about == ""
    for name, bit in [*ORIGINS.items(), ("", 4)]:
        k = road & (data == name if name else ~np.isin(data, list(ORIGINS))); one = np.zeros(n, np.uint8); geo.paint(one, start, count, row[k], lo[k], hi[k], np.full(k.sum(), bit, np.uint8), True); origin |= one
    return ahead, back, origin


def named(t):
    """How many entries `sources` has, by property, dataset, license, provider and resource, on roads with a limit and without."""
    row, f = flat(t, "sources"); has = pc.is_valid(t["speed_limits"]).to_numpy()[row]
    g = pa.table({"limit": has, **{k: pc.fill_null(f(k), "") for k in ("property", "dataset", "license", "provider", "resource")}}); g = g.group_by(g.column_names).aggregate([([], "count_all")])
    return {json.dumps([v for k, v in r.items() if k != "count_all"]): r["count_all"] for r in g.to_pylist()}


def one_file(job):
    path, area, box = job; name = pathlib.Path(path).name.split("-")[1]; out = HOME / "overture_limits" / area / f"{name}.parquet"; was = HOME / "points" / area / f"{name}.parquet"
    if out.with_suffix(".json").exists() or not was.exists(): return name, 0, 0.0
    while QUIET.exists(): time.sleep(20)
    pa.set_cpu_count(1); meta = pq.ParquetFile(path, filesystem=store()).metadata; out.parent.mkdir(parents=True, exist_ok=True); kept = pq.ParquetFile(was); told, g, n, has, writer = collections.Counter(), 0, 0, 0.0, None
    for t, (x, y, d, m, line, total) in walked(path, meta, groups(meta, box), box, ("speed_limits", "sources")):
        number, *_ = numbers(t); keep = number[line] < 255; told.update(named(t))
        if not keep.any(): continue
        old = kept.read_row_group(g, columns=["x", "y"], use_threads=False); g += 1
        if not (np.array_equal(old["x"].to_numpy(), x[keep]) and np.array_equal(old["y"].to_numpy(), y[keep])): raise ValueError(f"{name}, row group {g - 1}: not the points of {was}")
        ahead, back, origin = at_points(t, line, len(line)); row = pa.table({"ahead": ahead[keep], "back": back[keep], "origin": origin[keep]}); n += len(row); has += float(m[keep][(ahead | back)[keep] > 0].sum()) / 1000
        if writer is None: writer = pq.ParquetWriter(out, row.schema, compression="zstd")
        writer.write_table(row, row_group_size=len(row))
    if writer: writer.close()
    if g != kept.metadata.num_row_groups: raise ValueError(f"{name}: {g} row groups, {kept.metadata.num_row_groups} in {was}")
    out.with_suffix(".json").write_text(json.dumps({"file": path, "sources": told}, indent=0)); return name, n, has


def main(areas):
    files = sorted(f.path for f in store().get_file_info(fs.FileSelector(BUCKET)) if f.size)
    for area in areas:
        t = time.time(); box = AREAS.get(area) if area != "world" else None
        with ProcessPoolExecutor(3) as ex:
            for name, n, km in ex.map(one_file, [(f, area, box) for f in files]):
                if n: print(area, name, n, "points,", round(km), "km with a limit", round(time.time() - t), "s", flush=True)


if __name__ == "__main__": main(sys.argv[1:])
