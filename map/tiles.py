"""Step 3 of the map: vector tiles for the local page, one file per theme.

uv run --no-project --with duckdb,shapely,numpy python map/tiles.py [limits volumes]        (needs tippecanoe: brew install tippecanoe)

Zoom 0 to 8 is a drawing: lines on a grid of 1.5 pixels, each stroke once, a real limit above a default, only the colour class in it.
Zoom 9 to 12 holds the roads themselves with value (v), kind (k), class (c) and source (s, the number in sources.json).
A source with a second unit (passenger car units in some African countries) gets a second number, after all the others.
Writes $RST_MAP/page/<theme>.pmtiles and page/sources.json.
"""
import gzip, json, os, pathlib, subprocess, sys, time
import duckdb, numpy as np, shapely
from grid import layers, snap
from lines import KINDS, MAP, QUIET
import rst  # noqa: E402, F401  GDAL asks no host by itself (rst/offline.py)

LEVELS = {2: (0, 2), 4: (3, 4), 6: (5, 6), 8: (7, 8)}      # grid made for zoom: used for zooms
ENV = os.environ | {"TIPPECANOE_MAX_THREADS": "3"}


def low(theme, files, out):
    con = duckdb.connect(config={"geometry_minimum_shredding_size": -1}); con.execute("load spatial; set threads=2; set memory_limit='1500MB'")
    with open(out, "w") as fh:
        for z, (a, b) in LEVELS.items():
            n = 2 ** z * 512 / 1.5; parts = []
            grid = lambda lon, lat: ((lon + 180) / 360 * n, (1 - np.arcsinh(np.tan(np.radians(np.clip(lat, -85, 85)))) / np.pi) / 2 * n)
            for f in files:
                cur = con.execute(f"select class, kind, ST_AsWKB(geometry) from '{f}'")
                while rows := cur.fetchmany(200000):
                    cls = np.array([r[0] for r in rows], np.int32); kind = np.array([r[1] for r in rows])
                    parts.append(snap(shapely.from_wkb([bytes(r[2]) for r in rows]), layers(theme, kind, cls), grid))
                    if len(parts) > 12: parts = [np.unique(np.vstack(parts), axis=0)]
            s = np.unique(np.vstack(parts), axis=0); s = s[np.lexsort((-s[:, 0], s[:, 4], s[:, 3], s[:, 2], s[:, 1]))]
            s = s[np.r_[True, (s[1:, 1:] != s[:-1, 1:]).any(axis=1)]]                    # the highest class wins where strokes are the same
            s = s[np.abs(s[:, 3] - s[:, 1]) < n / 3]; print(theme, "zoom", a, "to", b, len(s), "strokes", flush=True)
            for layer in np.unique(s[:, 0]):
                q = s[s[:, 0] == layer][:, 1:].astype(float); dot = (q[:, 0] == q[:, 2]) & (q[:, 1] == q[:, 3]); q[dot, 2] += .6
                lon = q[:, [0, 2]] / n * 360 - 180; lat = np.degrees(np.arctan(np.sinh(np.pi * (1 - 2 * q[:, [1, 3]] / n))))
                g = shapely.get_parts(shapely.line_merge(shapely.multilinestrings(shapely.linestrings(np.stack([lon, lat], axis=2)))))
                for t in shapely.to_geojson(shapely.set_precision(g, 1e-5, mode="pointwise")):
                    fh.write(f'{{"type":"Feature","tippecanoe":{{"minzoom":{a},"maxzoom":{b}}},"properties":{{"c":{layer}}},"geometry":{t}}}\n')


def high(theme, files, number, out):
    con = duckdb.connect(config={"geometry_minimum_shredding_size": -1}); con.execute(f"load spatial; set threads=3; set memory_limit='3GB'; set geometry_always_xy=true; set preserve_insertion_order=false; set temp_directory='{MAP}/tmp'")
    real = "case when kind <= 2 then class + 1 else 0 end" if theme == "limits" else "case when kind = 4 then 0 else class + 1 end"
    con.execute("copy (" + " union all ".join(f"select round(v, 1)::double as v, kind::int as k, ({real})::int as c, (case unit {' '.join(f"when '{u}' then {n}" for (i, u), n in number.items() if i == f.stem)} end)::int as s, geometry from '{f}'" for f in files)
                + f") to '{out}' (format gdal, driver 'FlatGeobuf', layer_creation_options 'SPATIAL_INDEX=NO', srs 'EPSG:4326')")


def run(*a):
    print(" ".join(map(str, a))[:300], flush=True); subprocess.run([str(x) for x in a], check=True, env=ENV, stderr=subprocess.STDOUT, stdout=open(MAP / "tmp" / "tippecanoe.log", "a"))


def clean(path, theme):
    """tile-join writes its command lines, with the folders of this computer, into the file. Keeps what a map needs (PMTiles 3: place and length of the metadata at bytes 24 and 32, compression at 97)."""
    with open(path, "r+b") as f:
        head = f.read(127); at, n = (int.from_bytes(head[i:i + 8], "little") for i in (24, 32)); packed = head[97] == 2
        f.seek(at); old = f.read(n); old = json.loads(gzip.decompress(old) if packed else old)
        new = {"name": theme, "format": "pbf", "type": "overlay", "description": "open speed limits and traffic volumes; the credit line of each source is in sources.json", "vector_layers": old["vector_layers"]}
        new = json.dumps(new).encode(); new = gzip.compress(new, mtime=0) if packed else new
        if len(new) > n: raise SystemExit(f"{path}: the new metadata does not fit")
        f.seek(at); f.write(new.ljust(n, b"\0")); f.seek(32); f.write(len(new).to_bytes(8, "little"))


def main(themes):
    made = json.loads((MAP / "geometry" / "sources.json").read_text()); drawn = made["drawn"]; con = duckdb.connect(config={"geometry_minimum_shredding_size": -1})
    units = {k: [u for u, in con.execute(f"select unit from '{MAP}/geometry/{k}.parquet' group by 1 order by count(*) desc").fetchall()] for k in drawn}
    ids = [(i, 0) for i in sorted({k.split("/")[1] for k in drawn})]; ids += [(k.split("/")[1], n) for k, u in sorted(units.items()) for n in range(1, len(u))]
    entry = lambda i, n, t: {k: drawn[f"{t}/{i}"][k] for k in ("title", "publisher", "credit", "licence", "licence_url", "page", "km")} | {"unit": units[f"{t}/{i}"][n]}
    page, tmp = MAP / "page", MAP / "tmp"; page.mkdir(exist_ok=True)
    (page / "sources.json").write_text(json.dumps({"kinds": KINDS, "waiting": len(set(made.get("waiting", [])) - {i for i, _ in ids}), "sources": [{"id": i} | {t: entry(i, n, t) for t in ("limits", "volumes") if len(units.get(f"{t}/{i}", [])) > n} for i, n in ids]}, ensure_ascii=False))
    for theme in themes:
        files = [f for f in sorted((MAP / "geometry" / theme).glob("*.parquet")) if not f.name.startswith(".") and f"{theme}/{f.stem}" in drawn]
        number = {(i, units[f"{theme}/{i}"][n]): j for j, (i, n) in enumerate(ids) if len(units.get(f"{theme}/{i}", [])) > n}
        while QUIET.exists(): time.sleep(20)
        t = time.time(); low(theme, files, tmp / f"{theme}-low.geojsonl"); print("low", round(time.time() - t), "s", flush=True)
        run("tippecanoe", "-f", "-o", tmp / f"{theme}-low.mbtiles", "-l", theme, "-Z0", "-z8", "-P", "-T", "c:int", "--no-line-simplification", "--no-tile-size-limit", "--no-feature-limit", "--no-tile-stats", "-t", tmp, tmp / f"{theme}-low.geojsonl")
        while QUIET.exists(): time.sleep(20)
        high(theme, files, number, tmp / f"{theme}.fgb"); print("high read", round(time.time() - t), "s", flush=True)
        run("tippecanoe", "-f", "-o", tmp / f"{theme}-high.mbtiles", "-l", theme, "-Z9", "-z12", "--simplification=4", "--drop-smallest-as-needed", "--maximum-tile-bytes=1500000", "--no-feature-limit", "--no-tile-stats", "-t", tmp, tmp / f"{theme}.fgb")
        run("tile-join", "-f", "-o", page / f"{theme}.pmtiles", "--no-tile-size-limit", "--no-tile-stats", tmp / f"{theme}-low.mbtiles", tmp / f"{theme}-high.mbtiles")
        clean(page / f"{theme}.pmtiles", theme)
        for n in (f"{theme}-low.geojsonl", f"{theme}-low.mbtiles", f"{theme}.fgb", f"{theme}-high.mbtiles"): (tmp / n).unlink()
        print(theme, "done", round(time.time() - t), "s", (page / f"{theme}.pmtiles").stat().st_size // 2**20, "MiB", flush=True)


if __name__ == "__main__": main(sys.argv[1:] or ["limits", "volumes"])
