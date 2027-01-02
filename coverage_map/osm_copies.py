"""Did a publisher take its lines from OpenStreetMap? Compares a sample of the lines of every converted source with the roads of Overture that are on our disks. Reads only; no table is changed.

uv run --no-project --with pyarrow,pyyaml,numpy,numba,shapely python coverage_map/osm_copies.py vertices sample points test

vertices  every vertex of the road files in FILES, as whole numbers of 1e-7 degrees (OpenStreetMap stores exactly 7 decimals), and the squares of 0.05 degrees they cover
sample    for each table with lines: 300 lines (or $OSM_LINES) of 5 vertices or more spread over its area, and 300 inside the squares with vertices
points    the points of points.py (one for every 50 m of Overture road in the world, on the road to 1 cm) near the sampled lines
net       no sample: every line of every table whose vertices were written with 7 decimals once, as OpenStreetMap writes them, although the table is finer; also after a change of datum. Run with OSM_RUN=net, then points and test
test      a line for each table in $OSM_COPIES/lines-300/test.csv, and the lines that match in hits.parquet
With OSM_AREAS=1 every state or area of a table is a sample of its own: a national file can hold one bad state (Puerto Rico in HPMS).
A copied line has the same vertices, and passes through the points to the centimetre. A line drawn on its own does neither, however exact it is.
"""
import csv, json, os, pathlib, sys, time, zlib
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pyarrow as pa, pyarrow.parquet as pq, shapely
from numba import njit
import geo
sys.path+= [str(pathlib.Path(__file__).resolve().parent.parent)]
from rst import places  # noqa: E402

OUT = places.folder("RST_OUT")
WORK = places.folder("OSM_COPIES")
POINTS = places.folder("COVERAGE_MAP") / "points/world"
RUN = WORK / os.environ.get("OSM_RUN", f"lines-{os.environ.get('OSM_LINES', 300)}")  # sample, points and result of one run; the vertices serve all
QUIET = places.folder("RST_QUIET")
M, S = f"{places.folder('RST_PIECES')}/", f"{places.folder('RST_DATA')}/tmp/research-archives/overture/"
FILES = {"argentina": S + "ar.parquet", "central-america": S + "ca.parquet", "colombia": S + "co.parquet", "switzerland": M + "road-commons-coverage/osm-reference/ch_box.parquet",
         "massachusetts": M + "maps/data/overture/segments.parquet", **{a: f"{M}road-osm-tmp/{k}_ov.parquet" for a, k in
         {"kentucky": "KY", "ohio": "OH", "new-york-city": "NYC", "quebec": "QC", "norway": "NO", "finland": "FI", "france-29-76": "FR", "japan-38": "JP"}.items()}}
WANT, CELL, NEAR, TURN = int(os.environ.get("OSM_LINES", 300)), 13, 15.0, 11  # lines; cells of 2^13 units, 76 m at the equator; metres; 11/256 of half a turn, 8 degrees
SHIFT = np.uint64(32)


def quiet():
    while QUIET.exists(): time.sleep(20)


def key7(c, dx=0, dy=0):
    r = np.rint(c * 1e7).astype(np.int64) + 2**31; return (r[:, 0] + dx).astype(np.uint64) << SHIFT | (r[:, 1] + dy).astype(np.uint64)


def key6(c, dx=0, dy=0):
    r = np.rint(c * 1e6).astype(np.int64) + 2**31; return (r[:, 0] + dx).astype(np.uint64) << SHIFT | (r[:, 1] + dy).astype(np.uint64)


def squares(c): return (np.floor(c[:, 0] * 20).astype(np.int64) + 3600) * 10000 + np.floor(c[:, 1] * 20).astype(np.int64) + 1800


def isin(sorted_keys, k):
    if not len(sorted_keys): return np.zeros(len(k), bool)
    i = np.searchsorted(sorted_keys, k); return sorted_keys[np.minimum(i, len(sorted_keys) - 1)] == k


def equal(sorted_keys, c, key):
    """Whether each vertex is among the sorted keys, one unit either way allowed for rounding on the way."""
    out = np.zeros(len(c), bool)
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1): out |= isin(sorted_keys, key(c, dx, dy))
    return out


def decimals(c):
    """The fewest decimals, 0 to 9, that write each vertex to 0.02 of the last place; 10 for more."""
    out = np.full(len(c), 10, np.int8)
    for d in range(9, -1, -1): out[(np.abs(c * 10.0**d - np.rint(c * 10.0**d)) < 0.02).all(1)] = d
    return out


def vertices():
    WORK.mkdir(parents=True, exist_ok=True)
    for area, f in FILES.items():
        if (WORK / f"{area}.sq.npy").exists(): continue
        quiet(); t = time.time(); p = pq.ParquetFile(f); col = "geometry" if "geometry" in p.schema_arrow.names else "wkb"; K, Q = [], []
        for b in p.iter_batches(batch_size=200_000, columns=[col]):
            c = shapely.get_coordinates(shapely.from_wkb(b.column(0).to_numpy(zero_copy_only=False))); K.append(np.unique(key7(c))); Q.append(np.unique(squares(c)))
        k = np.unique(np.concatenate(K)); np.save(WORK / f"{area}.k7.npy", k); del K; np.save(WORK / f"{area}.sq.npy", np.unique(np.concatenate(Q)))
        print(area, len(k), "vertices", round(time.time() - t), "s", flush=True)


def tables():
    out = {}
    for f in sorted(OUT.glob("*/*/*.parquet")):
        if f.name.startswith("._") or f.parts[-3].startswith("release"): continue
        if "geometry" in pq.read_schema(f).names: out.setdefault((f.parts[-3], f.parts[-2] + (f"@{f.stem}" if os.environ.get("OSM_AREAS") else "")), []).append(f)
    return out


def spread(c, n, rng):
    """Up to n places in c (one point for each line), taken in turns from the squares of a 20 by 20 net."""
    lo, hi = c.min(0), c.max(0); q = np.floor((c - lo) / np.maximum(hi - lo, 1e-9) * 19.999).astype(int); q = q[:, 0] * 20 + q[:, 1]
    order = rng.permutation(len(c)); q = q[order]; by = np.argsort(q, kind="stable"); turn = np.empty(len(c), int)
    start = np.r_[0, np.flatnonzero(np.diff(q[by])) + 1]; turn[by] = np.arange(len(c)) - np.repeat(start, np.diff(np.r_[start, len(c)]))
    return order[np.lexsort((rng.random(len(c)), turn))[:n]]


def one_sample(job, least=5):
    """Lines of at least 5 vertices; if a table has none (straight lines from the start of a stretch to its end), then of 2."""
    (source, table), files, sq = job; out = RUN / "sample" / f"{source}.{table}.parquet"
    if out.exists(): return source, table, -1, 0
    quiet(); pa.set_cpu_count(1); rng = np.random.default_rng(zlib.crc32(f"{source}{table}".encode())); groups = []
    for f in files:
        m = pq.ParquetFile(f).metadata; g = rng.permutation(m.num_row_groups); groups += [(i, rng.random(), f, int(a)) for i, a in enumerate(g)]
    groups.sort(key=lambda a: a[:2]); W, P, I, A = [], [], [], []; inside = total = 0; seen = {f: 0 for f in files}
    for i, (_, _, f, g) in enumerate(groups):
        if i >= max(40, len(files)) and (inside >= max(3000, 2 * WANT) or i >= 160): break
        t = pq.ParquetFile(f).read_row_group(g, columns=["geometry"], use_threads=False)["geometry"].combine_chunks(); n = len(t)
        t = t.take(pa.array(np.sort(rng.choice(n, min(n, 20000), replace=False)))) if n else t
        s = shapely.from_wkb(np.array(t.to_pylist(), dtype=object)) if n else np.empty(0, object)
        s = s[np.isin(shapely.get_type_id(s), (1, 2, 5)) & (shapely.get_num_coordinates(s) >= least)] if n else s
        if not len(s): continue
        c, w = shapely.get_coordinates(s, return_index=True); mid = c[np.searchsorted(w, np.arange(len(s))) + shapely.get_num_coordinates(s) // 2]
        k = isin(sq, squares(mid)); keep = np.unique(np.r_[rng.permutation(len(s))[:max(1500, WANT)], np.flatnonzero(k)[:max(3000, WANT)]])
        W += list(shapely.to_wkb(shapely.force_2d(s[keep]))); P.append(mid[keep]); I.append(k[keep]); A += [f.stem] * len(keep); inside += int(k.sum()); total += len(s)
    if not W: return one_sample(job, 2) if least == 5 else (source, table, 0, 0)
    P, I = np.concatenate(P), np.concatenate(I); a = spread(P, WANT, rng); b = np.flatnonzero(I); b = b[spread(P[b], WANT, rng)] if len(b) else b
    pick = np.unique(np.r_[a, b]); out.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.table({"geometry": [W[i] for i in pick], "area": [A[i] for i in pick], "wide": np.isin(pick, a), "vertex": np.isin(pick, b)}), out)
    return source, table, len(a), len(b)


def sample():
    sq = np.unique(np.concatenate([np.load(WORK / f"{a}.sq.npy") for a in FILES])); T = tables(); t = time.time()
    with ProcessPoolExecutor(3) as ex:
        for s, tb, a, b in ex.map(one_sample, [(k, v, sq) for k, v in T.items()]):
            if a >= 0: print(s, tb, a, b, round(time.time() - t), "s", flush=True)


def drawn_on_net(g):
    """Lines of 8 vertices or more that were written with 7 decimals once, also if they were moved by a step since: all their vertices are then off the net by the same part of its step.
    Measured by how well the parts agree (1 = all the same, both ways at least 0.9; by chance 2 lines in a million). Not those that agree on the net of 6 decimals too."""
    c, w = shapely.get_coordinates(g, return_index=True); n = np.bincount(w, minlength=len(g)); m = np.maximum(n, 1)
    def agree(d):
        t = 2 * np.pi * (c * 10.0**d % 1); return np.min([np.hypot(np.bincount(w, np.cos(t[:, i]), len(g)), np.bincount(w, np.sin(t[:, i]), len(g))) / m for i in (0, 1)], 0)
    return (n >= 8) & (agree(7) >= 0.9) & (agree(6) < 0.9), n, int(on_net(c).sum())


def one_net(job):
    (source, table), files = job; done = WORK / os.environ.get("OSM_RUN", "net") / f"{source}.{table}.json"
    if done.exists(): return json.loads(done.read_text())
    pa.set_cpu_count(1); W, L, I, A = [], [], [], []; r = dict(source=source, table=table, lines=0, long_lines=0, vertices=0, on_net=0, km=0.0)
    for f in files:
        p = pq.ParquetFile(f); more = [a for a in ("length_m", "source_record_id") if a in p.schema_arrow.names]
        for b in p.iter_batches(batch_size=50_000, columns=["geometry", *more], use_threads=False):
            quiet(); g = shapely.from_wkb(np.array(b["geometry"].to_pylist(), dtype=object)); k = np.isin(shapely.get_type_id(g), (1, 5))
            if not k.any(): continue
            g = g[k]; m = np.array(b["length_m"].to_pylist(), float)[k] if "length_m" in more else np.zeros(len(g)); i = np.array(b["source_record_id"].to_pylist(), dtype=object)[k] if "source_record_id" in more else np.full(len(g), "")
            hit, n, on = drawn_on_net(g); r["lines"] += len(g); r["long_lines"] += int((n >= 8).sum()); r["vertices"] += int(n.sum()); r["on_net"] += on; r["km"] += float(np.nansum(m)) / 1000
            if len(W) < 200_000: W += list(shapely.to_wkb(shapely.force_2d(g[hit]))); L += m[hit].tolist(); I += [str(a) for a in i[hit]]; A += [f.stem] * int(hit.sum())
            else: L += m[hit].tolist()
    r.update(net_lines=len(L), net_km=float(np.nansum(L)) / 1000); out = WORK / os.environ.get("OSM_RUN", "net") / "sample" / f"{source}.{table}.parquet"; out.parent.mkdir(parents=True, exist_ok=True)
    if W and r["net_lines"] < 0.9 * r["long_lines"]: pq.write_table(pa.table({"geometry": W, "area": A, "id": I, "km": [a / 1000 for a in L[:len(W)]], "wide": [True] * len(W), "vertex": [True] * len(W)}), out)
    done.write_text(json.dumps(r)); return r


def net():
    t = time.time(); RUN.mkdir(exist_ok=True)
    with ProcessPoolExecutor(3) as ex: R = list(ex.map(one_net, tables().items()))
    with open(RUN / "net.csv", "w", newline="") as o: w = csv.DictWriter(o, R[0]); w.writeheader(); w.writerows(R)
    print(len(R), "tables", sum(r["lines"] for r in R), "lines", round(time.time() - t), "s")


@njit(cache=True)
def around(c, off, cell):
    """The cells that the lines pass or touch, and those beside them."""
    out = []
    for k in range(len(off) - 1):
        for i in range(off[k], off[k + 1] - 1):
            x0, y0 = geo.merc(c[i, 0], c[i, 1]); x1, y1 = geo.merc(c[i + 1, 0], c[i + 1, 1]); m = int(max(abs(x1 - x0), abs(y1 - y0)) / 2 ** (cell - 1)) + 1; last = -1
            for q in range(m + 1):
                u, v = int(x0 + (x1 - x0) * q / m) >> cell, int(y0 + (y1 - y0) * q / m) >> cell
                if u * 2**32 + v == last: continue
                last = u * 2**32 + v
                for a in (-1, 0, 1):
                    for b in (-1, 0, 1): out.append((u + a) * 2**32 + v + b)
    return np.unique(np.array(out, np.int64))


@njit(cache=True)
def wanted(X, Y, cells, coarse, cell):
    """The points in the cells: first a look in a coarse net of 4096 by 4096."""
    out = np.zeros(len(X), np.bool_); n = len(cells)
    for i in range(len(X)):
        if not coarse[X[i] >> 20, Y[i] >> 20]: continue
        k = (np.int64(X[i]) >> cell) * 2**32 + (np.int64(Y[i]) >> cell); j = np.searchsorted(cells, k); out[i] = j < n and cells[j] == k
    return out


def one_points(f):
    out = RUN / "near" / f.name
    if out.exists(): return 0
    quiet(); pa.set_cpu_count(1); cells = np.load(RUN / "cells.npy", mmap_mode="r"); coarse = np.load(RUN / "coarse.npy"); got = []; p = pq.ParquetFile(f)
    for g in range(p.num_row_groups):
        a, b = (p.metadata.row_group(g).column(p.schema_arrow.names.index(n)).statistics for n in ("x", "y"))
        if a and b and not coarse[a.min >> 20:(a.max >> 20) + 1, b.min >> 20:(b.max >> 20) + 1].any(): continue
        t = p.read_row_group(g, columns=["x", "y", "turn"], use_threads=False); x, y = t["x"].to_numpy(), t["y"].to_numpy(); k = wanted(x, y, np.asarray(cells), coarse, CELL)
        if k.any(): got.append(t.filter(pa.array(k)))
    if not got: return 0
    out.parent.mkdir(parents=True, exist_ok=True); t = pa.concat_tables(got); pq.write_table(t, out); return len(t)


def points():
    t = time.time(); C = []
    for f in sorted((RUN / "sample").glob("[!.]*.parquet")):
        g = shapely.from_wkb(np.array(pq.read_table(f)["geometry"].to_pylist(), dtype=object)); g = shapely.get_parts(g); _, c, (off,) = shapely.to_ragged_array(g[shapely.get_type_id(g) == 1])
        C.append(around(c, off.astype(np.int64), CELL))
    C = np.unique(np.concatenate(C)); np.save(RUN / "cells.npy", C); z = np.zeros((4096, 4096), bool); z[(C >> 32) >> (20 - CELL), (C & (2**32 - 1)) >> (20 - CELL)] = True; np.save(RUN / "coarse.npy", z)
    print(len(C), "cells", round(time.time() - t), "s", flush=True)
    with ProcessPoolExecutor(3) as ex:
        for i, n in enumerate(ex.map(one_points, sorted(POINTS.glob("[!.]*.parquet")))): print(i, n, round(time.time() - t), "s", flush=True) if i % 16 == 0 else None


@njit(cache=True)
def beside(c, off, X, Y, D, cells, first, near, tol, cell):
    """For each line, the points within `near` metres that run the same way: how many, how many closer than 3 cm, how many closer than 10 cm; and for each point the distance, the line, and the way to the line in metres east and north."""
    n = len(off) - 1; out = np.zeros((n, 3), np.int64); dist = []; of = []; ex = []; ny = []; mx = np.empty(len(c)); my = np.empty(len(c))
    for i in range(len(c)): mx[i], my[i] = geo.merc(c[i, 0], c[i, 1])
    for k in range(n):
        done = set()
        for i in range(off[k], off[k + 1] - 1):
            x0, y0, x1, y1 = mx[i], my[i], mx[i + 1], my[i + 1]; f = geo.metres((y0 + y1) / 2); L2 = (x1 - x0) ** 2 + (y1 - y0) ** 2
            if L2 == 0: continue
            way = int(geo.turn(x1 - x0, y1 - y0)); r = near / f
            for u in range(int(min(x0, x1) - r) >> cell, (int(max(x0, x1) + r) >> cell) + 1):
                for v in range(int(min(y0, y1) - r) >> cell, (int(max(y0, y1) + r) >> cell) + 1):
                    key = u * 2**32 + v; j = np.searchsorted(cells, key)
                    if j >= len(cells) or cells[j] != key: continue
                    for q in range(first[j], first[j + 1]):
                        t = ((X[q] - x0) * (x1 - x0) + (Y[q] - y0) * (y1 - y0)) / L2
                        if t < 0 or t > 1 or q in done: continue
                        d = abs((X[q] + 0.5 - x0) * (y1 - y0) - (Y[q] + 0.5 - y0) * (x1 - x0)) / np.sqrt(L2) * f; e = abs(int(D[q]) - way)
                        if d > near or min(e, 256 - e) > tol: continue
                        # only the closest piece of the line counts for a point
                        best = 1e9; bx = by = 0.0
                        for h in range(off[k], off[k + 1] - 1):
                            a0, b0, a1, b1 = mx[h], my[h], mx[h + 1], my[h + 1]; l2 = (a1 - a0) ** 2 + (b1 - b0) ** 2
                            if l2 == 0: continue
                            w = min(1.0, max(0.0, ((X[q] + 0.5 - a0) * (a1 - a0) + (Y[q] + 0.5 - b0) * (b1 - b0)) / l2)); dx, dy = (a0 + w * (a1 - a0) - X[q] - 0.5) * f, (Y[q] + 0.5 - b0 - w * (b1 - b0)) * f
                            if np.hypot(dx, dy) < best: best, bx, by = np.hypot(dx, dy), dx, dy
                        done.add(q); out[k, 0] += 1; out[k, 1] += best <= 0.03; out[k, 2] += best <= 0.10; dist.append(best); of.append(k); ex.append(bx); ny.append(by)
    return out, np.array(dist, np.float64), np.array(of, np.int64), np.array(ex, np.float64), np.array(ny, np.float64)


def near_points():
    t = pa.concat_tables([pq.read_table(f) for f in sorted((RUN / "near").glob("[!.]*.parquet"))]).combine_chunks()
    x, y, d = (t[a].to_numpy() for a in ("x", "y", "turn")); k = (x.astype(np.int64) >> CELL) * 2**32 + (y.astype(np.int64) >> CELL); o = np.argsort(k, kind="stable"); k = k[o]
    cells, first = np.unique(k, return_index=True); return x[o].astype(np.float64), y[o].astype(np.float64), d[o], cells, np.r_[first, len(k)].astype(np.int64)


def by_points(g, near):
    c, w = shapely.get_coordinates(g, return_index=True); parts, of = shapely.get_parts(g, return_index=True); _, c, (off,) = shapely.to_ragged_array(parts)
    n, dist, k, dx, dy = beside(c, off.astype(np.int64), *near, NEAR, TURN, CELL); out = np.zeros((len(g), 3), np.int64); np.add.at(out, of, n); return out, dist, of[k], dx, dy


def shifted(k, d, dx, dy, n):
    """A copy that went through another datum lies beside the original by the same step everywhere. For each line with 6 points or more and a bend: the step (east, north) that fits its points best, and what is left, in metres."""
    out = np.full((n, 3), np.nan)
    for a in np.flatnonzero(np.bincount(k, minlength=n) >= 6):
        i = np.flatnonzero((k == a) & (d > 0.001)); u = np.stack([dx[i], dy[i]], 1) / d[i, None]
        if len(i) < 6 or np.linalg.svd(u, compute_uv=False)[-1] < 0.3 * np.sqrt(len(i)): continue
        s, *_ = np.linalg.lstsq(u, d[i], rcond=None); left = np.abs(u @ s - d[i]); j = left <= np.quantile(left, 0.7); s, *_ = np.linalg.lstsq(u[j], d[i][j], rcond=None); out[a] = *s, np.median(np.abs(u @ s - d[i]))
    return out


def on_net(c): return (np.abs(c * 1e7 - np.rint(c * 1e7)) < 0.1).all(1)


def moved(g, step):
    """The lines without a step (east, north) in metres."""
    return shapely.transform(g, lambda c: c - np.c_[step[0] / (111320 * np.cos(np.radians(c[:, 1]))), np.full(len(c), step[1] / 110900)])


def common_step(every):
    """The step that most lines with a fit share, to 5 cm, and how many share it: (east, north), lines. None if fewer than 5 do."""
    f = every[(every[:, 2] <= 0.02) & (np.hypot(every[:, 0], every[:, 1]) < 5)][:4000, :2]
    if len(f) < 5: return None, 0
    n = (np.hypot(*(f[:, None] - f[None]).transpose(2, 0, 1)) < 0.05).sum(1); at = f[np.hypot(*(f - f[n.argmax()]).T) < 0.05]
    return (np.median(at, 0), len(at)) if len(at) >= 5 else (None, 0)


def pct(a, b): return "" if not b else round(100 * a / b, 2)


def row_points(g, near, hits=None):
    """One line for each table with the points: a line of the sample counts if at least 3 points lie beside it."""
    n, dist, line, dx, dy = by_points(g, near); k = n[:, 0] >= 3; s = every = shifted(line, dist, dx, dy, len(g)); s = s[~np.isnan(s[:, 0])]; f = s[(s[:, 2] <= 0.03) & (np.hypot(s[:, 0], s[:, 1]) > 0.1)]
    r = {"point_lines": int(k.sum()), "points": int(n[:, 0].sum()), "points_3cm_pct": pct(n[:, 1].sum(), n[:, 0].sum()), "points_10cm_pct": pct(n[:, 2].sum(), n[:, 0].sum()),
            "point_lines_3cm_pct": pct((n[k, 1] * 2 > n[k, 0]).sum(), k.sum()), "point_lines_10cm_pct": pct((n[k, 2] * 2 > n[k, 0]).sum(), k.sum()), "median_m": round(float(np.median(dist)), 2) if len(dist) else "", "shift_lines": len(s), "shift_pct": pct(len(f), len(s)), "shift_m": " ".join(f"{v:.2f}" for v in np.median(f[:, :2], 0)) if len(f) else ""}
    # the same step for many lines is a change of datum: take it off and look again
    step, same = common_step(every); r.update(step_m="", step_lines=same, stepped_lines_3cm_pct="", stepped_lines_10cm_pct="", stepped_cm="", stepped_rounded_6_cm="", stepped_on_net_pct="")
    if step is not None:
        G = moved(g, step); q, qd, ql, *_ = by_points(G, near); j = q[:, 0] >= 3; y = j & (q[:, 2] * 2 > q[:, 0]); r["step_m"] = f"{step[0]:.2f} {step[1]:.2f}"
        r["stepped_lines_3cm_pct"], r["stepped_lines_10cm_pct"] = pct((q[j, 1] * 2 > q[j, 0]).sum(), j.sum()), pct(y.sum(), j.sum())
        if y.any(): c = shapely.get_coordinates(G[y]); r["stepped_on_net_pct"] = pct(on_net(c).sum(), len(c)); r["stepped_cm"], r["stepped_rounded_6_cm"] = (round(100 * float(np.median(a)), 1) for a in (qd[y[ql]], by_points(shapely.transform(G[y], lambda c: np.round(c, 6)), near)[1]))
    # the matching lines once more, rounded to 6 decimals as the Census Bureau's TIGER has them: if they then fit better, OpenStreetMap has the rounded ones, not the publisher
    m = k & (n[:, 2] * 2 > n[:, 0]); r["match_cm"] = r["match_rounded_6_cm"] = ""
    if m.any(): r["match_cm"], r["match_rounded_6_cm"] = (round(100 * float(np.median(a)), 1) for a in (dist[m[line]], by_points(shapely.transform(g[m], lambda c: np.round(c, 6)), near)[1]))
    # vertices of the lines that match: how many lie on the net of 7 decimals (within a tenth of its step both ways; 4% by chance)
    if hits is not None:
        for i in np.flatnonzero(m | (every[:, 2] <= 0.03)): hits.append((int(i), *(int(v) for v in n[i]), *(float(v) for v in every[i]), g[i].wkb))
    hit = g[m]; c = shapely.get_coordinates(hit) if len(hit) else np.empty((0, 2)); r["on_net_pct"] = pct(on_net(c).sum(), len(c)); return r


def row_vertices(g, e7, e6):
    c, w = shapely.get_coordinates(g, return_index=True); d = decimals(c); n = np.bincount(w, minlength=len(g)); share = lambda e: np.bincount(w, e, len(g)) / n
    return {"vertex_lines": len(g), "vertices": len(c), "vertices_7_pct": pct(e7.sum(), len(c)), "vertices_6_pct": pct(e6.sum(), len(c)), "lines_7_pct": pct((share(e7) > 0.5).sum(), len(g)), "lines_6_pct": pct((share(e6) > 0.5).sum(), len(g)),
            "seven_decimals_equal_pct": pct((d[e7] <= 7).sum(), e7.sum()), "seven_decimals_other_pct": pct((d[~e6] <= 7).sum(), (~e6).sum()), "on_net_equal_pct": pct(on_net(c[e7]).sum(), e7.sum()), "on_net_other_pct": pct(on_net(c[~e6]).sum(), (~e6).sum())}


def coarser(k7):
    x = (k7 >> SHIFT).astype(np.int64) - 2**31; y = (k7 & np.uint64(2**32 - 1)).astype(np.int64) - 2**31
    return np.unique((np.rint(x / 10).astype(np.int64) + 2**31).astype(np.uint64) << SHIFT | (np.rint(y / 10).astype(np.int64) + 2**31).astype(np.uint64))


def test():
    T = []
    for f in sorted((RUN / "sample").glob("[!.]*.parquet")):
        t = pq.read_table(f); g = shapely.from_wkb(np.array(t["geometry"].to_pylist(), dtype=object)); wide, vert = (t[a].to_numpy(zero_copy_only=False) for a in ("wide", "vertex"))
        g = np.array([a if a.geom_type != "GeometryCollection" else shapely.multilinestrings([b for b in a.geoms if b.geom_type == "LineString"]) for a in g], dtype=object); source, table, _ = f.name.rsplit(".", 2)
        T.append((source, table, g, wide, vert, np.array(t["area"].to_pylist()), shapely.get_coordinates(g[vert]) if vert.any() else np.empty((0, 2)), []))
    E = [np.zeros((2, len(t[6])), bool) for t in T]
    for a in FILES:
        quiet(); sq = np.load(WORK / f"{a}.sq.npy"); hit = [i for i, t in enumerate(T) if isin(sq, squares(t[6])).any()]
        if not hit: continue
        k7 = np.load(WORK / f"{a}.k7.npy"); k6 = coarser(k7); print(a, len(k7), "vertices", len(hit), "tables", flush=True)
        for i in hit: E[i][0] |= equal(k7, T[i][6], key7); E[i][1] |= equal(k6, T[i][6], key6); T[i][7].append(a)
    del k7, k6; near = near_points(); print(len(near[0]), "points near the lines", flush=True); R, H = [], []
    for (source, table, g, wide, vert, area, _, places), e in zip(T, E):
        d = decimals(shapely.get_coordinates(g[wide]))
        r = {"source": source, "table": table, "lines": int(wide.sum()), "areas": len(set(area[wide])), **row_points(g[wide], near, new := []), "decimals_6_or_less_pct": pct((d <= 6).sum(), len(d)), "decimals_7_pct": pct((d == 7).sum(), len(d)), "vertex_areas": " ".join(places)}; H += [(source, table, *h) for h in new]
        r.update(row_vertices(g[vert], *e) if vert.any() else dict.fromkeys(["vertex_lines", "vertices", "vertices_7_pct", "vertices_6_pct", "lines_7_pct", "lines_6_pct", "seven_decimals_equal_pct", "seven_decimals_other_pct", "on_net_equal_pct", "on_net_other_pct"], "")); R.append(r)
    with open(RUN / "test.csv", "w", newline="") as o: w = csv.DictWriter(o, R[0]); w.writeheader(); w.writerows(R)
    pq.write_table(pa.table({a: list(v) for a, v in zip(("source", "table", "line", "points", "points_3cm", "points_10cm", "step_east", "step_north", "left", "geometry"), zip(*H))}), RUN / "hits.parquet"); print(len(R), "tables")


if __name__ == "__main__":
    for a in sys.argv[1:]: {"vertices": vertices, "sample": sample, "points": points, "net": net, "test": test}[a]()
