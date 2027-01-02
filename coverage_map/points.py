"""Step 2: a point for every 50 m of Overture road, kept on disk, so that a new attribute needs no new download.

uv run --no-project --with pyarrow,pyyaml,numpy,numba,shapely python coverage_map/points.py world
uv run --no-project --with pyarrow,pyyaml,numpy,numba,shapely python coverage_map/points.py florida-georgia netherlands-germany east-africa

Reads  Overture transportation, type segment, from its public bucket (only the columns class and geometry), without an account
Writes $COVERAGE_MAP/points/<area>/<file>.parquet (x, y, turn, class, dm) and <file>.json with the km of every class, also of those left out
"""
import json, pathlib, sys, time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
import numpy as np, pyarrow as pa, pyarrow.compute as pc, pyarrow.fs as fs, pyarrow.parquet as pq, shapely
import geo
sys.path+= [str(pathlib.Path(__file__).resolve().parent.parent)]
from rst import places  # noqa: E402

RELEASE = "2026-12-16.0"
BUCKET = f"overturemaps-us-west-2/release/{RELEASE}/theme=transportation/type=segment"
HOME = places.folder("COVERAGE_MAP")
MAIN = ["motorway", "trunk", "primary", "secondary", "tertiary"]
CLASSES = MAIN + ["unclassified", "residential", "living_street"]  # service roads, tracks, paths and "unknown" are left out
AREAS = {"florida-georgia": (-87.7, 24.3, -80.7, 35.05), "netherlands-germany": (3.2, 50.7, 10.0, 53.7), "east-africa": (28.8, -5.0, 42.0, 5.0),
         "tokyo": (139.3, 35.4, 140.0, 35.9)}
STEP = 50.0
QUIET = places.folder("RST_QUIET")


def store(): return fs.S3FileSystem(anonymous=True, region="us-west-2")


def groups(meta, box):
    """Row groups whose box touches the area."""
    if box is None: return list(range(meta.num_row_groups))
    at = {meta.row_group(0).column(i).path_in_schema: i for i in range(meta.num_columns)}; out = []
    for g in range(meta.num_row_groups):
        s = lambda k: meta.row_group(g).column(at[f"bbox, {k}"] if f"bbox, {k}" in at else at[f"bbox.{k}"]).statistics
        if s("xmin").min <= box[2] and s("xmax").max >= box[0] and s("ymin").min <= box[3] and s("ymax").max >= box[1]: out.append(g)
    return out


def walked(path, meta, want, box, more=()):
    """For each row group with roads in the area: its rows (all road classes, with the columns `more`), and geo.walk of them. Every step that needs the same points in the same order reads them here."""
    s3 = store()
    def read(g):
        for tries in range(4):
            try: return pq.ParquetFile(path, filesystem=s3, metadata=meta, pre_buffer=True).read_row_group(g, columns=["subtype", "class", "geometry", *more], use_threads=False)
            except OSError:
                if tries == 3: raise
                time.sleep(5 * (tries + 1))
    with ThreadPoolExecutor(3) as ex:
        waiting = []
        for g in want + [None] * 3:
            waiting.append(ex.submit(read, g) if g is not None else None)
            if len(waiting) <= 3 or (f := waiting.pop(0)) is None: continue
            t = f.result(); t = t.filter(pc.equal(t["subtype"], "road")).combine_chunks()
            if not len(t): continue
            geom = shapely.from_wkb(t["geometry"].combine_chunks().to_numpy(zero_copy_only=False))
            if box is not None:
                k = shapely.intersects(geom, shapely.box(*box)); t, geom = t.filter(pa.array(k)).combine_chunks(), geom[k]
                if not len(geom): continue
            kind, c, (off,) = shapely.to_ragged_array(geom); yield t, geo.walk(c[:, :2], off.astype(np.int64), STEP, 12.0)


def numbers(t):
    """The class of each row as its place in CLASSES, 255 for the classes that are left out."""
    names, which = np.unique(np.asarray(t["class"].to_pylist(), dtype=object).astype(str), return_inverse=True)
    return np.array([CLASSES.index(a) if a in CLASSES else 255 for a in names], np.uint8)[which], names, which


def one_file(job):
    path, area, box = job; out = HOME / "points" / area / (pathlib.Path(path).name.split("-")[1] + ".parquet")
    if out.with_suffix(".json").exists(): return path, 0, 0.0
    while QUIET.exists(): time.sleep(20)
    pa.set_cpu_count(1); meta = pq.ParquetFile(path, filesystem=store()).metadata; want = groups(meta, box); km, n, writer = {}, 0, None
    for t, (x, y, d, m, line, total) in walked(path, meta, want, box):
        number, names, which = numbers(t); number = number[line]; keep = number < 255
        for a, v in zip(names, np.bincount(which, weights=total)): km[a] = km.get(a, 0) + v / 1000
        row = pa.table({"x": x[keep], "y": y[keep], "turn": d[keep], "class": number[keep], "dm": np.rint(m[keep] * 10).astype(np.uint16)}); n += len(row)
        if writer is None: out.parent.mkdir(parents=True, exist_ok=True); writer = pq.ParquetWriter(out, row.schema, compression="zstd", use_dictionary=["class"], column_encoding={"x": "DELTA_BINARY_PACKED", "y": "DELTA_BINARY_PACKED"})
        if len(row): writer.write_table(row, row_group_size=len(row))
    if writer: writer.close()
    if want: out.parent.mkdir(parents=True, exist_ok=True); out.with_suffix(".json").write_text(json.dumps({"file": path, "groups": len(want), "km": km}))
    return path, n, sum(km.values())


def main(areas):
    files = sorted(f.path for f in store().get_file_info(fs.FileSelector(BUCKET)) if f.size)
    for area in areas:
        t = time.time(); box = AREAS.get(area) if area != "world" else None
        with ProcessPoolExecutor(3) as ex:
            for i, (p, n, km) in enumerate(ex.map(one_file, [(f, area, box) for f in files])):
                if n: print(area, i, n, round(km), "km", round(time.time() - t), "s", flush=True)


if __name__ == "__main__": main(sys.argv[1:])
