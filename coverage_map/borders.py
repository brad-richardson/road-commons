"""Which places the roads of a square belong to, where a border runs through the square. The map needs it to fade the squares outside a picked place.

uv run --no-project --with duckdb,pyyaml,numpy,numba,shapely,pyarrow,pmtiles python coverage_map/borders.py      after points.py; our own sources play no part in it

Reads  $COVERAGE_MAP/points/world, $RST_NATURALEARTH
Writes $COVERAGE_MAP/borders.parquet: x, y of a square of zoom 14, place (a country or a US state), one row for each place that has a point of a road in the square
"""
import time
from concurrent.futures import ProcessPoolExecutor
import duckdb, numpy as np, pyarrow as pa, pyarrow.parquet as pq, shapely
import pyramid as Y
from points import QUIET

FILE, BITS, STEP = Y.HOME / "borders.parquet", Y.HOME / "tmp" / "borders.npy", 19  # points are told apart to a square of zoom 19, 76 m at the equator


def crossed(lines, zoom=14):
    """x << zoom | y of the squares that lines in degrees run through, once each. A line is followed in steps of a quarter of a square."""
    c, i = shapely.get_coordinates(shapely.get_parts(lines), return_index=True); n = 2**zoom
    x, y = (c[:, 0] + 180) / 360 * n, (1 - np.arcsinh(np.tan(np.radians(np.clip(c[:, 1], -85.05, 85.05)))) / np.pi) / 2 * n; same = i[1:] == i[:-1]
    x0, y0, dx, dy = x[:-1][same], y[:-1][same], np.diff(x)[same], np.diff(y)[same]; steps = np.ceil(np.maximum(abs(dx), abs(dy)) * 4).astype(np.int64) + 1
    k = np.repeat(np.arange(len(steps)), steps); t = (np.arange(len(k)) - np.repeat(np.cumsum(steps) - steps, steps)) / np.maximum(steps[k] - 1, 1)
    X, Y_ = (np.clip(np.floor(a), 0, n - 1).astype(np.int64) for a in (x0[k] + t * dx[k], y0[k] + t * dy[k])); return np.unique(X << zoom | Y_)


def inside(name):
    """The points of one file that lie in a crossed square, as x << STEP | y."""
    while QUIET.exists(): time.sleep(20)
    bits, f, out = np.load(BITS, mmap_mode="r"), pq.ParquetFile(Y.HOME / "points" / "world" / name), []
    for g in range(f.metadata.num_row_groups):
        t = f.read_row_group(g, columns=["x", "y"], use_threads=False); x, y = (t[k].to_numpy().astype(np.int64) for k in "xy"); at = (x >> 18) << 14 | y >> 18
        on = bits[at >> 3] >> (at & 7) & 1 > 0; out.append(np.unique((x[on] >> 32 - STEP) << STEP | y[on] >> 32 - STEP))
    return np.unique(np.concatenate(out))


def main():
    t0 = time.time(); con = duckdb.connect(config={"geometry_minimum_shredding_size": -1}); con.execute("set threads=3; set memory_limit='1GB'"); lands, states = Y.shapes(con); con.close()
    k = np.unique(np.concatenate([crossed(Y.shared(np.array([r[2] for r in rows]))) for rows in (lands, states)])); bits = np.zeros(1 << 25, np.uint8); np.bitwise_or.at(bits, k >> 3, (1 << (k & 7)).astype(np.uint8)); np.save(BITS, bits)
    print(len(k), "squares on a border", round(time.time() - t0), "s", flush=True)
    with ProcessPoolExecutor(3) as ex: p = np.unique(np.concatenate(list(ex.map(inside, sorted(p.name for p in (Y.HOME / "points" / "world").glob("[0-9]*.parquet"))))))
    x, y = p >> STEP, p & (1 << STEP) - 1; none = np.zeros((len(p), 1), np.uint8); _, mine = Y.by_place(x, y, none, lands, STEP); us = np.isin(mine, [i for i, r in enumerate(lands) if r[0] == "US"]); _, his = Y.by_place(x[us], y[us], none[us], states, STEP)
    up = STEP - 14; at = np.concatenate([(x >> up) << 14 | y >> up, ((x >> up) << 14 | y >> up)[us]]); key = np.concatenate([np.array([r[0] for r in lands] + [""])[mine], np.array([r[0] for r in states] + [""])[his]])
    names, i = np.unique(key, return_inverse=True); pairs = np.unique((at << 12 | i)[key != ""]); at, i = pairs >> 12, pairs & 4095
    pq.write_table(pa.table({"x": (at >> 14).astype(np.uint16), "y": (at & 16383).astype(np.uint16), "place": pa.array(names[i])}), FILE, compression="zstd"); BITS.unlink()
    print(len(p), "places on roads,", len(np.unique(at)), "squares,", len(pairs), "rows", round(time.time() - t0), "s")


if __name__ == "__main__": main()
