"""Trial, nothing on the site uses it: the outlines of the coverage map from Overture (borders from the divisions theme, coast from the base theme) instead of Natural Earth.

uv run --no-project --with duckdb,pyyaml,numpy,shapely,pyarrow,pmtiles python coverage_map/outlines.py fetch          half an hour, 2.6 GB on disk
uv run --no-project --with duckdb,pyyaml,numpy,numba,pandas,shapely,pyarrow,pmtiles python coverage_map/outlines.py tiles     20 minutes, 5.6 GB of memory; needs tippecanoe and the steps up to pyramid.py
uv run --no-project --with duckdb,pyyaml,numpy,numba,pandas,shapely,pyarrow,pmtiles python coverage_map/outlines.py squares   the outlines as they are, only the squares anew

Reads  Overture divisions (division_area, division_boundary) and base (water: ocean and lakes), release of pyramid.py
Writes $COVERAGE_MAP/overture_outlines/{areas,bounds,ocean,lakes,sea,wet}.parquet (delete the last two after a new fetch or pyramid.py), and page/coverage-<part of its hash>.pmtiles: the finished map file with other outlines in zoom 0 to 7, and two marks in the words of
       the squares (see mark), how little road there is around each of them (mark_little), all else as it is

The towns stay those of Natural Earth: by Overture's prominence New York, Paris, Sydney and Montreal come later than many smaller towns.
"""
import hashlib, json, math, os, subprocess, sys, time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
import duckdb, numpy as np, shapely
import pyramid as Y
import rst  # noqa: E402, F401  GDAL asks no host by itself (rst/offline.py); pyramid has set the path

OUT = Y.HOME / "overture_outlines"
KEYS = {"GB": "UK", "XE": "BQ", "XS": "BQ", "XJ": "SJ", "XG": "PS", "XW": "PS"}  # as the site writes them. Overture has codes of its own for parts of a place: Saba, Sint Eustatius, Jan Mayen, Gaza Strip, West Bank
UNTIL_THEN = {"GF": "FR", "GP": "FR", "MQ": "FR", "RE": "FR", "YT": "FR", "CP": "FR", "BQ": "NL", "SJ": "NO", "BV": "NO", "CX": "AU"}  # the figures by place still follow Natural Earth, which has these within a country: a click there picks that country
WITH_STATES = ("US", "CA", "AU", "BR", "CN", "ID", "IN", "RU", "ZA")  # the countries whose states Natural Earth draws at this scale

LAKE, FINE, CELL, LAP, DEEPEST, DOT, SAMPLE = 1000, 0.0003, 10, 0.5, 7, 20, 17  # km2 of the smallest lake drawn; degrees by which the coast is made simpler, half a step of the finest tiles; degrees of a piece of the sea, and by how much pieces overlap; the last zoom with outlines, as in coverage-map.js; points of road are told apart to a square of this zoom, 38 m at the equator; and the sea within a square is measured at 8 by 8 places

MOSTLY = 0.6  # share of land from which a square is no water
EMPTY = (0.2, 0.1, 0.05)  # km of road for each km2 of land under which a square is nearly empty. Half of the squares of inland Alaska and Yukon have under 0.07, in Iowa 1.3, in the Netherlands 3.9 (street level hand-back, 2026-12-24)
EVEN, LAND = 10, 13  # squares of this zoom, 20 to 39 km wide, say how empty the country is, and the zoom at whose places land is told from water: 8 by 8 in each of them


def fetch():
    import pyarrow as pa, pyarrow.compute as pc, pyarrow.fs as fs, pyarrow.parquet as pq
    s3 = fs.S3FileSystem(anonymous=True, region="us-west-2"); OUT.mkdir(parents=True, exist_ok=True)
    among = lambda *v: lambda t: pc.is_in(t["subtype"], value_set=pa.array(v)); wide = ("country", "dependency", "region")

    def large_water(t):
        side = lambda a, b: pc.subtract(pc.struct_field(box, b), pc.struct_field(box, a)); box = t["bbox"].combine_chunks()
        return pc.and_(pc.is_in(t["subtype"], value_set=pa.array(["lake", "reservoir", "human_made", "water"])), pc.greater(pc.multiply(side("xmin", "xmax"), side("ymin", "ymax")), 0.03))
    for name, theme, test, by, skip in (("areas", "divisions/type=division_area", among(*wide), ["subtype"], ()), ("bounds", "divisions/type=division_boundary", among(*wide), ["subtype"], ()),
                                        ("ocean", "base/type=water", among("ocean"), ["subtype"], ("names", "source_tags")), ("lakes", "base/type=water", large_water, ["subtype", "bbox"], ("source_tags",))):
        t0, files = time.time(), [f.path for f in s3.get_file_info(fs.FileSelector(f"overturemaps-us-west-2/release/{Y.RELEASE}/theme={theme}")) if f.size]

        def look(path):
            f = pq.ParquetFile(path, filesystem=s3); return [(path, g, m) for g in range(f.metadata.num_row_groups) if pc.any(m := test(f.read_row_group(g, columns=by))).as_py()]

        def read(hit):
            f = pq.ParquetFile(hit[0], filesystem=s3); return f.read_row_group(hit[1], columns=[c for c in f.schema_arrow.names if c not in skip]).filter(hit[2])
        with ThreadPoolExecutor(6) as ex:
            hits, w = [h for r in ex.map(look, files) for h in r], None
            for i in range(0, len(hits), 12):
                for t in ex.map(read, hits[i:i + 12]):
                    w = w or pq.ParquetWriter(OUT / f"{name}.parquet", t.schema, compression="zstd"); w.write_table(t)
            w.close()
        print(name, len(hits), "row groups", round(time.time() - t0), "s", flush=True)


def shapes(con, by="is_land"):
    """(key, name, polygon) of the countries and territories, and of the US states: cut at a coarse coast, or with by="is_territorial" with their part of the sea where they have one. Western Sahara lies in Morocco's shape and is a
    region of its own in it: it is taken out. Disputed areas with a code of their own (Golan, Abyei, the southern Kurils and others) stay apart: no country gets them."""
    read = lambda what, where: [(k, n, shapely.from_wkb(bytes(g))) for k, n, g in con.execute(f"select {what}, coalesce(names.common['en'], names.primary), ST_AsWKB(geometry) from '{OUT}/areas.parquet' where {where} qualify row_number() over (partition by division_id order by {by} desc) = 1").fetchall()]
    rows = read("country", "subtype in ('country', 'dependency')"); west = read("'EH'", "subtype = 'region' and country = 'MA' and names.common['en'] = 'Western Sahara'"); assert len(west) == 1
    return [(KEYS.get(k, k), n, g.difference(west[0][2]) if k == "MA" else g) for k, n, g in rows] + west, read("region", "subtype = 'region' and country = 'US'")


def seas(con):
    """What is not land, to draw above the squares: the oceans and the large lakes, and their shores. Overture has the ocean in 53,000 pieces of a degree that overlap a little; they are joined here to pieces of 10 degrees
    (as one shape it would have more holes than the browser fills), and the cuts between those are no shore. Those pieces overlap by LAP, for each is made simpler by itself at the coarse zooms and gaps would open."""
    get = lambda q: np.array([shapely.from_wkb(bytes(g)) for g, in con.execute(q).fetchall()], object); flat = lambda g: [p for p in shapely.get_parts(shapely.make_valid(g)) if p.geom_type == "Polygon"]
    fine = lambda g: shapely.make_valid(shapely.simplify(g, FINE))  # less than the pieces overlap
    ocean, coast = [], []
    for x in range(-180, 180, CELL):
        for y in range(-80, 90, CELL):
            box, wide = shapely.box(x, y, x + CELL, y + CELL), shapely.box(max(x - LAP, -180), y - LAP, min(x + CELL + LAP, 180), min(y + CELL + LAP, 90)); whole = shapely.intersection(shapely.union_all(fine(get(f"select ST_AsWKB(geometry) from '{OUT}/ocean.parquet' where bbox.xmax > {x - LAP} and bbox.xmin < {x + CELL + LAP} and bbox.ymax > {y - LAP} and bbox.ymin < {y + CELL + LAP}"))), wide)
            if whole.is_empty: continue
            parts = flat(whole); ocean += parts; edge = shapely.boundary(wide).buffer(1e-7)
            coast += [q for p in parts for q in shapely.get_parts(shapely.get_parts(shapely.line_merge(shapely.intersection(shapely.difference(shapely.boundary(p), edge), box)))) if not q.is_empty]
    lakes = [q for g in get(f"select ST_AsWKB(geometry) from '{OUT}/lakes.parquet' where subtype in ('lake', 'reservoir', 'water') and not coalesce(is_intermittent, false) and ST_Area(geometry) * 12364 * cos(radians((bbox.ymin + bbox.ymax) / 2)) >= {LAKE}") for q in flat(fine(g))]; print("sea", len(ocean), len(coast), len(lakes), flush=True)
    return np.array(ocean, object), lakes, coast + [q for g in lakes for q in shapely.get_parts(shapely.boundary(g))]


def sea_of(con):
    """The pieces of the sea, the lakes and the shores, kept on disk after the first time."""
    f = OUT / "sea.parquet"
    if not f.exists():
        import pyarrow as pa, pyarrow.parquet as pq
        ocean, lakes, coast = seas(con); pq.write_table(pa.table({"kind": [0] * len(ocean) + [1] * len(lakes) + [2] * len(coast), "geometry": shapely.to_wkb([*ocean, *lakes, *coast])}), f, compression="zstd", row_group_size=20_000); del ocean, lakes, coast
    import pyarrow.parquet as pq
    kind, g = [], []
    for t in pq.ParquetFile(f).iter_batches(20_000): kind.append(t["kind"].to_numpy()); g.append(shapely.from_wkb(t["geometry"].to_numpy(zero_copy_only=False)))
    kind, g = np.concatenate(kind), np.concatenate(g); return g[kind == 0], g[kind == 1], g[kind == 2]


def in_sea(water, x, y, zoom, most=2_000_000):
    """Which middles of squares of a zoom lie in the sea or a lake. From west to east in parts, to save memory."""
    n, order, out = 2**zoom, np.argsort(x), np.zeros(len(x), bool); boxes = shapely.bounds(water)
    for part in np.array_split(order, len(x) // most + 1):
        lon, lat, hit = (x[part] + .5) / n * 360 - 180, np.degrees(np.arctan(np.sinh(np.pi * (1 - 2 * (y[part] + .5) / n)))), np.zeros(len(part), bool)
        for g, (a, b, c, d) in zip(water, boxes):
            i, j = np.searchsorted(lon, (a, c)); q = i + np.flatnonzero((lat[i:j] >= b) & (lat[i:j] <= d) & ~hit[i:j])
            if len(q): shapely.prepare(g); hit[q] = shapely.contains_xy(g, lon[q], lat[q]); shapely.destroy_prepared(g)
        out[part] = hit
    return out


def by_the_shore(name):
    """The points of road of one file in the squares that a shore runs through: x << DOT | y of a square of zoom DOT, and tenths of a metre."""
    import pyarrow.parquet as pq
    bits, f, k, w = np.load(Y.HOME / "tmp" / "shore.npy", mmap_mode="r"), pq.ParquetFile(Y.HOME / "points" / "world" / name), [], []
    for g in range(f.metadata.num_row_groups):
        t = f.read_row_group(g, columns=["x", "y", "dm"], use_threads=False); x, y = (t[c].to_numpy().astype(np.int64) for c in "xy"); at = (x >> 18) << 14 | y >> 18; on = bits[at >> 3] >> (at & 7) & 1 > 0
        k.append((x[on] >> 32 - DOT) << DOT | y[on] >> 32 - DOT); w.append(t["dm"].to_numpy()[on])
    k, i = np.unique(np.concatenate(k), return_inverse=True); return k, np.bincount(i, weights=np.concatenate(w), minlength=len(k)).astype(np.float32)


def wet(con):
    """Which squares of zoom 14 touch the sea or a large lake, and which would hardly be seen if they were cut at the coast (afloat): most of their road lies in the water (bridges, causeways, tunnels), or they are on a narrow
    island, with at most a quarter land in the square and in the nine squares around it, and none of the four beside it mostly land: then it is the tip of a headland, and its road ends at the coast like the others there."""
    import pyarrow as pa, pyarrow.parquet as pq
    from borders import crossed
    f = OUT / "wet.parquet"
    if not f.exists():
        t0 = time.time(); ocean, lakes, coast = sea_of(con); water = [*ocean, *lakes]; shore = np.unique(np.concatenate([crossed(c) for c in np.array_split(coast, 200)])); del coast; bits = np.zeros(1 << 25, np.uint8); np.bitwise_or.at(bits, shore >> 3, (1 << (shore & 7)).astype(np.uint8)); np.save(Y.HOME / "tmp" / "shore.npy", bits)
        t = con.execute(f"select x::int x, y::int y, sum(dm)::float a from '{Y.HOME}/tiles14/world/[0-9]*.parquet' group by all").fetchnumpy(); x, y, a = (np.asarray(t.pop(c)) for c in "xya"); k = x << 14 | y; on = np.isin(k, shore); w = np.where(on, 0, a * in_sea(water, x, y, 14)); print(len(k), "squares,", int(on.sum()), "at a shore", round(time.time() - t0), "s", flush=True)
        with ProcessPoolExecutor(2) as ex: got = list(ex.map(by_the_shore, sorted(q.name for q in (Y.HOME / "points" / "world").glob("[0-9]*.parquet"))))
        p = np.concatenate([g[0] for g in got]); m = np.concatenate([g[1] for g in got]); del got; print(len(p), "places on roads there", round(time.time() - t0), "s", flush=True)
        X, Y_ = p >> DOT, p & (1 << DOT) - 1; up = DOT - 14; order = np.argsort(k); of = order[np.searchsorted(k, (X >> up) << 14 | Y_ >> up, sorter=order)]
        assert np.allclose(np.bincount(of, m, len(k))[on], a[on], rtol=1e-3), "the points are not those of the squares"
        w += np.bincount(of, m * in_sea(water, X, Y_, DOT), len(k)); del p, m, X, Y_, of, order
        q = on | (w > 0); x, y, a, w = x[q], y[q], a[q], w[q]; share = lambda q, steps: in_sea(water, ((x[q][:, None] << up) + np.tile(steps, len(steps))).ravel(), ((y[q][:, None] << up) + np.repeat(steps, len(steps))).ravel(), SAMPLE).reshape(-1, len(steps) ** 2).mean(1)
        up = SAMPLE - 14; n = 1 << up; most = np.flatnonzero(share(slice(None), np.arange(n, dtype=np.int32)) > .75); most = most[share(most, np.arange(-n, 2 * n, dtype=np.int32)) > .75]; near = np.repeat(most, 4); step = np.arange(n, dtype=np.int32)
        beside = in_sea(water, ((x[near][:, None] + np.tile([1, -1, 0, 0], len(most))[:, None] << up) + np.tile(step, n)).ravel(), ((y[near][:, None] + np.tile([0, 0, 1, -1], len(most))[:, None] << up) + np.repeat(step, n)).ravel(), SAMPLE).reshape(len(most), 4, n * n).mean(2); headland = (beside < 1 - MOSTLY).any(1); print(int(headland.sum()), "of", len(most), "are tips of headlands", flush=True); most = most[~headland]; afloat = w > a / 2; bridges = int(afloat.sum()); afloat[most] = True
        pq.write_table(pa.table({"x": x, "y": y, "road": a, "wet": w, "afloat": afloat}), f, compression="zstd"); (Y.HOME / "tmp" / "shore.npy").unlink(); print(len(x), "squares touch water,", bridges, "have most of their road in it,", int(afloat.sum()), "with those of narrow islands", round(time.time() - t0), "s", flush=True)
    t = pq.read_table(f); return tuple(t[c].to_numpy().astype(d) for c, d in (("x", np.int64), ("y", np.int64), ("road", float), ("afloat", bool)))


def mark(got, x, y, road, afloat):
    """Puts two bits into the words of the squares. 31: the square touches the sea or a large lake. 30: it is afloat, or most of its road is in such squares."""
    v = np.column_stack([road, road * afloat])
    for deep in range(Y.FINEST, Y.FINE - 1, -1):
        if deep < Y.FINEST: x, y, v = Y.add_up(x, y, v, 1)
        bits = np.uint32(1 << 31) | np.where(v[:, 1] > v[:, 0] / 2, np.uint32(1 << 30), np.uint32(0))
        for X, Y_, q in Y.packs(x, y, Y.FINE):
            at, side = (deep - Y.FINE + Y.COLORS_AT, X, Y_), (1 << Y.FINE) - 1; data = Y.gzip.decompress(got[at]); words, rest = np.frombuffer(data[:4 << 2 * Y.FINE], "<u4").copy(), data[4 << 2 * Y.FINE:]; i = (y[q] & side) << Y.FINE | x[q] & side
            assert (words[i] & 7).all() and not (words >> 30).any(); words[i] |= bits[q]; got[at] = Y.gz(words.tobytes() + rest)


def emptiness(km, land):
    """How little road there is around each square of zoom EVEN: 0 no reason to fade, or by EMPTY 1 to 3, the emptiest; and the same for the squares one zoom coarser. km, land: grids by y and x, of road and of land in km2.
    Km of road for each km2 of land, so that a small island is not taken for an empty country, in a square together with the eight around it, or for a coarser one its four and the twelve around them: by itself, a road through nothing would change its color at each village."""
    def around(g, wide):
        s = np.pad(np.pad(g, 1).cumsum(0).cumsum(1), ((1, 0), (1, 0))); return s[wide:, wide:] - s[:-wide, wide:] - s[wide:, :-wide] + s[:-wide, :-wide]
    of = lambda wide: sum((around(km, wide) < e * np.maximum(around(land, wide), 1)).astype(np.uint8) for e in EMPTY); return of(3), of(4)[::2, ::2]


def mark_little(got, con):
    """Puts how little road there is into the last two bits of the second array of the colors. Squares smaller than those of EVEN have the figure of the one in which they lie: one road through a square of 1 km is a lot for that square,
    and says nothing of the country around it."""
    t0, n = time.time(), 1 << EVEN; ocean, lakes, _ = sea_of(con); t = con.execute(f"select (x >> {14 - EVEN})::int x, (y >> {14 - EVEN})::int y, sum(dm) / 1e4 km from '{Y.HOME}/tiles14/world/[0-9]*.parquet' group by all").fetchnumpy()
    km = np.zeros((n, n)); km[t["y"], t["x"]] = t["km"]; near = np.pad(km > 0, 1); near = np.any([np.roll(near, (i, j), (0, 1)) for i in (-1, 0, 1) for j in (-1, 0, 1)], axis=0)[1:-1, 1:-1]; y, x = np.nonzero(near); up = LAND - EVEN; step = np.arange(1 << up)
    dry = 1 - in_sea(np.array([*ocean, *lakes], object), ((x[:, None] << up) + np.tile(step, 1 << up)).ravel(), ((y[:, None] << up) + np.repeat(step, 1 << up)).ravel(), LAND).reshape(-1, 1 << 2 * up).mean(1)
    land = np.zeros((n, n)); land[y, x] = dry * (40075.017 / n / np.cosh(np.pi * (1 - 2 * (y + .5) / n))) ** 2; even, coarse = emptiness(km, land)
    for name, g, on in ((EVEN, even, km > 0), (EVEN - 1, coarse, km.reshape(n // 2, 2, n // 2, 2).sum((1, 3)) > 0)): print("squares of zoom", name, int(on.sum()), "in country emptier than", {e: int((g[on] > k).sum()) for k, e in enumerate(EMPTY)}, round(time.time() - t0), "s", flush=True)
    for (z, X, Y_), data in list(got.items()):
        zoom = z - Y.COLORS_AT + Y.FINE
        if not Y.FINE <= zoom <= Y.FINEST or X >= 1 << z - Y.COLORS_AT: continue  # the tiles beside them say to which places the squares belong
        data = Y.gzip.decompress(data); side = 1 << Y.FINE; words, more = np.frombuffer(data[:4 * side * side], "<u4"), np.frombuffer(data[4 * side * side:], np.uint8).copy(); assert len(more) == side * side and not (more >> 6).any()
        g, up = coarse if zoom < EVEN else even, max(0, zoom - EVEN); at = g[((Y_ * side + np.arange(side)) >> up)[:, None], ((X * side + np.arange(side)) >> up)[None]].ravel(); got[z, X, Y_] = Y.gz(data[:4 * side * side] + (more | np.where(words & 7, at, 0).astype(np.uint8) << 6).tobytes())


def ashore(rows, ocean):
    """The shapes with their part of the sea, cut at the coast of the ocean that is drawn, so that the two fit."""
    tree = shapely.STRtree(ocean); out = []
    for k, n, g in rows:
        p = shapely.get_parts(g); a, b = tree.query(p, predicate="intersects"); left = [q.difference(shapely.union_all(ocean[b[a == i]])) if (a == i).any() else q for i, q in enumerate(p)]
        out.append((k, n, shapely.union_all([q for w in left for q in shapely.get_parts(w) if q.geom_type == "Polygon"])))
    return out


def tiles(con):
    t0 = time.time(); ocean, lakes, coast = sea_of(con); lands, states = (ashore(rows, ocean) for rows in shapes(con, "is_territorial")); print("shapes", round(time.time() - t0), "s", flush=True); tmp = Y.HOME / "tmp"; layers = []
    from_zoom = lambda g: max(0, min(DEEPEST, math.ceil(math.log2(max(1e-9, 720 / 512 / max(1e-6, g.bounds[2] - g.bounds[0], g.bounds[3] - g.bounds[1]))))))  # where a shore is 2 pixels long
    shore = lambda g: feature(g)[:-2] + f',"tippecanoe":{{"minzoom":{from_zoom(g)}}}}}\n'
    feature = lambda g, **p: f'{{"type":"Feature","properties":{json.dumps(p, ensure_ascii=False)},"geometry":{shapely.to_geojson(g)}}}\n'; get = lambda q: con.execute(q).fetchall(); of = lambda b: shapely.from_wkb(bytes(b))
    line = f"select is_disputed, ST_AsWKB(geometry) from '{OUT}/bounds.parquet' where class = 'land' and "
    for name, text in (("sea", map(feature, [*ocean, *lakes])), ("coast", map(shore, coast)), ("borders", (feature(of(g), **({"d": 1} if d else {})) for d, g in get(line + "subtype = 'country'"))), ("states", (feature(of(g)) for _, g in get(line + f"subtype = 'region' and country in {WITH_STATES}"))),
                       ("places", (feature(g, k=UNTIL_THEN.get(k, k)) for k, _, g in [*lands, *states])), ("towns", (feature(of(g), name=n, rank=r) for n, r, g in get(f"select NAME, SCALERANK::int, ST_AsWKB(geom) from st_read('{Y.EARTH}/ne_50m_populated_places/ne_50m_populated_places.shp')")))):
        f = tmp / f"overture-{name}.geojsonl"
        with open(f, "w") as o: o.writelines(text)
        layers += ["-L", f"{name}:{f}"]
    out = tmp / "outlines-overture.pmtiles"; subprocess.run(["tippecanoe", "-q", "-f", "-o", out, "-Z0", f"-z{DEEPEST}", "-r1", "-D11", "-d11", "-S4", "--simplification-at-maximum-zoom=2", "-t", tmp, *layers], check=True, env=os.environ | {"TIPPECANOE_MAX_THREADS": "3"}); return out


def pack(outlines, name, con):
    """The finished map file with other outlines."""
    file = Y.HOME / "page" / f"coverage-{name}.pmtiles"; got = {at: d for at, d in Y.all_tiles(Y.MmapSource(open(Y.HOME / "page" / "coverage.pmtiles", "rb"))) if at[0] >= Y.COLORS_AT}
    mark(got, *wet(con)); mark_little(got, con); got |= {at: Y.gz(Y.gzip.decompress(d)) for at, d in Y.all_tiles(Y.MmapSource(open(outlines, "rb")))}
    sizes = Y.save(got, file, "Road Commons coverage", "Overture Maps Foundation, OpenStreetMap contributors, Esri Community Maps contributors, geoBoundaries, Natural Earth", dict.fromkeys(("sea", "coast", "states", "borders", "places", "towns"), ()), Y.FINEST - Y.SMALL + Y.NUMBERS_AT)
    sha = hashlib.sha256(file.read_bytes()).hexdigest(); file = file.rename(file.with_name(f"coverage-{sha[:12]}.pmtiles"))  # as website/map_files.py names it
    print("KB of outlines by zoom", {z: round(n / 1000) for z, n in sorted(sizes.items()) if z < Y.COLORS_AT}, file.name, file.stat().st_size, "bytes, sha256", sha)


if __name__ == "__main__":
    con = duckdb.connect(config={"geometry_minimum_shredding_size": -1}); con.execute("load spatial; set threads=3; set memory_limit='2GB'; set enable_progress_bar=false")
    if sys.argv[1] == "fetch": fetch()
    elif sys.argv[1] == "tiles": pack(tiles(con), "overture", con)
    else: pack(Y.HOME / "tmp" / "outlines-overture.pmtiles", "overture", con)  # "squares": the outlines as they were made last
