"""Step 1b of the map of single roads: where lines of several tables run along one road, some meters apart, one of them is drawn. Used by shapes.py.

Nothing is merged, moved or left out: all lines stay in the tiles with all they say, and a tap finds all of them. A line only gets `z`, the letters of the switch (KINDS) for which it is not drawn, because another one is.
Which one is drawn, asked for each kind of data by itself: the line of a table that has a real value there; then one with a value that does not count; then a bare one. Of two that are equal in this, the one of the table with more km in the place, so that
long stretches of road come from one hand and join.

A line is beside another within 10 m (20 m for motorways) and 30 degrees: in the Netherlands 80% of the lines of the topographic map have the road register within 5 m, 81% within 12 and 83% within 30, so what is farther off is another road.
Where only a part runs beside another, the line is cut there, but not into pieces shorter than 60 m.
"""
import os, pathlib, sys
import numpy as np, pyarrow as pa, shapely

kept, sys.path[:] = sys.path[:], [p for p in sys.path if not (pathlib.Path(p) / "coverage.py").exists()]  # numba asks for the package of that name, and areas/coverage.py is another thing
from numba import njit, get_num_threads, prange, set_num_threads  # noqa: E402

sys.path[:] = kept
sys.path[:0] = [str(pathlib.Path(__file__).resolve().parent.parent / "coverage_map")]
import geo  # noqa: E402

KINDS = "lvtsnwum"  # as in streets.js; u any of them, m the name
BESIDE, WIDE, ANGLE, STEP, SHORTEST = 10.0, 20.0, 43, 20.0, 60.0  # meters; 256 is half a turn


def order(rank, sure, given):
    """For each line and kind how far behind it stands: 0 real, 1 filled in, 2 nothing, and then the rank of its table. sure, given: the KINDS that a line has a real value for, and any, as bits."""
    k = np.arange(len(KINDS)); r, s = (np.asarray(x)[:, None] >> k & 1 for x in (sure, given)); return ((2 - np.maximum(2 * r, s)) * 100_000 + np.asarray(rank)[:, None]).astype(np.int32)


@njit(cache=True)
def apart(x, y, u, x0, y0, x1, y1):
    """Meters from a point to a piece."""
    dx, dy = x1 - x0, y1 - y0; q = dx * dx + dy * dy; f = min(1.0, max(0.0, ((x - x0) * dx + (y - y0) * dy) / q)) if q > 0 else 0.0
    return np.hypot(x - x0 - f * dx, y - y0 - f * dy) * u


@njit(cache=True, parallel=True)
def beaten(X, Y, D, line, P, of, table, behind, reach):
    """For each point the kinds, as bits, for which a line of another table beside it is drawn. line, of: the line of a point and of a piece; reach: meters for each point."""
    out = np.zeros(len(X), np.uint8)
    if not len(P) or not len(X): return out
    shift, cell, who, slot = geo.grid(Y, P, WIDE); K = behind.shape[1]
    for j in prange(len(X)):
        x, y, me, lost = float(X[j]), float(Y[j]), line[j], 0; u = geo.metres(y); cx, cy = np.int64(X[j]) >> shift, np.int64(Y[j]) >> shift
        for ay in range(max(0, cy - 1), cy + 2):
            for ax in range(max(0, cx - 1), cx + 2):
                i = geo.first(cell, slot, ax, ay); c = cell[i] if i >= 0 else np.uint64(0)
                for i in range(i, len(cell) if i >= 0 else i):
                    if cell[i] != c: break
                    p = who[i]; q = of[p]
                    if table[q] == table[me]: continue
                    bits = 0
                    for k in range(K):
                        if behind[q, k] < behind[me, k]: bits |= 1 << k
                    if not bits & ~lost: continue
                    x0, y0, x1, y1 = float(P[p, 0]), float(P[p, 1]), float(P[p, 2]), float(P[p, 3])
                    if apart(x, y, u, x0, y0, x1, y1) <= reach[j] and geo.away(x, y, D[j], u, x0, y0, x1, y1, ANGLE) <= reach[j]: lost |= bits
        out[j] = lost
    return out


@njit(cache=True)
def runs(mask, line, far):
    """Where the answer changes along a line: (line, meters from its start at which a run ends, answer), without runs shorter than SHORTEST. far: meters that a point stands for."""
    L, E, M = np.empty(len(mask), np.int32), np.empty(len(mask), np.float64), np.empty(len(mask), np.uint8); m = 0; j = 0
    while j < len(mask):
        k = line[j]; first = m; start = 0.0; at = 0.0
        while j < len(mask) and line[j] == k:
            i = j; begin = at
            while j < len(mask) and line[j] == k and mask[j] == mask[i]: at += far[j]; j += 1
            if m > first and M[m - 1] == mask[i] or m > first and at - begin < SHORTEST: E[m - 1] = at  # too short: it goes with the run before
            elif m > first and E[m - 1] - (E[m - 2] if m - 1 > first else 0.0) < SHORTEST: E[m - 1] = at; M[m - 1] = mask[i]  # the first one was too short
            else: L[m], E[m], M[m] = k, at, mask[i]; m += 1
    return L[:m], E[:m], M[:m]


@njit(cache=True)
def cut(c, off, L, E):
    """The lines in pieces, by the runs of runs(): coordinates, where each piece begins."""
    size = 0
    for r in range(len(L)): size += off[L[r] + 1] - off[L[r]] + 2 if r == 0 or L[r] != L[r - 1] else 2
    out, start = np.empty((size, 2)), np.zeros(len(L) + 1, np.int64); n = 0; r = 0
    while r < len(L):
        k = L[r]; i = off[k]; end = off[k + 1]; s = 0.0; x, y = geo.merc(c[i, 0], c[i, 1]); out[n] = c[i]; n += 1; i += 1
        while i < end:
            X, Y = geo.merc(c[i, 0], c[i, 1]); d = np.hypot(X - x, Y - y) * geo.metres((Y + y) / 2); t0 = s
            while r + 1 < len(L) and L[r + 1] == k and E[r] < t0 + d:
                f = max(0.0, (E[r] - t0) / d); out[n] = c[i - 1] + f * (c[i] - c[i - 1]); r += 1; start[r] = n + 1; out[n + 1] = out[n]; n += 2
            out[n] = c[i]; n += 1; s += d; x, y = X, Y; i += 1
        while r + 1 < len(L) and L[r + 1] == k: r += 1; start[r] = n; out[n] = c[end - 1]; out[n + 1] = c[end - 1]; n += 2  # only by rounding
        r += 1; start[r] = n
    return out[:n], start


def ragged(lines): c, i = shapely.get_coordinates(lines, return_index=True); return c, np.r_[0, np.cumsum(np.bincount(i, minlength=len(lines)))].astype(np.int64)


def pieces_of(c, off):
    """The straight pieces, and the place of the line of each."""
    P, of = [], []
    for a in range(0, len(off) - 1, 60_000):  # geo.pieces carries a number of 16 bits
        b = min(a + 60_000, len(off) - 1); p, t = geo.pieces(c, off[a:b + 1], np.arange(b - a).astype(np.uint16), 1000.0); P.append(p); of.append((t.astype(np.int64) + a).astype(np.int32))
    return (np.vstack(P), np.concatenate(of)) if P else (np.empty((0, 4), np.uint32), np.empty(0, np.int32))


def hidden(lines, first, P, of, table, behind, wide):
    """What of the lines is not drawn: (number of the line, letters, piece of it). lines: a part of all lines, single and with at least two points, beginning with the number `first`; P, of: the pieces around them and the number of the line
    of each; table, behind, wide: of every line there is."""
    c, off = ragged(lines); X, Y, D, far, k, _ = geo.walk(c, off, STEP, 10.0); mine = k.astype(np.int64) + first
    got = beaten(X, Y, D, mine, P, of, table, behind, np.where(wide[mine], WIDE, BESIDE)); L, E, M = runs(got, k, far)
    lost, one = np.setdiff1d(np.arange(len(lines)), L), np.bincount(L, minlength=len(lines))[L] == 1; letters = np.array(["".join(k for i, k in enumerate(KINDS) if m >> i & 1) for m in range(256)], object)
    i, z, g = [L[one], lost], [letters[M[one]], np.full(len(lost), "", object)], [lines[L[one]], lines[lost]]  # lost: lines of no length
    if not one.all():
        xy, start = cut(c, off, L[~one], E[~one]); i.append(L[~one]); z.append(letters[M[~one]]); g.append(shapely.linestrings(xy, indices=np.repeat(np.arange(len(start) - 1), np.diff(start))))
    return np.concatenate(i) + first, np.concatenate(z), np.concatenate(g)


BATCH = 200_000
CELL, AROUND = 0.05, 0.001  # degrees: the lines around those of a batch are found by such cells; AROUND is more than WIDE up to 80 degrees north


def mark(con):
    """From the table `every` (id, table_no, rank, sure, given, wide, shape: a line or several) makes the table `marked` (id, z, shape), in which a line can stand several times with parts of it."""
    set_num_threads(min(int(os.environ.get("STREET_THREADS", 4)), get_num_threads())); con.execute("create or replace temp table marked (id bigint, z varchar, shape geometry)")
    if con.execute("select count(distinct table_no) from every").fetchone()[0] < 2: con.execute("insert into marked select id, null, shape from every"); return
    con.execute("""create or replace temp table single as select row_number() over (order by spot) - 1 as n, id, part, x0, y0, x1, y1 from (select id, part, ST_XMin(part) as x0, ST_YMin(part) as y0, ST_XMax(part) as x1, ST_YMax(part) as y1, ST_Hilbert(x0, y0, {min_x: -180.0, min_y: -90.0, max_x: 180.0, max_y: 90.0}::box_2d) as spot
        from (select id, unnest(ST_Dump(shape)).geom as part from every)) order by n""")
    con.execute(f"""create or replace temp table cells as select n, x + 10000 * y as cell from (select n, y, unnest(range(floor((x0 - {AROUND}) / {CELL})::int, floor((x1 + {AROUND}) / {CELL})::int + 1)) as x
        from (select n, x0, x1, unnest(range(floor((y0 - {AROUND}) / {CELL})::int, floor((y1 + {AROUND}) / {CELL})::int + 1)) as y from single))""")
    bits = lambda f: " + ".join(f"contains({f}, '{k}')::int * {1 << i}" for i, k in enumerate(KINDS))
    m = con.execute(f"select id, table_no, rank, {bits('sure')} as sure, {bits('given')} as given, wide from single join every using (id) order by n").fetchnumpy(); ids, table, wide = (np.asarray(m[k]) for k in ("id", "table_no", "wide")); behind = order(m["rank"], m["sure"], m["given"]); del m
    for a in range(0, len(ids), BATCH):
        n, g = zip(*con.execute("select n, ST_AsWKB(part) from single where n in (select n from cells where cell in (select cell from cells where n >= ? and n < ?)) order by n", [a, a + BATCH]).fetchall())
        n, lines = np.array(n), shapely.from_wkb([bytes(x) for x in g]); del g; P, of = pieces_of(*ragged(lines)); i, z, g = hidden(lines[(n >= a) & (n < a + BATCH)], a, P, n[of], table, behind, wide)
        con.register("part", pa.table({"id": ids[i], "z": pa.array([x or None for x in z], pa.string()), "g": pa.array(shapely.to_wkb(g), pa.binary())}))
        con.execute("insert into marked select id, z, ST_GeomFromWKB(g) from part")
    here, there = (con.execute(f"select count(distinct id) from {t}").fetchone()[0] for t in ("marked", "every"))
    if here != there: raise SystemExit(f"{there - here} lines of {there} got lost")  # DuckDB has lost rows before: tests/test_repacked.py
    con.execute("drop table single; drop table cells"); con.execute("create or replace temp table marked as select id, z, case when count(*) = 1 then any_value(shape) else ST_Collect(list(shape)) end as shape from marked group by id, z")
