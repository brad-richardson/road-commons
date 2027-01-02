"""Draws random points of the trial with the Overture roads and our lines around them, to judge by eye how often the answer is wrong.

uv run --no-project --with pyarrow,numpy,numba,shapely,matplotlib python coverage_map/check.py florida-georgia limits 12 [seed [1 for the group only40]]

Three groups of equal size, each drawn in proportion to road length, by the rule of match.py (40 m for motorways and trunk roads, 25 m for the others): covered; not covered, but a line of ours
within 80 m in any direction, so that something can be wrong at all; and, to choose the distance, what 40 m would add to 25 m (group only40).
Writes $COVERAGE_MAP/check/<area>-<theme>-<group>.png and .csv
"""
import csv, functools, json, pathlib, sys
import numpy as np, pyarrow.parquet as pq, shapely
import geo, match, points

BIT = {"limits": 0, "volumes": 2, "trucks": 4, "lanes": 6, "surface": 8}
HOME = match.HOME


def lonlat(x, y): return x / 2**32 * 360 - 180, np.degrees(np.arctan(np.sinh(np.pi * (1 - 2 * np.asarray(y, float) / 2**32))))


@functools.lru_cache(None)
def meta_of(file): return pq.ParquetFile(file, filesystem=points.store()).metadata


def overture(file, lon, lat, r=0.004):
    s3 = points.store(); meta = meta_of(file); box = (lon - r, lat - r, lon + r, lat + r); out = []
    for g in points.groups(meta, box):
        t = pq.ParquetFile(file, filesystem=s3, metadata=meta).read_row_group(g, columns=["subtype", "class", "geometry"]); k = np.asarray(t["subtype"]) == "road"
        geom = shapely.from_wkb(np.asarray(t["geometry"].to_pylist(), dtype=object)[k]); near = shapely.intersects(geom, shapely.box(*box)); out += list(zip(np.asarray(t["class"].to_pylist(), dtype=object)[k][near], geom[near]))
    return out


def main(area, theme, n, seed=1, only40=0):
    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    rng = np.random.default_rng(seed); bit = BIT[theme]; S = [np.load(HOME / "strokes" / f"{k}.npy", mmap_mode="r") for k in ("key", "xy", "bits")]; (HOME / "check").mkdir(exist_ok=True)
    pool = {k: [] for k in ("x", "y", "turn", "class", "dm", "hit15", "hit25", "hit40")}; src = []
    for f in sorted(p for p in (HOME / "answers" / area).glob("*.parquet") if not p.name.startswith(".")):
        t = pq.read_table(f); [pool[k].append(t[k].to_numpy()) for k in pool]; src += [json.loads((HOME / "points" / area / f"{f.stem}.json").read_text())["file"]] * len(t)
    pool = {k: np.concatenate(v) for k, v in pool.items()}; on = {r: (pool[f"hit{r}"] >> bit) & 1 for r in (15, 25, 40)}; p = pool["dm"] / pool["dm"].sum(); rule = np.where(pool["class"] < match.DIVIDED, on[40], on[25])
    say = {r: round(100 * float((on[r] * p).sum()), 2) for r in on}; print(area, theme, "share covered at 15, 25, 40 m:", say, "by the rule:", round(100 * float((rule * p).sum()), 2))
    def beside(i):
        P, b = match.strokes_near(S, pool["x"][i:i + 1], pool["y"][i:i + 1]); P = P[(b >> bit) & 1 == 1]
        return geo.near(pool["x"][i:i + 1], pool["y"][i:i + 1], pool["turn"][i:i + 1], P, np.ones(len(P), np.uint16), np.array([80.0]), 128)[0, 0] if len(P) else 0
    groups = {"covered": rng.choice(len(p), n, p=p * rule / (p * rule).sum()) if rule.any() else []}; miss = []
    tried = 0
    for i in rng.choice(len(p), 200000, p=p * (1 - rule) / (p * (1 - rule)).sum()):
        tried += 1
        if beside(i): miss.append(i)
        if len(miss) == n or tried > 20000: break
    print("not covered: a line of ours within 80 m, in any direction, at", len(miss), "of", tried, "points drawn"); groups["missed"] = miss
    more = on[40] * (1 - on[25]); groups["only40"] = rng.choice(len(p), n, p=p * more / (p * more).sum()) if only40 and more.any() else []
    for name, ids in groups.items():
        if not len(ids): continue
        w = 6; h = -(-len(ids) // w); fig, ax = plt.subplots(h, w, figsize=(3.2 * w, 3.3 * h), squeeze=False); [a.axis("off") for a in ax.flat]; told = []
        for a, i, k in zip(ax.flat, ids, range(1, len(ids) + 1)):
            x, y, u = float(pool["x"][i]), float(pool["y"][i]), geo.metres(float(pool["y"][i])); lon, lat = lonlat(x, y); told.append((k, points.CLASSES[pool["class"][i]], round(float(lat), 6), round(float(lon), 6)))
            for cls, g in overture(src[i], lon, lat):
                for part in shapely.get_parts(g):
                    c = np.array([geo.merc(*q) for q in shapely.get_coordinates(part)]); big = cls in points.MAIN
                    a.plot((c[:, 0] - x) * u, (y - c[:, 1]) * u, color="#444" if cls in points.CLASSES else "#bbb", lw=2.2 if big else 1.2, ls="-" if cls in points.CLASSES else ":", zorder=1)
            P, b = match.strokes_near(S, pool["x"][i:i + 1], pool["y"][i:i + 1])
            for q in P[(b >> bit) & 1 == 1].astype(float): a.plot((q[[0, 2]] - x) * u, (y - q[[1, 3]]) * u, color="#e0218a", lw=5, alpha=0.35, solid_capstyle="round", zorder=2)
            th = pool["turn"][i] / 256 * np.pi; a.plot([-25 * np.cos(th), 25 * np.cos(th)], [25 * np.sin(th), -25 * np.sin(th)], color="#0a58ca", lw=3, zorder=4); a.add_patch(plt.Circle((0, 0), 40 if pool["class"][i] < match.DIVIDED else 25, fill=False, color="#0a58ca", lw=1, zorder=3))
            a.set_xlim(-200, 200); a.set_ylim(-200, 200); a.set_aspect("equal"); a.set_title(f"{k} {told[-1][1]}", fontsize=9)
        fig.suptitle(f"{area}, {theme}, {name}. Blue: the point, its direction, 25 or 40 m. Grey: Overture. Pink: our lines. 400 m wide", fontsize=10); fig.tight_layout(); f = HOME / "check" / f"{area}-{theme}-{name}"; fig.savefig(f"{f}.png", dpi=80); plt.close(fig)
        with open(f"{f}.csv", "w", newline="") as o: csv.writer(o).writerows([("number", "class", "lat", "lon"), *told])
        print(f"{f}.png")


if __name__ == "__main__": main(sys.argv[1], sys.argv[2], int(sys.argv[3]), *map(int, sys.argv[4:]))
