"""Makes the finished tiles of a place lighter without losing a road or a value: pieces of a road that say exactly the same are joined, end to start.

uv run --no-project --with pmtiles,duckdb,pyyaml,numpy,numba,shapely,pyarrow python street_map/lighter.py <file.pmtiles>...    in place; a file that is light already stays as it is

A part of pack.py. All of France took half a minute and went from 1,069 to 863 MB, its heaviest tile from 857 to 653 KB (2026-12-25).

Agencies cut their roads into short pieces, and each piece carries all of its values, so in the heaviest tiles (zoom 11 over cities) the values weigh far more than the shapes. Two pieces become one line where
- every value is the same, also the name, the source and the letters that say from where a line is drawn, and
- one of them ends at the very point where the other starts, and no third piece with these values starts or ends there. So a line keeps its direction, and at a fork nothing is guessed.
Nothing else changes, except at the zooms of COARSE: there a line also leaves out points that lie less than that many units beside it (a tile has 4,096 units, so 8 are one pixel of a normal screen). The last zoom is
never made coarser: its shapes are the ones that a tap and a close look use.
"""
import concurrent.futures, gzip, os, pathlib, sys, time

sys.path[:] = [p for p in sys.path if not (pathlib.Path(p or ".") / "coverage/build.py").exists()]  # numba asks for a package named coverage, and must not find our folder
import numba, numpy as np
from pmtiles.reader import MmapSource, Reader, all_tiles
from pmtiles.tile import zxy_to_tileid
from pmtiles.writer import Writer

COARSE = {11: 8}


@numba.njit(cache=True, nogil=True)
def read(b, i):
    x, by = 0, 0
    while True:
        v = int(b[i]); i += 1; x |= (v & 127) << by; by += 7
        if v < 128: return x, i


@numba.njit(cache=True, nogil=True)
def put(out, i, x):
    while x > 127: out[i] = (x & 127) | 128; i += 1; x >>= 7
    out[i] = x; return i + 1


@numba.njit(cache=True, nogil=True)
def skip(b, i, kind):
    if kind == 0: return read(b, i)[1]
    if kind == 1: return i + 8
    if kind == 5: return i + 4
    n, i = read(b, i); return i + n


@numba.njit(cache=True, nogil=True)
def zig(x): return (x << 1) ^ (x >> 63)


@numba.njit(cache=True, nogil=True)
def size(x):
    n = 1
    while x > 127: x >>= 7; n += 1
    return n


@numba.njit(cache=True, nogil=True)
def keep_points(px, py, a, b, much, keep):
    """Marks which points of a..b (both included) stay, so that none left out is more than `much` beside the line."""
    keep[a] = keep[b] = True; stack = [(a, b)]
    while stack:
        s, e = stack.pop()
        if e - s < 2: continue
        x, y, dx, dy = float(px[s]), float(py[s]), float(px[e] - px[s]), float(py[e] - py[s]); l = dx * dx + dy * dy; far, at = -1.0, s
        for i in range(s + 1, e):
            t = 0.0 if l == 0 else min(1.0, max(0.0, ((px[i] - x) * dx + (py[i] - y) * dy) / l)); d = (px[i] - x - t * dx) ** 2 + (py[i] - y - t * dy) ** 2
            if d > far: far, at = d, i
        if far > much * much: keep[at] = True; stack.append((s, at)); stack.append((at, e))


@numba.njit(cache=True, nogil=True)
def layer(b, i0, i1, much, out, o):
    """One layer, b[i0:i1], written to out from o on. Returns where it ends, and how many lines went in and came out."""
    n = points = 0; i = i0
    while i < i1:  # how much there is
        head, i = read(b, i)
        if head >> 3 == 2: n += 1
        i = skip(b, i, head & 7)
    rows = np.zeros((7, n), np.int64); tag, tags, shape, shapes, kind, start, end = rows[0], rows[1], rows[2], rows[3], rows[4], rows[5], rows[6]; k = 0; i = i0; much_px = i1 - i0
    px, py = np.empty(much_px, np.int32), np.empty(much_px, np.int32); first, last, of = np.empty(much_px, np.int64), np.empty(much_px, np.int64), np.empty(much_px, np.int64); parts = 0
    while i < i1:
        head, i = read(b, i)
        if head >> 3 != 2: i = skip(b, i, head & 7); continue
        l, i = read(b, i); e = i + l; start[k], end[k] = i, e
        while i < e:
            h, i = read(b, i)
            if h >> 3 == 2: l, i = read(b, i); tag[k], tags[k] = i, l; i += l
            elif h >> 3 == 4: l, i = read(b, i); shape[k], shapes[k] = i, l; i += l
            elif h >> 3 == 3: kind[k], i = read(b, i)
            else: i = skip(b, i, h & 7)
        if kind[k] == 2:
            j, stop, x, y = shape[k], shape[k] + shapes[k], 0, 0
            while j < stop:
                c, j = read(b, j)
                for _ in range(c >> 3):
                    dx, j = read(b, j); dy, j = read(b, j); x += (dx >> 1) ^ -(dx & 1); y += (dy >> 1) ^ -(dy & 1)
                    if c & 7 == 1: first[parts], of[parts] = points, k; parts += 1
                    px[points], py[points] = x, y; points += 1; last[parts - 1] = points - 1
        k += 1
    # the lines with the same values, as a number: their bytes are compared, not only a hash of them
    look = np.zeros(max(2 * parts, 16) * 2, np.int64) - 1; same = np.empty(parts, np.int64)
    for p in range(parts):
        f = of[p]; h = 1469598103934665603
        for j in range(tag[f], tag[f] + tags[f]): h = ((h ^ b[j]) * 1099511628211) & 0x7fffffffffffffff
        s = h % len(look)
        while True:
            q = look[s]
            if q < 0: look[s] = p; same[p] = p; break
            g = of[q]
            if tags[g] == tags[f]:
                equal = True
                for j in range(tags[f]):
                    if b[tag[g] + j] != b[tag[f] + j]: equal = False; break
                if equal: same[p] = q; break
            s = (s + 1) % len(look)
    # at each place where such lines start or end: how many do, and which
    m = max(4 * parts, 16) * 2; who = np.zeros(m, np.int64) - 1; ats = np.zeros((6, m), np.int64); atx, aty, starts, ends, one_start, one_end = ats[0], ats[1], ats[2], ats[3], ats[4], ats[5]; after = np.zeros(parts, np.int64) - 1; before = np.zeros(parts, np.int64) - 1; slot = np.empty(parts, np.int64)
    for p in range(parts):
        for which in range(2):
            v = first[p] if which == 0 else last[p]; x, y = int(px[v]), int(py[v]); s = ((same[p] * 1000003 ^ (x + 8192)) * 1000003 ^ (y + 8192)) * 11400714819323 & 0x7fffffffffffffff; s = (s >> 20) % m
            while who[s] >= 0 and not (who[s] == same[p] and atx[s] == x and aty[s] == y): s = (s + 1) % m
            who[s], atx[s], aty[s] = same[p], x, y
            if which == 0: starts[s] += 1; one_start[s] = p
            else: ends[s] += 1; one_end[s] = p; slot[p] = s
    for p in range(parts):
        s = slot[p]
        if starts[s] == 1 and ends[s] == 1 and one_start[s] != p: after[p] = one_start[s]; before[one_start[s]] = p
    done = np.zeros(parts, np.bool_); cx, cy = np.empty(points + 1, np.int32), np.empty(points + 1, np.int32); geo = np.empty(2 * (i1 - i0) + 64, np.uint8); p = 0; came = 0; i = i0
    while i < i1:
        at = i; head, i = read(b, i)
        if head >> 3 != 2: i = skip(b, i, head & 7); out[o:o + i - at] = b[at:i]; o += i - at; continue
        l, i = read(b, i); f = -1; stop = i + l
        while p < parts and start[of[p]] < i: p += 1
        if not (p < parts and start[of[p]] == i): out[o:o + stop - at] = b[at:stop]; o += stop - at; i = stop; continue  # no line: as it is
        # the lines that begin with a part of this feature, or go through one: again one feature, so that no values are written twice
        g = of[p]; long = 0; x = y = 0
        while p < parts and of[p] == g:
            if done[p]: p += 1; continue
            q = p
            while before[q] >= 0 and before[q] != p: q = before[q]  # its first piece; a ring starts anywhere
            c = 0; r = q
            while r >= 0 and not done[r]:
                done[r] = True
                for v in range(first[r] + (1 if c else 0), last[r] + 1): cx[c], cy[c] = px[v], py[v]; c += 1
                r = after[r]
            keep = np.ones(c, np.bool_)  # a ring keeps all of its points, or a small one would be gone
            if much > 0 and c > 2 and (cx[0] != cx[c - 1] or cy[0] != cy[c - 1]): keep[:] = False; keep_points(cx, cy, 0, c - 1, much, keep)
            w = 0
            for v in range(c):
                if keep[v] and (w == 0 or cx[v] != cx[w - 1] or cy[v] != cy[w - 1]): cx[w], cy[w] = cx[v], cy[v]; w += 1
            if w > 1:
                came += 1
                for v in range(w):
                    if v == 0: geo[long] = 9; long += 1
                    elif v == 1: long = put(geo, long, (w - 1) << 3 | 2)
                    long = put(geo, long, zig(int(cx[v]) - x)); long = put(geo, long, zig(int(cy[v]) - y)); x, y = int(cx[v]), int(cy[v])
            p += 1
        if long:
            all_ = 1 + size(tags[g]) + tags[g] + 2 + 1 + size(long) + long
            out[o] = 18; o = put(out, o + 1, all_); out[o] = 18; o = put(out, o + 1, tags[g]); out[o:o + tags[g]] = b[tag[g]:tag[g] + tags[g]]; o += tags[g]; out[o] = 24; out[o + 1] = 2; out[o + 2] = 34; o = put(out, o + 3, long); out[o:o + long] = geo[:long]; o += long
        i = stop
    return o, parts, came


@numba.njit(cache=True, nogil=True)
def tile(b, much):
    """A vector tile, unpacked. much: how far beside its line a point may lie that is left out, in units; 0: every point stays."""
    out = np.empty(2 * len(b) + 64, np.uint8); room = np.empty(2 * len(b) + 64, np.uint8); o = i = went = came = 0
    while i < len(b):
        at = i; head, i = read(b, i); l, i = read(b, i)
        if head != 26: raise ValueError("not a layer")
        n, a, c = layer(b, i, i + l, much, room, 0); went += a; came += c; i += l; out[o] = 26; o = put(out, o + 1, n); out[o:o + n] = room[:n]; o += n
    return out[:o].copy(), went, came


def lighter(data, much=0):
    got, went, came = tile(np.frombuffer(data, np.uint8), float(much)); return got.tobytes(), went, came


def main(source, target):
    """Writes the lighter file and returns what it gained; None and no file if `source` is one already."""
    t, source, target = time.time(), pathlib.Path(source), pathlib.Path(target); went = came = 0; lighter(b"")
    def one(x): (z, *_), data = x; got, a, c = lighter(gzip.decompress(data), COARSE.get(z, 0)); return gzip.compress(got, 6, mtime=0), a, c
    with open(source, "rb") as f, open(target, "wb") as g, concurrent.futures.ThreadPoolExecutor(int(os.environ.get("STREET_THREADS", "4"))) as pool:
        head, w, wait = Reader(MmapSource(f)), Writer(g), []; about = head.metadata()
        if about.get("same_pieces") == "joined": g.close(); target.unlink(); return None
        def write(x, job): nonlocal went, came; data, a, c = job.result(); went += a; came += c; w.write_tile(zxy_to_tileid(*x), data)
        for x in all_tiles(MmapSource(f)):
            wait.append((x[0], pool.submit(one, x)))
            if len(wait) > 400: write(*wait.pop(0))
        for x in wait: write(*x)
        w.finalize({k: v for k, v in head.header().items() if k in ("tile_type", "tile_compression", "min_zoom", "max_zoom", "min_lon_e7", "min_lat_e7", "max_lon_e7", "max_lat_e7", "center_zoom", "center_lon_e7", "center_lat_e7")}, about | {"same_pieces": "joined"})
    return {"lines": went, "joined_to": came, "MB_before": round(source.stat().st_size / 1e6, 1), "MB": round(target.stat().st_size / 1e6, 1), "seconds": round(time.time() - t)}


def in_place(file):
    file = pathlib.Path(file); new = file.with_name(f".{file.name}.lighter")
    try: got = main(file, new)
    except BaseException: new.unlink(missing_ok=True); raise
    if got: new.replace(file)
    return got


if __name__ == "__main__":
    for file in sys.argv[1:]: print(file, in_place(file) or "is light already", flush=True)
