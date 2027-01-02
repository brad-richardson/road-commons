"""Lines with true curves (arcs of a circle), which DuckDB cannot hold, turned into straight pieces. Some national databases have them.

In a config: select straight(SHAPE) as line from ST_Read('…', layer = '…', keep_wkb := true). It takes the geometry as bytes and gives a geometry without heights. Every point of the publisher stays; an arc gets
points on it, one for every 4 degrees at most, as GDAL does it, so that a line is off by less than 0.06% of the radius."""
import math, struct

STEP = math.radians(4)
CIRCULAR, COMPOUND, MULTICURVE = 8, 9, 11


def arc(a, b, c):
    """The points after a up to c on the arc from a through b to c."""
    if a == c and a != b:  # a whole circle: b is the point opposite
        x, y, turn = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2, 2 * math.pi
    else:
        bx, by, cx, cy = b[0] - a[0], b[1] - a[1], c[0] - a[0], c[1] - a[1]
        d = 2 * (bx * cy - by * cx)
        if abs(d) <= 1e-9 * (cx * cx + cy * cy + bx * bx + by * by):  # three points in a row
            return [b, c]
        p, q = bx * bx + by * by, cx * cx + cy * cy
        x, y = a[0] + (cy * p - by * q) / d, a[1] + (bx * q - cx * p) / d
        turn = (math.atan2(c[1] - y, c[0] - x) - math.atan2(a[1] - y, a[0] - x)) % (2 * math.pi)
        if d < 0:  # to the right
            turn -= 2 * math.pi
    start, r, out = math.atan2(a[1] - y, a[0] - x), math.hypot(a[0] - x, a[1] - y), []
    middle = (math.atan2(b[1] - y, b[0] - x) - start) % (2 * math.pi) - (2 * math.pi if turn < 0 else 0)
    for since, until, end in ((0, middle, b), (middle, turn, c)):
        n = max(1, math.ceil(abs(until - since) / STEP - 1e-9))
        out += [(x + r * math.cos(start + since + (until - since) * i / n), y + r * math.sin(start + since + (until - since) * i / n)) for i in range(1, n)] + [end]
    return out


def read(b, at=0):
    """(the lines of a geometry in WKB, each a list of (x, y); where it ends)"""
    order = "<" if b[at] else ">"
    kind, = struct.unpack_from(order + "I", b, at + 1)
    size = 2 + bool(kind & 0x80000000) + bool(kind & 0x40000000)
    at += 5 + 4 * bool(kind & 0x20000000)
    kind &= 0x0FFFFFFF
    size, kind = size + (0, 1, 1, 2)[kind // 1000], kind % 1000
    n, = struct.unpack_from(order + "I", b, at)
    at += 4
    if kind in (2, CIRCULAR):
        v = struct.unpack_from(f"{order}{n * size}d", b, at)
        points, at = list(zip(v[::size], v[1::size])), at + 8 * n * size
        if kind == CIRCULAR and n:
            if n % 2 == 0:
                raise ValueError(f"an arc with {n} points")
            points = points[:1] + [p for i in range(0, n - 1, 2) for p in arc(*points[i:i + 3])]
        return [points] if n else [], at
    if kind not in (5, COMPOUND, MULTICURVE):
        raise ValueError(f"no line: WKB type {kind}")
    out = []
    for _ in range(n):
        lines, at = read(b, at)
        out += lines
    if kind == COMPOUND:  # each part begins where the one before it ends
        out = [out[0] + [p for line in out[1:] for p in line[1:]]] if out else []
    return out, at


def straight(b):
    """WKB with curves -> WKB of a LINESTRING, or of a MULTILINESTRING if there are several."""
    if b is None:
        return None
    lines = [struct.pack("<BII", 1, 2, len(p)) + struct.pack(f"<{2 * len(p)}d", *(v for q in p for v in q)) for p in read(bytes(b))[0]]
    return lines[0] if len(lines) == 1 else struct.pack("<BII", 1, 5, len(lines)) + b"".join(lines)


def register(con):
    """The macro straight(bytes); only the lines that have curves go through Python."""
    con.create_function("straight_wkb", straight, ["BLOB"], "BLOB")
    # The type is the second byte in the usual order: 2 and 5 are lines, 234 and 237 + 3 those with heights (1002, 1005)
    con.execute("""create or replace temp macro straight(b) as case when b is null then null when hex(b[1:1]) = '01' and hex(b[2:5]) in ('02000000', '05000000', 'EA030000', 'ED030000', '02000080', '05000080')
        then if(ST_NGeometries(ST_GeomFromWKB(b)) = 1, ST_Dump(ST_Force2D(ST_GeomFromWKB(b)))[1].geom, ST_Force2D(ST_GeomFromWKB(b))) else ST_GeomFromWKB(straight_wkb(b)) end""")
