"""Step 2 of the map of single roads: the lines of a place from step 1 as PMTiles, and what they weigh. join.py puts the places together.

uv run --no-project --with pmtiles,duckdb,pyyaml,numpy,numba,shapely,pyarrow python street_map/pack.py US-MA      makes $STREET_MAP/places/<place>.pmtiles
uv run --no-project --with pmtiles,duckdb,pyyaml,numpy,numba,shapely,pyarrow python street_map/pack.py --weigh <file>...     size by zoom, and the largest tiles

Junctions stay joined and lines lie about half a meter off at most: decided on the size trial of 2026-12-24. No tile drops a road: where one gets too heavy, FROM_ZOOM in shapes.py is the way, not tippecanoe's dropping.
"""
import collections, os, pathlib, subprocess, sys, time

import lighter, shapes

ZOOMS = (7, 14)
SHAPE = ["-S4", "--simplification-at-maximum-zoom=1", "--no-simplification-of-shared-nodes"]


def weigh(*paths):
    """{zoom: tiles, MB, KB of the largest, KB that 9 in 10 tiles stay under, and where the largest is}"""
    from pmtiles.reader import MmapSource, all_tiles
    sizes = collections.defaultdict(list)
    for path in paths:
        with open(path, "rb") as f:
            for zxy, data in all_tiles(MmapSource(f)): sizes[zxy[0]].append((len(data), zxy))
    return {z: {"tiles": len(s), "MB": round(sum(n for n, _ in s) / 1e6, 2), "largest_KB": round(max(s)[0] / 1e3), "nine_in_ten_under_KB": round(sorted(s)[int(0.9 * (len(s) - 1))][0] / 1e3), "largest": "/".join(map(str, max(s)[1]))} for z, s in sorted(sizes.items())}


def main(place):
    home, t0 = shapes.folder(), time.time(); out = home / "places"; out.mkdir(exist_ok=True)
    made, file = home / "lines" / place, out / f"{place}.pmtiles"; file.unlink(missing_ok=True); layers = [l for l in shapes.THEMES.values() if (made / f"{l}.geojsonl").exists() and (made / f"{l}.geojsonl").stat().st_size]
    if not layers: return
    subprocess.run(["tippecanoe", "-q", "-f", "-P", "-o", file, f"-Z{ZOOMS[0]}", f"-z{ZOOMS[1]}", *SHAPE, "-r1", "--no-tile-size-limit", "--no-feature-limit", "-t", home / "tmp", *(x for l in layers for x in ("-L", f"{l}:{made / f'{l}.geojsonl'}"))],
                   check=True, env=os.environ | {"TIPPECANOE_MAX_THREADS": os.environ.get("STREET_THREADS", "4")})
    print(file, lighter.in_place(file), round(time.time() - t0), "s", flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "--weigh":
        for z, x in weigh(*map(pathlib.Path, sys.argv[2:])).items(): print(z, x)
    else: main(sys.argv[1])
