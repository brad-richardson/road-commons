"""Fetches the rivers and lakes that have an area from Overture's public bucket, for ground.py. Without an account; about 26 GB pass through, for each part of the files has some large water, and about a quarter stays.

STREET_MAP=<folder> uv run --no-project --with pyarrow,numpy,shapely,duckdb,pyyaml python street_map/waters.py       $STREET_MAP/waters/{00..}.parquet and about.json: release, address, day and size

A second start goes on where the first one stopped. The release is that of the borders and coasts (RELEASE in coverage_map/pyramid.py): waters of another one would not fit the ocean.
Left out: what dries up, pools, sewage and basins; names of bays and straits, whose water has a shape of its own; and lines, which have no width. TRIAL keeps the lines of rivers in a few cities, to look at them.
"""
import datetime, json, re, sys, threading, time
from concurrent.futures import ThreadPoolExecutor

import numpy as np, pyarrow as pa, pyarrow.compute as pc, pyarrow.fs as fs, pyarrow.parquet as pq, shapely

import shapes

RELEASE = re.search(r'^RELEASE.*?"([\d.-]+)"', (shapes.ROOT / "coverage_map/pyramid.py").read_text(encoding="utf-8"), re.M)[1]
BUCKET = f"overturemaps-us-west-2/release/{RELEASE}/theme=base/type=water"
KINDS = {"river": ("river",), "canal": ("canal", "moat"), "lake": ("lake", "oxbow", "lagoon"), "reservoir": ("reservoir", "water_storage"), "water": ("water", "tidal_channel", "dock"), "pond": ("pond",), "human_made": ("salt_pond",)}
LEAST = 0.01  # km2, 100 by 100 meters: 5 pixels at zoom 12, the last one that ground.py cuts
TRIAL = ((2.1, 48.7, 2.6, 49), (-0.6, 51.3, 0.3, 51.7), (-71.4, 42.2, -70.9, 42.5), (17.8, 59.2, 18.3, 59.5), (-105.3, 39.5, -104.7, 40.1), (150.9, -34.1, 151.4, -33.6))
COLUMNS = ["subtype", "class", "is_intermittent", "bbox", "geometry"]


def wanted(t):
    """Rows whose kind and box could do, as a mask: no shape is read for it."""
    b = t["bbox"].combine_chunks(); x0, y0, x1, y1 = (b.field(n).to_numpy(zero_copy_only=False).astype(float) for n in ("xmin", "ymin", "xmax", "ymax"))
    kind = pc.fill_null(pc.is_in(pc.binary_join_element_wise(t["subtype"], t["class"], "/"), pa.array([f"{k}/{c}" for k, cs in KINDS.items() for c in cs])), False).to_numpy(zero_copy_only=False)
    wet = kind & ~pc.fill_null(t["is_intermittent"], False).to_numpy(zero_copy_only=False); river = wet & pc.is_in(t["class"], pa.array(["river", "canal"])).to_numpy(zero_copy_only=False)
    return wet & ((x1 - x0) * (y1 - y0) * 12364 * np.cos(np.radians((y0 + y1) / 2)) >= LEAST), river & np.any([(x0 < c) & (x1 > a) & (y0 < d) & (y1 > b) for a, b, c, d in TRIAL], axis=0)


def main():
    t0, out = time.time(), shapes.folder() / "waters"; out.mkdir(parents=True, exist_ok=True); s3 = fs.S3FileSystem(anonymous=True, region="us-west-2")
    files = sorted((f for f in s3.get_file_info(fs.FileSelector(BUCKET)) if f.size), key=lambda f: f.path); local, kept = threading.local(), []

    def read(job):
        k, g = job; opened = local.__dict__.setdefault("opened", {})
        if k not in opened: opened.clear(); opened[k] = pq.ParquetFile(files[k].path, filesystem=s3, pre_buffer=True)
        t = opened[k].read_row_group(g, columns=COLUMNS, use_threads=False); areas, lines = wanted(t); t = t.filter(pa.array(areas | lines)); lines = lines[areas | lines]
        shape = shapely.from_wkb(t["geometry"].to_numpy(zero_copy_only=False)); flat = shapely.get_dimensions(shape) == 2; box = shapely.bounds(shape) if len(shape) else np.zeros((0, 4))
        km2 = np.where(flat, shapely.area(shape) * 12364 * np.cos(np.radians((box[:, 1] + box[:, 3]) / 2)), 0); keep = (flat & (km2 >= LEAST)) | (~flat & lines)
        return t.append_column("km2", pa.array(km2.astype(np.float32))).filter(pa.array(keep))
    with ThreadPoolExecutor(12) as ex:
        for k, f in enumerate(files):
            to = out / f"{k:02}.parquet"
            if not to.exists():
                new, w = to.with_suffix(".new"), None
                for t in ex.map(read, [(k, g) for g in range(pq.ParquetFile(f.path, filesystem=s3).metadata.num_row_groups)]): w = w or pq.ParquetWriter(new, t.schema, compression="zstd"); w.write_table(t)
                w.close(); new.rename(to)
            m = pq.ParquetFile(to).metadata; kept.append({"file": to.name, "from": f.path.rsplit("/", 1)[1], "rows": m.num_rows, "bytes": to.stat().st_size}); print(k, m.num_rows, round(to.stat().st_size / 1e6), "MB", round(time.time() - t0), "s", flush=True)
    about = {"release": RELEASE, "address": f"https://overturemaps-us-west-2.s3.us-west-2.amazonaws.com/release/{RELEASE}/theme=base/type=water/", "fetched_on": datetime.date.today().isoformat(), "bytes_there": sum(f.size for f in files), "bytes_kept": sum(x["bytes"] for x in kept), "rows_kept": sum(x["rows"] for x in kept),
             "kinds": KINDS, "least_km2": LEAST, "license": "ODbL-1.0", "credit": "© OpenStreetMap contributors, Overture Maps Foundation", "files": kept}
    (out / "about.json").write_text(json.dumps(about, indent=1) + "\n", encoding="utf-8"); print(round(about["bytes_kept"] / 1e9, 2), "GB kept,", about["rows_kept"], "rows", round(time.time() - t0), "s")


if __name__ == "__main__": sys.exit(main())
