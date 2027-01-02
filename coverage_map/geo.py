"""Web Mercator in whole numbers of 32 bits (9 mm at the equator) and the inner loops."""
import numpy as np
from numba import njit

AROUND = 40075016.686
UNIT = AROUND / 2**32  # metres at the equator
MIX = np.uint64(0x9E3779B97F4A7C15)


@njit(cache=True)
def merc(lon, lat):
    s = np.sin(np.radians(min(85.0, max(-85.0, lat))))
    return (lon + 180) / 360 * 2**32, (0.5 - np.log((1 + s) / (1 - s)) / (4 * np.pi)) * 2**32


@njit(cache=True)
def metres(y):
    """Metres in one unit at this height of the map."""
    return UNIT / np.cosh(np.pi * (1 - 2 * y / 2**32))


@njit(cache=True)
def turn(dx, dy):
    """Direction without sense, 0 to 255 for half a turn."""
    return np.uint8(int(np.arctan2(dy, dx) / np.pi * 256 + 512.5) % 256)


@njit(cache=True)
def walk(c, off, step, around):
    """Points along each line, one for every `step` metres in the middle of its stretch: x, y, direction, metres it stands for, line."""
    n = 0; total = np.zeros(len(off) - 1)
    for k in range(len(off) - 1):
        L = 0.0
        for i in range(off[k], off[k + 1] - 1):
            x0, y0 = merc(c[i, 0], c[i, 1]); x1, y1 = merc(c[i + 1, 0], c[i + 1, 1]); L += np.hypot(x1 - x0, y1 - y0) * metres((y0 + y1) / 2)
        total[k] = L
        if L > 0: n += max(1, int(L / step + 0.5))
    X, Y = np.empty(n, np.uint32), np.empty(n, np.uint32); D, M, K = np.empty(n, np.uint8), np.empty(n, np.float32), np.empty(n, np.int32); j = 0
    for k in range(len(off) - 1):
        L = total[k]
        if L <= 0: continue
        m = max(1, int(L / step + 0.5)); a, b = off[k], off[k + 1]
        xs, ys, s = np.empty(b - a), np.empty(b - a), np.zeros(b - a)
        for i in range(a, b):
            xs[i - a], ys[i - a] = merc(c[i, 0], c[i, 1])
            if i > a: s[i - a] = s[i - a - 1] + np.hypot(xs[i - a] - xs[i - a - 1], ys[i - a] - ys[i - a - 1]) * metres((ys[i - a] + ys[i - a - 1]) / 2)
        for q in range(m):
            t = (q + 0.5) * L / m; p = np.empty((3, 2))
            for w, u in enumerate((t, max(0.0, t - around), min(L, t + around))):
                i = min(max(1, np.searchsorted(s, u)), b - a - 1); f = (u - s[i - 1]) / (s[i] - s[i - 1]) if s[i] > s[i - 1] else 0.0
                p[w, 0] = xs[i - 1] + f * (xs[i] - xs[i - 1]); p[w, 1] = ys[i - 1] + f * (ys[i] - ys[i - 1])
            X[j], Y[j], D[j], M[j], K[j] = np.uint32(p[0, 0]), np.uint32(p[0, 1]), turn(p[2, 0] - p[1, 0], p[2, 1] - p[1, 1]), L / m, k; j += 1
    return X, Y, D, M, K, total


@njit(cache=True)
def pieces(c, off, bits, longest):
    """The straight pieces of lines, none longer than `longest` metres: x0, y0, x1, y1, bits."""
    out, tag = np.empty((max(16, len(c) * 2), 4), np.uint32), np.empty(max(16, len(c) * 2), np.uint16); n = 0
    for k in range(len(off) - 1):
        for i in range(off[k], off[k + 1] - 1):
            x0, y0 = merc(c[i, 0], c[i, 1]); x1, y1 = merc(c[i + 1, 0], c[i + 1, 1]); L = np.hypot(x1 - x0, y1 - y0) * metres((y0 + y1) / 2)
            if not L > 0 or abs(x1 - x0) > 2**30: continue
            m = int(L / longest) + 1
            if n + m > len(out):
                o2, t2 = np.empty((2 * len(out) + m, 4), np.uint32), np.empty(2 * len(out) + m, np.uint16); o2[:n], t2[:n] = out[:n], tag[:n]; out, tag = o2, t2
            for q in range(m):
                for w, f in ((0, q / m), (2, (q + 1) / m)):
                    out[n, w], out[n, w + 1] = np.uint32(x0 + f * (x1 - x0)), np.uint32(y0 + f * (y1 - y0))
                tag[n] = bits[k]; n += 1
    return out[:n], tag[:n]


@njit(cache=True)
def grid(Y, P, reach):
    """Puts the pieces P into cells wider than `reach` metres, so that 3 by 3 cells hold every piece in reach of a point: shift, cell and piece in order of the cells, and a table to find a cell."""
    top = 0.0
    for y in (Y.min(), Y.max()): top = max(top, np.cosh(np.pi * (1 - 2 * y / 2**32)))
    shift = 0
    while (1 << shift) * UNIT / top < reach * 1.25: shift += 1
    # cell of each quarter-cell step along each piece
    n = 0; quarter = (1 << shift) / 4
    for rnd in range(2):
        if rnd: cell, who = np.empty(n, np.uint64), np.empty(n, np.int32); n = 0
        for i in range(len(P)):
            x0, y0, x1, y1 = float(P[i, 0]), float(P[i, 1]), float(P[i, 2]), float(P[i, 3]); m = int(max(abs(x1 - x0), abs(y1 - y0)) / quarter) + 1; last = np.uint64(2**63)
            for q in range(m + 1):
                key = (np.uint64(int(y0 + (y1 - y0) * q / m) >> shift) << np.uint64(32)) | np.uint64(int(x0 + (x1 - x0) * q / m) >> shift)
                if key != last:
                    if rnd: cell[n] = key; who[n] = i
                    n += 1; last = key
    order = np.argsort(cell); cell, who = cell[order], who[order]
    size = 16
    while size < 2 * n: size *= 2
    slot = np.full(size, -1, np.int64); mask = np.uint64(size - 1)
    for i in range(n):
        if i and cell[i] == cell[i - 1]: continue
        h = ((cell[i] * MIX) >> np.uint64(20)) & mask
        while slot[h] >= 0: h = (h + np.uint64(1)) & mask
        slot[h] = i
    return shift, cell, who, slot


@njit(cache=True)
def first(cell, slot, ax, ay):
    """Where the pieces of a cell begin, -1 for none."""
    key = (np.uint64(ay) << np.uint64(32)) | np.uint64(ax); mask = np.uint64(len(slot) - 1); h = ((key * MIX) >> np.uint64(20)) & mask
    while slot[h] >= 0 and cell[slot[h]] != key: h = (h + np.uint64(1)) & mask
    return slot[h]


@njit(cache=True)
def away(x, y, d, u, x0, y0, x1, y1, angle):
    """Metres from a point to a piece, a very large number if it runs another way."""
    dx, dy = x1 - x0, y1 - y0; t = abs(np.int64(turn(dx, dy)) - np.int64(d))
    if min(t, 256 - t) > angle: return 1e12
    q = dx * dx + dy * dy; f = min(1.0, max(0.0, ((x - x0) * dx + (y - y0) * dy) / q)) if q > 0 else 0.0
    return np.hypot(x - x0 - f * dx, y - y0 - f * dy) * u


@njit(cache=True)
def near(X, Y, D, P, bits, radii, angle):
    """For each point and radius: the bits of all pieces that run within that distance and within `angle` (256 is half a turn). radii go up."""
    R = len(radii); out = np.zeros((len(X), R), np.uint16)
    if not len(P): return out
    shift, cell, who, slot = grid(Y, P, radii[-1])
    for j in range(len(X)):
        x, y = float(X[j]), float(Y[j]); u = metres(y); cx, cy = np.int64(X[j]) >> shift, np.int64(Y[j]) >> shift
        for ay in range(max(0, cy - 1), cy + 2):
            for ax in range(max(0, cx - 1), cx + 2):
                i = first(cell, slot, ax, ay); c = cell[i] if i >= 0 else np.uint64(0)
                while 0 <= i < len(cell) and cell[i] == c:
                    p = who[i]; i += 1
                    if (out[j, 0] & bits[p]) == bits[p]: continue
                    far = away(x, y, D[j], u, float(P[p, 0]), float(P[p, 1]), float(P[p, 2]), float(P[p, 3]), angle)
                    for r in range(R):
                        if far <= radii[r]: out[j, r] |= bits[p]
    return out


@njit(cache=True)
def nearest(X, Y, D, P, value, radius, angle):
    """For each point the nearest piece within its own radius and within `angle`, -1 for none. Of two that are equally near, the one with the higher value."""
    out = np.full(len(X), -1, np.int64)
    if not len(P): return out
    shift, cell, who, slot = grid(Y, P, radius.max())
    for j in range(len(X)):
        x, y = float(X[j]), float(Y[j]); u = metres(y); cx, cy = np.int64(X[j]) >> shift, np.int64(Y[j]) >> shift; best = radius[j]
        for ay in range(max(0, cy - 1), cy + 2):
            for ax in range(max(0, cx - 1), cx + 2):
                i = first(cell, slot, ax, ay); c = cell[i] if i >= 0 else np.uint64(0)
                while 0 <= i < len(cell) and cell[i] == c:
                    p = who[i]; i += 1; far = away(x, y, D[j], u, float(P[p, 0]), float(P[p, 1]), float(P[p, 2]), float(P[p, 3]), angle)
                    if far < best or (far == best and (out[j] < 0 or value[p] > value[out[j]])): best = far; out[j] = p
    return out


@njit(cache=True)
def paint(slot, start, count, line, lo, hi, value, over):
    """Writes value[i] to the points of line[i] whose place along it, 0 to 1, lies from lo[i] to hi[i]. over: also where a value is already."""
    for i in range(len(line)):
        n = count[line[i]]; a, b = max(0, int(np.ceil(lo[i] * n - 0.5))), min(n, int(np.ceil(hi[i] * n - 0.5)))
        for q in range(start[line[i]] + a, start[line[i]] + b):
            if over or slot[q] == 0: slot[q] = value[i]
