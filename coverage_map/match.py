"""Step 3: asks for every point of Overture road whether one of our lines runs beside it, and adds up the km by tile of zoom 14, road class and attribute.

uv run --no-project --with pyarrow,pyyaml,numpy,numba python coverage_map/match.py world
uv run --no-project --with pyarrow,pyyaml,numpy,numba python coverage_map/match.py florida-georgia --trial    keeps the answer of every point for 15, 25 and 40 m

Reads  $COVERAGE_MAP/points/<area>/*.parquet and $COVERAGE_MAP/strokes/
Writes $COVERAGE_MAP/tiles14/<area>/<file>.parquet: x, y, class, dm (all points), dm_<bit> for each bit of attributes.py, and dm_12 and dm_13 for any of them (with_any). A plain test of place and direction, no matching of ids
"""
import pathlib, sys, time
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pyarrow as pa, pyarrow.parquet as pq
import geo
sys.path+= [str(pathlib.Path(__file__).resolve().parent.parent)]
from rst import places  # noqa: E402

HOME = places.folder("COVERAGE_MAP")
ANGLE, BITS = 30.0, 14
NEAR, WIDE = 25.0, 40.0  # metres. WIDE is for motorways and trunk roads: Overture draws both sides, many sources one line, and the median strip lies between
DIVIDED = 2  # the first classes of points.CLASSES: motorway, trunk
REAL_BITS = 0b010101010101  # attributes.py: the even bits are real values, the bit above each is a filled-in one
ANY = 12  # and 13: the pair after those of attributes.py
TRIAL = (15.0, 25.0, 40.0)
QUIET = places.folder("RST_QUIET")


def strokes_near(S, x, y):
    """The pieces around some points: whole tiles of zoom 12 and a margin for pieces of up to 1 km whose middle lies outside."""
    key, xy, *tags = S; pad = int(1100 / min(geo.metres(float(y.min())), geo.metres(float(y.max())))); s = 20
    tx0, tx1 = max(0, int(x.min()) - pad) >> s, min(2**32 - 1, int(x.max()) + pad) >> s; ty0, ty1 = max(0, int(y.min()) - pad) >> s, min(2**32 - 1, int(y.max()) + pad) >> s
    rows = np.arange(ty0, ty1 + 1, dtype=np.uint32) << 12; a, b = np.searchsorted(key, rows | tx0), np.searchsorted(key, rows | tx1, side="right")
    span = [(i, j) for i, j in zip(a, b) if j > i]
    if not span: return np.empty((0, 4), np.uint32), *[t[:0] for t in tags]
    return np.concatenate([xy[i:j] for i, j in span]), *[np.concatenate([t[i:j] for i, j in span]) for t in tags]


def with_any(hit):
    """The bits of a point, from those of the lines beside it. Filled-in only where there is no real value; and one more pair for all attributes together, so that a road with several counts once: a real value of any of them, truck volumes and road width too, or else only filled-in ones."""
    hit = hit & ~((hit & REAL_BITS) << 1).astype(np.uint16); real = hit & REAL_BITS
    return hit | (real > 0).astype(np.uint16) << ANY | ((real == 0) & (hit > 0)).astype(np.uint16) << ANY + 1


def one_file(job):
    path, area, trial = job; path = pathlib.Path(path); out = HOME / "tiles14" / area / path.name; out.parent.mkdir(parents=True, exist_ok=True)
    if QUIET.exists():
        while QUIET.exists(): time.sleep(20)
    S = [np.load(HOME / "strokes" / f"{n}.npy", mmap_mode="r") for n in ("key", "xy", "bits")]; f = pq.ParquetFile(path); sums = []; n = 0; answers = []
    radii = np.array(TRIAL if trial else (NEAR, WIDE)); angle = int(round(ANGLE / 180 * 256))
    for g in range(f.metadata.num_row_groups):
        t = f.read_row_group(g, use_threads=False); x, y, d, c, dm = (t[k].to_numpy() for k in ("x", "y", "turn", "class", "dm")); n += len(x)
        P, b = strokes_near(S, x, y); hit = geo.near(x, y, d, P, b, radii, angle)
        if trial: answers.append(t.append_column("hit15", pa.array(hit[:, 0])).append_column("hit25", pa.array(hit[:, 1])).append_column("hit40", pa.array(hit[:, 2]))); hit = hit[:, 1:]
        hit = with_any(np.where(c < DIVIDED, hit[:, 1], hit[:, 0]))
        tile = (x.astype(np.uint64) >> 18) << 17 | (y.astype(np.uint64) >> 18) << 3 | c
        u, i = np.unique(tile, return_inverse=True); cols = [np.bincount(i, weights=dm)] + [np.bincount(i, weights=dm * ((hit >> k) & 1)) for k in range(BITS)]
        sums.append((u, np.column_stack(cols)))
    if not sums: return path.name, 0
    u, i = np.unique(np.concatenate([s[0] for s in sums]), return_inverse=True); v = np.vstack([s[1] for s in sums]); v = np.column_stack([np.bincount(i, weights=v[:, k]) for k in range(BITS + 1)]).astype(np.uint32)
    pq.write_table(pa.table({"x": (u >> 17).astype(np.uint16), "y": ((u >> 3) & 16383).astype(np.uint16), "class": (u & 7).astype(np.uint8), "dm": v[:, 0], **{f"dm_{k}": v[:, k + 1] for k in range(BITS)}}), out, compression="zstd")
    if trial: (HOME / "answers" / area).mkdir(parents=True, exist_ok=True); pq.write_table(pa.concat_tables(answers), HOME / "answers" / area / path.name, compression="zstd")
    return path.name, n


def main(areas, trial):
    for area in areas:
        t = time.time(); files = sorted(p for p in (HOME / "points" / area).glob("*.parquet") if not p.name.startswith(".")); total = 0
        with ProcessPoolExecutor(3) as ex:
            for name, n in ex.map(one_file, [(str(p), area, trial) for p in files]): total += n; print(area, name, n, round(time.time() - t), "s", flush=True)
        print(area, total, "points", flush=True)


if __name__ == "__main__": main([a for a in sys.argv[1:] if a != "--trial"], "--trial" in sys.argv)
