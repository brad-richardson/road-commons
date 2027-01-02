"""What lies under single roads: the shore and the borders in detail from zoom 8, in the place of the outlines of coverage_map/outlines.py, which are made for zoom 7 (shore and borders there are up to 280 m off, measured in New England and the Netherlands).

COVERAGE_MAP=<folder with overture_outlines> uv run --no-project --with pmtiles,duckdb,shapely,pyyaml,numpy,numba,pyarrow python street_map/ground.py                       the world: $STREET_MAP/tiles/ground-<part of its hash>.pmtiles, cut like the roads and named in streets.json
COVERAGE_MAP=<folder with overture_outlines> uv run --no-project --with pmtiles,duckdb,shapely,pyyaml,numpy,numba,pyarrow python street_map/ground.py -74 40.7 -69.4 43.3     only a box, for a trial. Outside it no sea is drawn from zoom 8 on

Overture's ocean, lakes, reservoirs and the rivers and canals that have a width (waters.py fetches them), as they are, and its borders of countries and of the states that the coarse map has too. It follows the release of Overture, not the edition: it is made again when RELEASE in coverage_map/pyramid.py changes.
Each zoom is made by itself, with what is large enough to be seen there (SEEN): the waters are joined with the ocean, so with two sizes in one shape a line would cross each river where a narrow part begins.
"""
import functools, json, os, resource, subprocess, sys, time
from concurrent.futures import ProcessPoolExecutor

import duckdb, numpy as np, shapely

import join, shapes
sys.path[:0] = [str(shapes.ROOT / "coverage_map")]
from outlines import EMPTY, EVEN, WITH_STATES  # noqa: E402

ZOOMS = (8, 12)
# by zoom: km2 of the smallest lake, and meters across of the narrowest river or canal; Overture cuts rivers into pieces, so their area says nothing. 200 m are a pixel at zoom 8 in Paris. LONELY is for country with hardly a road, where most lakes of the world lie. The coarse map has lakes from 1,000 km2
SEEN = {8: (10, 200), 9: (3, 150), 10: (1, 100), 11: (0.5, 60), 12: (0.2, 40)}
LONELY = {z: (30, 1000) for z in SEEN}
ROUGH = 5  # and there, where a whole cell is so, the shore is told this many times less closely: 5 m at zoom 12. Most of the world's shore lies there, in the Arctic and in Patagonia
CELL, LAP, FINE = 2, 0.002, 0.00001  # degrees: the ocean is joined in cells that overlap by 200 m, so that no gap opens between them, and points under a meter from their line are left out at zoom 12, which tells 2.4 m apart, and twice as much at each zoom before
LAYERS = ("sea", "coast", "lakes")
SRC = shapes.places.folder("COVERAGE_MAP") / "overture_outlines"
WORLD = (-180, -85, 180, 85)


def connect(memory, threads=1):
    con = duckdb.connect(config={"geometry_minimum_shredding_size": -1}); con.execute(f"load spatial; set enable_progress_bar=false; set threads={threads}; set memory_limit='{memory}GB'; set temp_directory='{shapes.folder()}/tmp/ground'"); return con


def polygons(g): p = shapely.get_parts(shapely.make_valid(g)); p = shapely.get_parts(p); return p[shapely.get_dimensions(p) == 2]


def lines(name, geoms, **more): return "".join(f'{{"type":"Feature","properties":{json.dumps(more)},"geometry":{shapely.to_geojson(g)}}}\n' for g in geoms)


def across(g, lat):
    """km2 of shapes, and their width in meters: that of the rectangle with the same area and outer edge. So a short piece of a river, cut at two bridges, is as wide as a long one, and islands and the piers of bridges do not make it narrower."""
    xy, i = shapely.get_coordinates(g, return_index=True); flat = shapely.set_coordinates(np.array(g, object), xy * np.c_[111.2 * np.cos(np.radians(lat))[i], np.full(len(i), 111.2)]); a = shapely.area(flat); parts, of = shapely.get_parts(flat, return_index=True); parts, k = shapely.get_parts(parts, return_index=True); of = of[k]
    half = np.bincount(of, np.nan_to_num(shapely.length(shapely.get_exterior_ring(parts))), len(flat)) / 2; return a, 500 * (half - np.sqrt(np.maximum(half ** 2 - 4 * a, 0)))


def lined(g): g = shapely.get_parts(shapely.get_parts(g)); return g[(shapely.get_dimensions(g) == 1) & ~shapely.is_empty(g)]


def shores(whole, cell, wide):
    """The shore of joined waters, as lines within the cell. Where the piece itself ends is no shore. Only the rings that reach the edges are cut, which is slow."""
    rings = lined(shapely.boundary(whole)); shapely.prepare(cell); inner = shapely.contains_properly(cell, rings); rest = rings[~inner]
    if len(rest): rest = lined(shapely.intersection(shapely.difference(rest, shapely.boundary(wide).buffer(1e-9)), cell))
    return [*rings[inner], *(lined(shapely.line_merge(shapely.multilinestrings(rest))) if len(rest) else ())]


@functools.cache
def roads():
    """km of road for each km2 around each square of zoom EVEN, as an array [x, y]: in the square or in the nine around it, whichever is more. All roads of Overture, not only those with data."""
    t = connect(2, 2).execute(f"select (x >> {14 - EVEN})::int as i, (y >> {14 - EVEN})::int as j, sum(dm) / 10000 as km from '{SRC.parent}/tiles14/world/[0-9]*.parquet' group by all").fetchnumpy(); n = 2 ** EVEN; km = np.zeros((n + 2, n + 2)); km[t["i"] + 1, t["j"] + 1] = t["km"]
    nine = sum(np.roll(km, (a, b), (0, 1)) for a in (-1, 0, 1) for b in (-1, 0, 1)) / 9; side = 40075 / n / np.cosh(np.pi * (1 - 2 * (np.arange(n) + 0.5) / n)); return np.maximum(km, nine)[1:-1, 1:-1] / side ** 2


def lonely(lon, lat):
    """Whether places lie in nearly empty country, by the last step of the pale squares."""
    n = 2 ** EVEN; at = lambda v: np.clip(v * n, 0, n - 1).astype(int); return roads()[at((lon + 180) / 360), at((1 - np.arcsinh(np.tan(np.radians(np.clip(lat, -85, 85)))) / np.pi) / 2)] < EMPTY[-1]


def row(job):
    """The ocean and the other waters of one row of cells from west to east, as three files for each zoom: their shapes, their shore, and the lakes that touch nothing, whose shape is their shore too, so it is there only once. What touches is joined, so no line is drawn where a harbor meets the ocean or one piece of a river the next."""
    south, west, east, low, high, tmp = job; con = connect(2); files = {(n, z): tmp / f"{n}.{z}.{south}.geojsonl" for n in LAYERS for z in SEEN}; to = {k: open(f, "w") for k, f in files.items()}
    here = f"bbox.ymin < {south + CELL + LAP} and bbox.ymax > {south - LAP}"
    con.execute(f"create temp table ocean as select ST_AsWKB(geometry) as shape, bbox from '{SRC}/ocean.parquet' where {here}")
    con.execute(f"create temp table waters as select ST_AsWKB(geometry) as shape, bbox, subtype in ('river', 'canal') as river from '{shapes.folder()}/waters/*.parquet' where {here} and km2 > 0")
    for x in range(int(west // CELL) * CELL, int(-(-east // CELL)) * CELL, CELL):
        cell = shapely.box(max(x, west), max(south, low), min(x + CELL, east), min(south + CELL, high)); wide = shapely.box(max(x - LAP, -180), south - LAP, min(x + CELL + LAP, 180), south + CELL + LAP); a, b, c, d = wide.bounds
        got = lambda what, table: con.execute(f"select {what} from {table} where bbox.xmin < {c} and bbox.xmax > {a} and bbox.ymin < {d} and bbox.ymax > {b}").fetchall(); shape = lambda rows: shapely.make_valid(shapely.from_wkb([bytes(r[0]) for r in rows]))
        i, j = np.meshgrid(np.arange(x, x + CELL, 0.1) + 0.05, np.arange(south, south + CELL, 0.1) + 0.05); rough = ROUGH if lonely(i.ravel(), j.ravel()).all() else 1
        ocean, others = got("shape", "ocean"), got("shape, river", "waters")
        sea = polygons(shapely.union_all(polygons(shapely.intersection(shape(ocean), wide)))) if ocean else np.empty(0, object); g, seen, alone = np.empty(0, object), {z: np.empty(0, bool) for z in SEEN}, np.empty(0, bool)
        if others:
            g, river = shape(others), np.array([r[1] for r in others]); box = shapely.bounds(g); x_, y_ = (box[:, 0] + box[:, 2]) / 2, (box[:, 1] + box[:, 3]) / 2; km2, m = across(g, y_); far = lonely(x_, y_)
            shapely.prepare(cell); alone = shapely.contains_properly(cell, g); i, j = shapely.STRtree(g).query(g, predicate="intersects"); i, j = i[i != j], j[i != j]; alone[i] = False  # touches nothing: as it is
            for z in SEEN:
                least, narrow = (np.where(far, LONELY[z][k], SEEN[z][k]) for k in (0, 1)); seen[z] = np.where(river, m >= narrow, km2 >= least)
                seen[z][j[(seen[z] & river)[i] & (river & (m >= narrow / 2))[j]]] = True  # a somewhat narrower piece beside one that shows: else a river near the limit would come and go
            if len(sea): alone[shapely.STRtree(g).query(sea, predicate="intersects")[1]] = False
            shapely.prepare(wide); cut = ~shapely.contains_properly(wide, g); g[cut] = shapely.intersection(g[cut], wide)
        was = whole = shore = None
        for z in SEEN:
            now, fine = seen[z] & ~alone, rough * FINE * 2 ** (ZOOMS[1] - z)
            if was is None or (now != was).any(): whole = polygons(shapely.union_all([*sea, *polygons(g[now])])) if now.any() else sea; shore = shores(whole, cell, wide); was = now
            for n, what in (("sea", whole), ("coast", shore), ("lakes", polygons(g[seen[z] & alone]))): to[n, z].write(lines(n, shapely.simplify(what, fine)))
    for f in to.values(): f.close()
    return files


def tiles(new, files, tmp, zooms=ZOOMS):
    """The files {layer: file} as tiles, and away with them. Each zoom before the last is made as much simpler as where tippecanoe makes all of them in one go. None where there is nothing: without a file tippecanoe would wait for one to be typed."""
    if there := {n: f for n, f in files.items() if f.stat().st_size}:
        subprocess.run(["tippecanoe", "-q", "-f", "-P", "-o", new, f"-Z{zooms[0]}", f"-z{zooms[1]}", "-S3", f"--simplification-at-maximum-zoom={1 if zooms[1] == ZOOMS[1] else 3}", "-r1", "--no-tile-size-limit", "--no-feature-limit", "-t", tmp, *(x for n, f in there.items() for x in ("-L", f"{n}:{f}"))],
                       check=True, env=os.environ | {"TIPPECANOE_MAX_THREADS": os.environ.get("STREET_THREADS", "1")})
    for f in files.values(): f.unlink()
    return new if there else None


def band(job):
    """One row of cells as tiles, a file for each zoom. The shapes of all rows together would fill 70 GB."""
    t0, south, tmp = time.time(), job[0], job[-1]; files = row(job); made = [tiles(tmp / f"water.{z}.{south}.pmtiles", {n: files[n, z] for n in LAYERS}, tmp, (z, z)) for z in SEEN]
    print(south, round(sum(f.stat().st_size for f in made if f) / 1e6, 1), "MB", round(time.time() - t0), "s", flush=True); return [f for f in made if f]


ABOUT = {"name": "Road Commons shore and borders", "attribution": "Overture Maps Foundation, OpenStreetMap contributors, Esri Community Maps contributors, geoBoundaries", "vector_layers": [{"id": l, "fields": {}} for l in (*LAYERS, "borders", "states")]}


def main(*box):
    whole = not box; box = box or WORLD; home, t0 = shapes.folder(), time.time(); out, tmp = home / "tiles", home / "tmp"; out.mkdir(exist_ok=True); tmp.mkdir(exist_ok=True)
    jobs = [(s, box[0], box[2], box[1], box[3], tmp) for s in range(int(box[1] // CELL) * CELL, int(-(-box[3] // CELL)) * CELL, CELL)]
    with ProcessPoolExecutor(int(os.environ.get("STREET_WORKERS", 5))) as ex: news = [f for fs in ex.map(band, sorted(jobs, key=lambda j: -j[0])) for f in fs]  # the north has the most water, so it does not come last
    con, here = connect(6, 4), f"bbox.xmin < {box[2]} and bbox.xmax > {box[0]} and bbox.ymin < {box[3]} and bbox.ymax > {box[1]}"; get = lambda sql: [shapely.from_wkb(bytes(r[-1])) for r in con.execute(sql).fetchall()]
    for name, what in (("borders", "subtype = 'country'"), ("states", f"subtype = 'region' and country in {WITH_STATES}")):
        with open(tmp / f"{name}.all.geojsonl", "w") as f:
            for d in (False, True): f.write(lines(name, shapely.simplify(np.array(get(f"select ST_AsWKB(geometry) from '{SRC}/bounds.parquet' where class = 'land' and {what} and coalesce(is_disputed, false) = {d} and {here}"), object), FINE), **({"d": 1} if d else {})))
    news += filter(None, [tiles(tmp / "borders.pmtiles", {n: tmp / f"{n}.all.geojsonl" for n in ("borders", "states")}, tmp)]); print("tiles of", len(jobs), "rows", round(time.time() - t0), "s", flush=True)
    resource.setrlimit(resource.RLIMIT_NOFILE, (4096, resource.getrlimit(resource.RLIMIT_NOFILE)[1]))  # a file for each row and zoom is open at once
    told_, about = join.write(news, out, "ground", about=ABOUT, zooms=ZOOMS), out / "streets.json"
    for f in news: f.unlink()
    told = json.loads(about.read_text(encoding="utf-8")) if about.exists() else {}; told["ground"] = {"files": told_, "box": box, "zooms": ZOOMS}
    about.write_text(json.dumps(told, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8"); print([f["name"] for f in told_], round(sum(f["bytes"] for f in told_) / 1e6, 1), "MB", "for the world" if whole else "for a box", round(time.time() - t0), "s")


if __name__ == "__main__": main(*map(float, sys.argv[1:5]))
