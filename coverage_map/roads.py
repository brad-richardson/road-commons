"""A trial, to judge whether it is worth the size: the Overture roads of one area as lines, each covered or not (at least half of its points).

uv run --no-project --with pyarrow,numpy,numba,shapely python coverage_map/roads.py florida-georgia "Florida and Georgia"
Writes $COVERAGE_MAP/page/roads-<area>.pmtiles (needs tippecanoe) and names it in page/coverage.json
"""
import json, os, subprocess, sys
import numpy as np, pyarrow.compute as pc, pyarrow.parquet as pq, shapely
import geo, match, points

HOME = match.HOME


def main(area, name):
    s3 = points.store(); box = points.AREAS[area]; S = [np.load(HOME / "strokes" / f"{n}.npy", mmap_mode="r") for n in ("key", "xy", "bits")]; tmp = HOME / "tmp" / f"{area}.geojsonl"; n = km = 0
    with open(tmp, "w") as o:
        for f in sorted((HOME / "points" / area).glob("[0-9]*.parquet")):
            path = json.loads(f.with_suffix(".json").read_text())["file"]; meta = pq.ParquetFile(path, filesystem=s3).metadata
            for g in points.groups(meta, box):
                t = pq.ParquetFile(path, filesystem=s3, metadata=meta, pre_buffer=True).read_row_group(g, columns=["subtype", "class", "geometry"]); t = t.filter(pc.and_(pc.equal(t["subtype"], "road"), pc.is_in(t["class"], points.pa.array(points.CLASSES)))).combine_chunks()
                if not len(t): continue
                geom = shapely.from_wkb(t["geometry"].combine_chunks().to_numpy(zero_copy_only=False)); keep = shapely.intersects(geom, shapely.box(*box)); geom = geom[keep]; cls = np.array([points.CLASSES.index(c) for c in t["class"].to_pylist()])[keep]
                if not len(geom): continue
                _, c, (off,) = shapely.to_ragged_array(geom); x, y, d, m, line, total = geo.walk(c[:, :2], off.astype(np.int64), points.STEP, 12.0); P, b = match.strokes_near(S, x, y)
                hit = geo.near(x, y, d, P, b, np.array([match.NEAR, match.WIDE]), 43); hit = np.where(cls[line] < match.DIVIDED, hit[:, 1], hit[:, 0]); size = np.bincount(line, minlength=len(geom)); bits = np.zeros(len(geom), int)
                for k, bit in enumerate((0, 2)): bits |= (np.bincount(line, weights=(hit >> bit) & 1, minlength=len(geom)) * 2 >= np.maximum(size, 1)).astype(int) << k
                for j, k, q in zip(shapely.to_geojson(shapely.set_precision(shapely.force_2d(geom), 1e-6, mode="pointwise")), cls, bits):
                    big = int(k < 5); o.write(f'{{"type":"Feature","tippecanoe":{{"minzoom":{9 if big else 11}}},"properties":{{"c":{q},"m":{big}}},"geometry":{j}}}\n')
                n += len(geom); km += total.sum() / 1000
    out = HOME / "page" / f"roads-{area}.pmtiles"
    subprocess.run(["tippecanoe", "-q", "-f", "-o", out, "-Z9", "-z12", "-l", "roads", "--coalesce", "--reorder", "-S6", "--no-tile-size-limit", "--no-feature-limit", "-t", HOME / "tmp", tmp], check=True, env=os.environ | {"TIPPECANOE_MAX_THREADS": "3"}); tmp.unlink()
    print(n, "roads", round(km), "km", round(out.stat().st_size / 1e6, 1), "MB", round(out.stat().st_size / km), "bytes a km")
    p = HOME / "page" / "coverage.json"
    if p.exists(): p.write_text(json.dumps(json.loads(p.read_text()) | {"roads": {"file": out.name, "name": name}}, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__": main(*sys.argv[1:])
