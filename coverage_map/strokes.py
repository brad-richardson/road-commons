"""Step 1: the lines of every source on the public list as straight pieces with one bit per attribute, sorted by place.

uv run --no-project --with duckdb,pyyaml,numpy,numba,shapely,pyarrow,certifi,protego python coverage_map/strokes.py

Reads  $RST_DATA/out/<source>, $COVERAGE_MAP/public_ids.json (the sources that the map may draw)
Writes $COVERAGE_MAP/strokes/{xy,bits,key}.npy and strokes.json: km of each attribute by source (length in the file, so overlaps count more than once)
"""
import json, os, time
import duckdb, numpy as np, shapely
import geo  # before attributes: numba looks for a module named coverage, which areas/coverage.py would hide
import attributes as A
from attributes import lines
from rst import hpms_years, places

HOME = places.folder("COVERAGE_MAP")
KEY_ZOOM = 12


def connect(memory="3GB"):
    con = duckdb.connect(config={"geometry_minimum_shredding_size": -1})
    con.execute(f"load spatial; set threads=3; set memory_limit='{memory}'; set preserve_insertion_order=false; set temp_directory='{HOME}/tmp'; set enable_progress_bar=false; set geometry_always_xy=true")
    return con


def key(xy):
    """Row and column of the tile of zoom 12 that holds the middle of a piece."""
    s = 33 - KEY_ZOOM
    return (((xy[:, 1].astype(np.uint64) + xy[:, 3]) >> s) << KEY_ZOOM | ((xy[:, 0].astype(np.uint64) + xy[:, 2]) >> s)).astype(np.uint32)


def join(out, parts, slices=16):
    """One file each for xy, bits and key, sorted by key, from the parts of the sources: first cut into slices of the keys, then each slice sorted, so that neither the memory nor the disk holds all of it twice.
    parts: [(file, number of pieces)]; they are deleted. Pieces with the same key stay in the order of the parts."""
    n, count = sum(k for _, k in parts), np.zeros(1 << 2 * KEY_ZOOM, np.int64); cut = lambda i: out / f"slice-{i}.bin"
    for f, _ in parts:
        with np.load(f) as z: count += np.bincount(key(z["xy"]), minlength=len(count))
    slice_of = np.minimum((np.cumsum(count) - 1).clip(0) * slices // max(n, 1), slices - 1).astype(np.uint8); del count
    row = np.dtype([("key", "<u4"), ("xy", "<u4", 4), ("bits", "<u2")])
    for i in range(slices): cut(i).unlink(missing_ok=True)
    for f, k in parts:
        with np.load(f) as z: a = np.empty(k, row); a["xy"] = z["xy"]; a["bits"] = z["bits"]
        a["key"] = key(a["xy"]); s = slice_of[a["key"]]
        for i in np.unique(s):
            with open(cut(i), "ab") as o: a[s == i].tofile(o)
        f.unlink()
    files = {c: open(out / f"{c}.npy", "wb") for c in row.names}
    for c, o in files.items(): np.lib.format.write_array_header_1_0(o, {"descr": row[c].base.str, "fortran_order": False, "shape": (n, *row[c].shape)})
    for i in range(slices):
        if not cut(i).exists(): continue
        a = np.fromfile(cut(i), row); a = a[np.argsort(a["key"], kind="stable")]; cut(i).unlink()
        for c, o in files.items(): np.ascontiguousarray(a[c]).tofile(o)
    for o in files.values(): o.close()
    return n


def main():
    con, t0 = connect("2GB"), time.time()
    public = json.loads((HOME / "public_ids.json").read_text()); cat = lines.catalogue(); lines.BESIDE.update(json.loads((HOME / "public_records.json").read_text())); out = HOME / "strokes"; (out / "parts").mkdir(parents=True, exist_ok=True)
    parts, told = [], {}
    for source in public:
        while lines.QUIET.exists(): time.sleep(20)
        for table in ("speed_limits", "traffic", "road_attributes"):
            if not lines.files(source, table): continue
            years = lines.hpms_rows(con, cat, table) if source in hpms_years.SOURCES.get(table, {}).values() else None
            if not A.rows(con, source, table, years): continue
            km = {(n, k): con.execute(f"select round(sum(m) / 1000) from rows where bits & {1 << b} > 0").fetchone()[0] for n, two in A.ATTRIBUTES.items() for k, b in zip(("real", "filled"), two)}
            told[f"{source}/{table}"] = {"km": {f"{n}_{k}": v for (n, k), v in km.items() if v}, "areas": [r[0] for r in con.execute("select distinct area from rows order by 1").fetchall()],
                                         "made": max(os.path.getmtime(f) for f in lines.files(source, table))}
            got = con.execute("select bits, g from rows"); xy, tag = [], []
            for d in got.to_arrow_reader(200_000):
                g = shapely.from_wkb(d["g"].to_numpy(zero_copy_only=False)); g, i = shapely.get_parts(g, return_index=True); c, (off,) = shapely.to_ragged_array(g)[1:] if len(g) else (np.empty((0, 2)), (np.zeros(1, np.int64),))
                p, b = geo.pieces(c, off.astype(np.int64), d["bits"].to_numpy()[i], 1000.0); xy.append(p.copy()); tag.append(b.copy())
            if not xy: continue
            xy, tag = np.concatenate(xy), np.concatenate(tag); f = out / "parts" / f"{source}.{table}.npz"; np.savez(f, xy=xy, bits=tag); parts.append((f, len(xy)))
            print(source, table, len(xy), told[f"{source}/{table}"]["km"], flush=True)
    con.close(); n = join(out, parts)
    (HOME / "strokes.json").write_text(json.dumps(told, indent=1)); print(n, "pieces", round(time.time() - t0), "s")


if __name__ == "__main__": main()
