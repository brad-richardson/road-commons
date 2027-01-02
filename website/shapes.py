"""Makes website/shapes-overture.json, countries and US states in one Web Mercator drawing, from the shapes of coverage_map/outlines.py, which come from Overture Maps. build.py writes public/outlines.js from it.

uv run --with shapely,numpy,pandas,pyarrow,pmtiles python website/shapes.py    needs what outlines.py keeps on the disk

Units are whole numbers, 10,000 across, paths are relative. bb: box of the main part, for zooming in. at: a point well inside, for a label."""
import json, math, pathlib, sys

import duckdb, numpy as np, shapely
from shapely.algorithms.polylabel import polylabel

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parent / "coverage_map")]
import rst  # noqa: E402, F401  with the package GDAL asks no host by itself (rst/offline.py)
import outlines  # noqa: E402

R = 6378137 * math.pi
merc = lambda lat: math.log(math.tan(math.pi / 4 + math.radians(lat) / 2)) * 6378137
TOP, LOW = merc(78.5), merc(-56.5)
F = 10000 / (2 * R)

con = duckdb.connect(config={"geometry_minimum_shredding_size": -1})
con.execute("install spatial; load spatial; set threads=2; set geometry_always_xy=true")


def draw(shape, least):
    polys = sorted((p for p in getattr(shape, "geoms", [shape]) if p.geom_type == "Polygon"), key=lambda p: -p.area)
    out = []
    for i, p in enumerate(polys):
        if i and p.area < least: continue
        for r in (p.exterior, *(h for h in p.interiors if shapely.Polygon(h).area > least)):
            pts = [(round(x), round(y)) for x, y in r.coords]
            pts = [q for j, q in enumerate(pts) if not j or q != pts[j - 1]]
            if pts[0] == pts[-1]: pts.pop()
            if len(pts) < 3: continue
            steps = [f"{b[0] - a[0]} {b[1] - a[1]}" for a, b in zip(pts, pts[1:])]
            out.append(f"M{pts[0][0]} {pts[0][1]}l" + " ".join(steps).replace(" -", "-") + "z")
    main = polys[0]
    near = [p for p in polys if p.area > main.area * 0.02 and p.distance(main) < 250] or [main]  # not Alaska, not French Guiana
    x0, y0, x1, y1 = shapely.unary_union(near).bounds
    at = polylabel(main, 4) if main.area > 200 else main.centroid
    return {"d": "".join(out), "bb": [round(v) for v in (x0, y0, x1 - x0, y1 - y0)], "at": [round(at.x), round(at.y)], "s": round(shape.area)}


lakes = shapely.STRtree([shapely.from_wkb(bytes(g)) for g, in con.execute(f"select geometry from '{outlines.OUT}/sea.parquet' where kind = 1").fetchall()])  # the large ones, as on the big map
dry = lambda g: g.difference(shapely.union_all(lakes.geometries[lakes.query(g, predicate="intersects")]))


def drawn(rows, step):
    flat = shapely.transform(shapely.clip_by_rect([dry(g) for *_, g in rows], -180, -84, 180, 84), lambda c: (c + [0, 0]) * [F * R / 180, 1] + [R * F, 0], include_z=False)
    flat = shapely.transform(flat, lambda c: np.column_stack([c[:, 0], (TOP - np.log(np.tan(np.pi / 4 + np.radians(c[:, 1]) / 2)) * 6378137) * F]))
    return [(k, n, shapely.make_valid(g)) for (k, n, _), g in zip(rows, shapely.coverage_simplify(flat, step)) if not g.is_empty]


lands, us = outlines.shapes(con); together = {}
for k, n, g in drawn([r for r in lands if r[0] != "AQ"], 4):
    apart = k[0] == "X" and k != "XK"  # a disputed area with a code of Overture's own: its name stands for it, as it has no figures
    if not apart or g.area > 14: together.setdefault(n if apart else k, []).append(g)
countries, states = {k: draw(shapely.unary_union(v), 14) for k, v in together.items()}, {k: draw(g, 6) for k, _, g in drawn(us, 3)}
states["US-PR"] = countries.pop("PR"); doc = {"w": 10000, "h": round((TOP - LOW) * F), "countries": countries, "states": states}; out = HERE / "shapes-overture.json"
out.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8"); print(len(countries), len(states), doc["h"], out.stat().st_size // 1024, "KB")
