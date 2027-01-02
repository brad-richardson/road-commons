"""Step 4: the map file. Km of road and km covered per attribute for squares of zoom 7 to 14, each level the sum of the one below, and the outlines of Natural Earth in the same file.

uv run --no-project --with duckdb,pyyaml,numpy,pandas,shapely,pyarrow,pmtiles python coverage_map/pyramid.py world        (needs tippecanoe)

Reads  $COVERAGE_MAP/tiles14/<area>/*.parquet, $COVERAGE_MAP/borders.parquet (borders.py), $RST_NATURALEARTH
Writes $COVERAGE_MAP/page/coverage.pmtiles and coverage.json (totals of the world, each country and US state), $COVERAGE_MAP/places-<area>.csv

One file with four kinds of tiles, each at zooms of its own, so that a page loads only what it draws:
  zoom 0 to 6    vector tiles with the outlines
  COLORS_AT + z  the colors of tile z (0 to 5): 512 by 512 squares of zoom z + 9, so 1 to 2 pixels each. 4 bytes for a square, lowest first, by row: 3 bits for each attribute of SHOWN, first for all roads, then for main roads:
                 0 no road, 1 roads but nothing of ours, 2 to 6 the share of STEPS, 7 only filled-in values. The last 2 of the 32 bits are those of outlines.py
                 after all of these one more byte for each square, by row: the same 6 bits for ANY, a value of any attribute. A module from before it reads the first part and does not miss the second. Its last 2 bits say how little road
                 there is around: 0 enough or not known, 1 to 3 the emptiest (EMPTY in outlines.py)
                 beside them, 2 ** z further in x: the places of the same squares, asked for when a place is picked: 2 bytes for a square, the number of a line in the text that follows. A line has the countries and US
                 states that have a road in the square, with a space between. Line 0 is empty. A square without a road has the number of the one before it, which packs better
  NUMBERS_AT + z the numbers of tile z (2 to 9): 32 by 32 squares of zoom z + 5, asked for when a square is picked: 128 bytes that say which squares have a road (first bit first), then for each field of FIELDS a varint for each of these
Fields, in tenths of a km: a = all roads, m = main roads, and for each attribute its letter with a or m (real values) and x or y (filled-in values, all and main roads). u is a value of any attribute: a road with several counts once.
"""
import csv, gzip, json, os, pathlib, subprocess, sys, time
import duckdb, numpy as np, shapely
from pmtiles.reader import MmapSource, all_tiles
from pmtiles.tile import Compression, TileType, zxy_to_tileid
from pmtiles.writer import Writer
sys.path += [str(pathlib.Path(__file__).resolve().parent.parent)]
from rst import places  # noqa: E402  with the package GDAL asks no host by itself (rst/offline.py)

HOME = places.folder("COVERAGE_MAP")
EARTH = places.folder("RST_NATURALEARTH")
LETTER = {"limits": "l", "volumes": "v", "trucks": "t", "lanes": "n", "surface": "s", "width": "w", "any": "u"}  # the order of attributes.py, and then match.py's pair for any of them
FIELDS = ["a", "m"] + [f"{l}{k}" for l in LETTER.values() for k in "amxy"]
RELEASE = "2026-12-16.0"  # points.py
SHOWN = ["l", "v", "t", "n", "s"]  # the attributes worth a switch: at least 1% of the world's roads and 5 countries
ANY = "u"
KEYS = {"GB": "UK", "KOS": "XK"}  # as the site writes them
STEPS = [0.01, 0.1, 0.3, 0.6]  # where the share changes its color
FINEST, FINE, SMALL, COLORS_AT, NUMBERS_AT = 14, 9, 5, 8, 12  # coverage-map.js has the same five numbers
DEEP, SMALLEST = 7, 13  # of the file for overture_compare.py, which still has its squares in vector tiles: squares of a tile lie this many zooms deeper, 4 pixels wide; the smallest square is 3 to 5 km wide
EXTENT = 4096


def varint(n):
    out = bytearray()
    while n > 127: out.append(n & 127 | 128); n >>= 7
    out.append(n); return bytes(out)


def field(number, data): return varint(number << 3 | 2) + varint(len(data)) + data


def zigzag(n): return n << 1 ^ n >> 63


def layer(xs, ys, values, name="squares", fields=FIELDS):
    """One vector tile layer of squares. xs, ys: place in the tile; values: a row of whole numbers for each square."""
    side = EXTENT >> DEEP; feats = []; keys = [field(3, k.encode()) for k in fields]; seen, table = {}, []
    for x, y, row in zip(xs.tolist(), ys.tolist(), values.tolist()):
        tags = bytearray()
        for k, v in enumerate(row):
            if v:
                if v not in seen: seen[v] = len(seen); table.append(field(4, varint(5 << 3) + varint(v)))
                tags += varint(k) + varint(seen[v])
        shape = b"".join(map(varint, (9, zigzag(x * side), zigzag(y * side), 26, zigzag(side), 0, 0, zigzag(side), zigzag(-side), 0, 15)))
        feats.append(field(2, field(2, bytes(tags)) + varint(3 << 3) + varint(3) + field(4, shape)))
    return field(3, field(1, name.encode()) + b"".join(feats) + b"".join(keys) + b"".join(table) + varint(5 << 3) + varint(EXTENT) + varint(15 << 3) + varint(2))


def squares(con, area):
    """x, y of zoom 14 and one column for each of FIELDS, in tenths of a metre."""
    cols = ["sum(dm)::uinteger a", "coalesce(sum(dm) filter(class < 5), 0)::uinteger m"]
    for i, l in enumerate(LETTER.values()):
        for bit, all_, main in ((2 * i, "a", "m"), (2 * i + 1, "x", "y")): cols += [f"sum(dm_{bit})::uinteger {l}{all_}", f"coalesce(sum(dm_{bit}) filter(class < 5), 0)::uinteger {l}{main}"]
    con.execute(f"create or replace temp table s as select x::int x, y::int y, {', '.join(cols)} from '{HOME}/tiles14/{area}/[0-9]*.parquet' group by all"); n = con.execute("select count(*) from s").fetchone()[0]
    x, y, v, i = np.empty(n, np.int64), np.empty(n, np.int64), np.empty((n, len(FIELDS)), np.uint32), 0; got = con.execute(f"select x, y, {', '.join(FIELDS)} from s")
    while len(t := got.fetch_df_chunk(250)):
        j = i + len(t); x[i:j], y[i:j] = t["x"], t["y"]
        for k, f in enumerate(FIELDS): v[i:j, k] = t[f]
        i = j
    con.execute("drop table s"); return x, y, v


def add_up(x, y, v, by):
    k, i = np.unique((x >> by) << 32 | (y >> by), return_inverse=True)
    out = np.empty((len(k), v.shape[1]), np.float32 if len(k) > 500_000 else np.float64)  # 7 digits are enough for the large levels
    for j in range(v.shape[1]): out[:, j] = np.bincount(i, weights=v[:, j], minlength=len(k))
    return k >> 32, k & 0xFFFFFFFF, out


def shapes(con):
    """(key, name, polygon) of every country, and of every US state."""
    con.execute("load spatial; set geometry_always_xy=true"); read = lambda q: [(*r[:-1], shapely.from_wkb(bytes(r[-1]))) for r in con.execute(q).fetchall()]
    lands = read(f"select case when ISO_A2_EH = '-99' then ADM0_A3 else ISO_A2_EH end, NAME_LONG, ST_AsWKB(geom) from st_read('{EARTH}/ne_10m_admin_0_countries/ne_10m_admin_0_countries.shp')")
    states = read(f"select iso_3166_2, name, ST_AsWKB(geom) from st_read('{EARTH}/ne_50m_admin_1_states_provinces_lakes/ne_50m_admin_1_states_provinces_lakes.shp') where iso_a2 = 'US'")
    return [(KEYS.get(k, k), n, g) for k, n, g in lands], states


def by_place(x, y, v, rows, zoom=14):
    """{key: (name, km)}, and the row of each square: a square of zoom 14 (1 to 2 km) belongs to the place that holds its middle, or the nearest within 0.3 degrees."""
    parts, who = shapely.get_parts([r[2] for r in rows], return_index=True); tree = shapely.STRtree(parts); mine = np.full(len(x), len(rows), np.int32)
    for i in range(0, len(x), 500_000):
        X, Y = x[i:i + 500_000], y[i:i + 500_000]; pts = shapely.points((X + .5) / 2**zoom * 360 - 180, np.degrees(np.arctan(np.sinh(np.pi * (1 - 2 * (Y + .5) / 2**zoom))))); got = np.full(len(X), len(rows))
        g, p = shapely.STRtree(pts).query(parts, predicate="intersects"); got[p] = who[g]; left = np.flatnonzero(got == len(rows))
        if len(left): p, g = tree.query_nearest(pts[left], max_distance=0.3, all_matches=False); got[left[p]] = who[g]
        mine[i:i + 500_000] = got
    km = np.column_stack([np.bincount(mine, weights=v[:, j], minlength=len(rows) + 1) for j in range(v.shape[1])]) / 1e4; out = {}
    for k, r in sorted(zip(km, [*rows, ("", "not in a country")]), key=lambda q: -q[0][0]):  # a small territory may have the code of its country: it is added to it, under the name of the larger one
        if k[0]: name, was = out.get(r[0], (r[1], 0)); out[r[0]] = (name, k + was)
    return out, mine


def boxes(rows):
    """{key: [west, south, east, north]} without far and small parts, such as French Guiana."""
    out = {}
    for k, _, g in rows:
        p = shapely.get_parts(g); size = shapely.area(p); b = shapely.total_bounds(p[size >= size.max() / 10])
        if k not in out or size.max() > out[k][0]: out[k] = (size.max(), [round(float(n), 2) for n in b])
    return {k: b for k, (_, b) in out.items()}


def shared(polygons):
    """The borders between polygons, without the coast: pieces that belong to two of them."""
    c, i = shapely.get_coordinates(shapely.get_rings(shapely.get_parts(polygons)), return_index=True); c = np.rint(c * 1e6).astype(np.int64); same = i[1:] == i[:-1]
    s = np.hstack([c[:-1], c[1:]])[same]; flip = (s[:, 0] > s[:, 2]) | ((s[:, 0] == s[:, 2]) & (s[:, 1] > s[:, 3])); s[flip] = s[flip][:, [2, 3, 0, 1]]
    u, n = np.unique(s, axis=0, return_counts=True); return shapely.line_merge(shapely.multilinestrings((u[n > 1] / 1e6).reshape(-1, 2, 2)))


def outlines(con, lands, states):
    """Land, borders, towns, and the polygons of the places that can be picked."""
    f = HOME / "tmp" / "outlines.pmtiles"
    if f.exists(): return f
    L = []; feature = lambda g, **p: f'{{"type":"Feature","properties":{json.dumps(p, ensure_ascii=False)},"geometry":{shapely.to_geojson(g)}}}\n'
    read = lambda src, cols="": con.execute(f"select {cols} ST_AsWKB(geom) from st_read('{EARTH}/{src}/{src}.shp')").fetchall(); geoms = lambda src: np.array([shapely.from_wkb(bytes(r[-1])) for r in read(src)])
    for name, text in (("land", [feature(g) for g in geoms("ne_10m_land")]), ("borders", [feature(g) for g in shapely.get_parts(shared(geoms("ne_10m_admin_0_countries")))]),
                       ("states", [feature(g) for g in shapely.get_parts(shared(geoms("ne_50m_admin_1_states_provinces_lakes")))]), ("places", [feature(g, k=k) for k, _, g in [*lands, *states]]),
                       ("towns", [feature(shapely.from_wkb(bytes(g)), name=n, rank=r) for n, r, g in read("ne_50m_populated_places", "NAME, SCALERANK::int,")])):
        out = HOME / "tmp" / f"{name}.geojsonl"; out.write_text("".join(text)); L += ["-L", f"{name}:{out}"]
    subprocess.run(["tippecanoe", "-q", "-f", "-o", f, "-Z0", f"-z{SMALLEST - DEEP}", "-r1", "-S4", "-t", HOME / "tmp", *L], check=True, env=os.environ | {"TIPPECANOE_MAX_THREADS": "3"}); return f


def levels(tiles, x, y, v, fields, t0):
    """Adds the squares of zoom 14 up, zoom by zoom, and puts each level into the tiles that lie DEEP zooms above it."""
    for deep in range(SMALLEST, DEEP - 1, -1):
        x, y, v = add_up(x, y, v, 1); z = deep - DEEP
        k = (x >> DEEP) << 32 | (y >> DEEP); order = np.argsort(k, kind="stable"); k = k[order]; cut = np.r_[0, np.flatnonzero(np.diff(k)) + 1, len(k)]
        for i, j in zip(cut[:-1], cut[1:]):
            q = order[i:j]; V = np.rint(v[q] / 1000).astype(np.int64); V[:, 0] = np.maximum(V[:, 0], 1)
            at = (z, int(k[i] >> 32), int(k[i] & 0xFFFFFFFF)); tiles[at] = tiles.get(at, b"") + layer(x[q] & (1 << DEEP) - 1, y[q] & (1 << DEEP) - 1, V, fields=fields)
        print("zoom", z, "squares", len(x), round(time.time() - t0), "s", flush=True)


def gz(data): return gzip.compress(data, 9, mtime=0)


def codes(V, letters=SHOWN):
    """The word of 32 bits for each square, from its numbers in tenths of a km; for ANY alone it needs only 6 of them. The colors follow from the numbers as they are shown, so the two never differ."""
    at = {f: i for i, f in enumerate(FIELDS)}; out, bit = np.zeros(len(V), np.uint32), 0
    for l in letters:
        for r, f in ("ax", "my"):
            road, real, filled = V[:, at[r]], V[:, at[l + r]], V[:, at[l + f]]
            c = np.where(real > 0, 2 + sum(real / np.maximum(road, 1) >= s for s in STEPS), np.where(filled > 0, 7, 1)); out |= np.where(road > 0, c, 0).astype(np.uint32) << np.uint32(bit); bit += 3
    return out


def varints(v):
    """The bytes of the numbers, 7 bits in each, the lowest first."""
    v = v.astype(np.uint64); size = 1 + sum((v >= np.uint64(1 << 7 * k)).astype(np.int64) for k in range(1, 5)); start = np.r_[0, np.cumsum(size)]; out = np.empty(start[-1], np.uint8)
    for k in range(5):
        i = size > k; out[start[:-1][i] + k] = (v[i] >> np.uint64(7 * k) & np.uint64(127)).astype(np.uint8) | ((size[i] > k + 1) << 7).astype(np.uint8)
    return out.tobytes()


def packs(x, y, deep):
    """The squares in the order of their tiles, each 2 ** deep squares wide, by row: x and y of a tile, and the squares of it."""
    k = (y >> deep) << 40 | (x >> deep) << 20 | (y & (1 << deep) - 1) << deep | x & (1 << deep) - 1; order = np.argsort(k); k = k[order] >> 20; cut = np.r_[0, np.flatnonzero(np.diff(k)) + 1, len(k)]
    for i, j in zip(cut[:-1], cut[1:]): yield int(k[i] & 0xFFFFF), int(k[i] >> 20), order[i:j]


def whole(v):
    """Tenths of a km. A square with a road has at least one."""
    V = np.rint(v / 1000).astype(np.int64); V[:, 0] = np.maximum(V[:, 0], 1); return V


def colors(tiles, z, x, y, v):
    for X, Y, q in packs(x, y, FINE):
        w, u = np.zeros((1 << FINE, 1 << FINE), "<u4"), np.zeros((1 << FINE, 1 << FINE), np.uint8); at, V = (y[q] & (1 << FINE) - 1, x[q] & (1 << FINE) - 1), whole(v[q])
        w[at], u[at] = codes(V), codes(V, [ANY]); tiles[z + COLORS_AT, X, Y] = gz(w.tobytes() + u.tobytes())


def belong(x, y, mine, lands, states, his, us):
    """The places of the squares of zoom 14, as cell << 10 | place, cell being x << 20 | y, and the names of the places. By the middle of the square, and by its roads where borders.py has it."""
    names = sorted({r[0] for r in [*lands, *states]}); at = {k: i for i, k in enumerate(names)}; one = lambda rows: np.array([at[r[0]] for r in rows] + [-1]); cell = x << 20 | y
    con = duckdb.connect(config={"geometry_minimum_shredding_size": -1}); con.execute("create temp table names as select unnest($1) k, unnest($2) i", [names, list(range(len(names)))]); b = con.execute(f"select x::bigint << 20 | y c, i from '{HOME}/borders.parquet' join names on k = place").fetchnumpy(); con.close(); alone = ~np.isin(cell, b["c"])
    land, state = one(lands)[mine], one(states)[his]; i, j = np.flatnonzero(alone & (land >= 0)), np.flatnonzero(alone[us] & (state >= 0)); mine = cell[us]
    return np.unique(np.concatenate([cell[i] << 10 | land[i], mine[j] << 10 | state[j], b["c"].astype(np.int64) << 10 | b["i"].astype(np.int64)])), names


def places(tiles, z, x, y, own, names):
    """own: from belong(), of the zoom of x and y."""
    cell, first, n = np.unique(own >> 10, return_index=True, return_counts=True); p = own & 1023; mix = np.zeros(len(cell), np.uint64)
    for k in range(n.max()): on = n > k; mix[on] = mix[on] * np.uint64(1_000_003) + p[first[on] + k].astype(np.uint64) + np.uint64(1)
    _, some, kind = np.unique(mix, return_index=True, return_inverse=True); line = [" ".join(names[i] for i in p[first[s]:first[s] + n[s]]) for s in some]
    mine = x << 20 | y; i = np.minimum(np.searchsorted(cell, mine), len(cell) - 1); kind = np.where(cell[i] == mine, kind[i] + 1, 0)
    for X, Y, q in packs(x, y, FINE):
        here, k = np.unique(kind[q], return_inverse=True); here, k = (here[1:], k) if here[0] == 0 else (here, k + 1); w = np.zeros(1 << 2 * FINE, "<u2"); at = np.sort((y[q] & (1 << FINE) - 1) << FINE | x[q] & (1 << FINE) - 1); w[at] = k  # packs gives them by row
        w = w[at[np.maximum(np.searchsorted(at, np.arange(len(w)), side="right") - 1, 0)]]; tiles[z + COLORS_AT, X + (1 << z), Y] = gz(w.tobytes() + "\n".join(["", *[line[h - 1] for h in here]]).encode())


def numbers(tiles, z, x, y, v):
    for X, Y, q in packs(x, y, SMALL):
        on = np.zeros(1 << 2 * SMALL, bool); on[(y[q] & (1 << SMALL) - 1) << SMALL | x[q] & (1 << SMALL) - 1] = True
        tiles[z + NUMBERS_AT, X, Y] = gz(np.packbits(on).tobytes() + varints(whole(v[q]).T.ravel()))


def save(tiles, file, name, attribution, layers, most=SMALLEST - DEEP):
    """Writes the tiles, packed by gz, into one file and returns the bytes of each zoom."""
    sizes = {}
    with open(file, "wb") as o:
        w = Writer(o)
        for at in sorted(tiles, key=lambda q: zxy_to_tileid(*q)): sizes[at[0]] = sizes.get(at[0], 0) + len(tiles[at]); w.write_tile(zxy_to_tileid(*at), tiles[at])
        w.finalize({"tile_type": TileType.MVT, "tile_compression": Compression.GZIP, "min_zoom": 0, "max_zoom": most, "min_lon_e7": -1800000000, "min_lat_e7": -850000000, "max_lon_e7": 1800000000, "max_lat_e7": 850000000, "center_zoom": 1, "center_lon_e7": 0, "center_lat_e7": 200000000},
                   {"name": name, "attribution": attribution, "vector_layers": [{"id": n, "fields": {k: "Number" for k in f}} for n, f in layers.items()]})
    return sizes


def main(area):
    t0 = time.time(); con = duckdb.connect(config={"geometry_minimum_shredding_size": -1}); con.execute(f"set threads=3; set memory_limit='1GB'; set enable_progress_bar=false; set temp_directory='{HOME}/tmp'")
    x, y, v = squares(con, area); lands, states = shapes(con); lines = outlines(con, lands, states); con.close()
    by, mine = by_place(x, y, v, lands); us = np.isin(mine, [i for i, r in enumerate(lands) if r[0] == "US"]); by_state, his = by_place(x[us], y[us], v[us], states); own, names = belong(x, y, mine, lands, states, his, us); del mine, his, us; world = sum(k for _, k in by.values())
    print(len(x), "squares of zoom 14,", round(world[0]), "km", round(time.time() - t0), "s", flush=True); row = lambda s: {f: round(float(n), 1) for f, n in zip(FIELDS, s) if n >= .05}; about_places = [*by.items(), *by_state.items()]
    with open(HOME / f"places-{area}.csv", "w", newline="") as o: csv.writer(o).writerows([("key", "name", *FIELDS), *[(k, n, *[round(float(q), 1) for q in s]) for k, (n, s) in sorted(about_places, key=lambda q: -q[1][1][0])]])
    tiles = {at: gz(gzip.decompress(d)) for at, d in all_tiles(MmapSource(open(lines, "rb")))}
    for deep in range(FINEST, DEEP - 1, -1):
        if deep < FINEST: x, y, v = add_up(x, y, v, 1)
        if FINE <= deep < FINEST: own = np.unique(own >> 31 << 30 | (own >> 11 & (1 << 19) - 1) << 10 | own & 1023)
        numbers(tiles, deep - SMALL, x, y, v)
        if deep >= FINE: colors(tiles, deep - FINE, x, y, v); places(tiles, deep - FINE, x, y, own, names)
        print("squares of zoom", deep, len(x), round(time.time() - t0), "s", flush=True)
    del x, y, v
    page = HOME / "page"; page.mkdir(exist_ok=True); end = "" if area == "world" else f"-{area}"; f = page / f"coverage{end}.pmtiles"
    sizes = save(tiles, f, "Road Commons coverage", "Overture Maps Foundation, OpenStreetMap contributors, Natural Earth", dict.fromkeys(("land", "states", "borders", "places", "towns"), ()), FINEST - SMALL + NUMBERS_AT)
    box, about = boxes([*lands, *states]), page / f"coverage{end}.json"; roads = json.loads(about.read_text()).get("roads") if about.exists() else None  # roads.py
    about.write_text(json.dumps({**({"roads": roads} if roads else {}), "release": RELEASE, "shown": [ANY, *SHOWN], "world": row(world), "places": {k: {"name": n, "box": box[k], **row(s)} for k, (n, s) in about_places if k}}, ensure_ascii=False, separators=(",", ":")))
    print("MB by zoom", {z: round(n / 1e6, 1) for z, n in sorted(sizes.items())}, "file", round(f.stat().st_size / 1e6, 1), "MB", round(time.time() - t0), "s")


if __name__ == "__main__": main(sys.argv[1])
