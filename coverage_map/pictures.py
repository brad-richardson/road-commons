"""Pictures of an area: the share of Overture's road km beside which we hold a real value, for squares of zoom 12.

uv run --no-project --with duckdb,pyyaml,numpy,pandas,shapely,pyarrow,pmtiles,matplotlib python coverage_map/pictures.py florida-georgia -87.7 24.3 -80.7 35.05 "Florida and Georgia"
"""
import sys
import duckdb, numpy as np, shapely
from pyramid import EARTH, FIELDS, HOME, add_up, squares
import rst  # noqa: E402, F401  GDAL asks no host by itself (rst/offline.py)

COLOURS, STEPS, NAMES = ["#e3e7e4", "#7dbf9b", "#55a981", "#2f8a63", "#12694a", "#06402c"], [.01, .1, .3, .6], ["no road of ours", "under 1%", "1 to 10%", "10 to 30%", "30 to 60%", "60% and more"]


def main(area, w, s, e, n, title, zoom=12):
    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    from matplotlib.collections import PolyCollection
    con = duckdb.connect(config={"geometry_minimum_shredding_size": -1}); con.execute("load spatial; set threads=3; set memory_limit='3GB'"); x, y, v = add_up(*squares(con, area), 14 - zoom)
    lines = [shapely.from_wkb(bytes(r[0])) for f, c in (("ne_10m_admin_0_countries", "geom"), ("ne_50m_admin_1_states_provinces_lakes", "geom")) for r in con.execute(f"select ST_AsWKB({c}) from st_read('{EARTH}/{f}/{f}.shp')").fetchall()]
    side = 2**zoom; to = lambda lon, lat: ((lon + 180) / 360 * side, (1 - np.arcsinh(np.tan(np.radians(lat))) / np.pi) / 2 * side)
    x0, y1 = to(w, s); x1, y0 = to(e, n); wide = 4.6; high = wide * (y1 - y0) / (x1 - x0); fig, ax = plt.subplots(1, 4, figsize=(4 * wide, high + 1.3)); plt.rcParams["font.family"] = ["Helvetica Neue", "Arial"]
    for a, (field, base, name) in zip(ax, (("la", "a", "Speed limits, all roads"), ("lm", "m", "Speed limits, main roads"), ("va", "a", "Traffic volumes, all roads"), ("vm", "m", "Traffic volumes, main roads"))):
        got, road = v[:, FIELDS.index(field)], v[:, FIELDS.index(base)]; has = road > 0; share = got[has] / road[has]; k = np.where(share == 0, 0, 1 + np.digitize(share, STEPS)); q = np.column_stack([x, y])[has]
        a.add_collection(PolyCollection(q[:, None, :] + np.array([[0, 0], [1, 0], [1, 1], [0, 1]])[None], facecolors=np.array(COLOURS)[k], edgecolors="none", antialiased=False))
        for g in lines:
            for p in shapely.get_parts(g):
                b = p.bounds
                if b[0] < e and b[2] > w and b[1] < n and b[3] > s: c = shapely.get_coordinates(p.exterior); a.plot(*to(c[:, 0], np.clip(c[:, 1], -85, 85)), color="#161a18", lw=.5, alpha=.6)
        a.set_xlim(x0, x1); a.set_ylim(y1, y0); a.set_aspect("equal"); a.set_xticks([]); a.set_yticks([]); [r.set_visible(False) for r in a.spines.values()]
        a.set_title(f"{name}\n{got.sum() / 1e4:,.0f} of {road.sum() / 1e4:,.0f} km, {100 * got.sum() / road.sum():.1f}%", fontsize=12, color="#161a18", loc="left")
    fig.legend(handles=[plt.Rectangle((0, 0), 1, 1, color=c) for c in COLOURS], labels=NAMES, loc="lower center", ncol=6, frameon=False, fontsize=11); fig.tight_layout(rect=(0, .5 / (high + 1.3), 1, 1))
    f = HOME / "check" / f"map-{area}.png"; fig.savefig(f, dpi=90, facecolor="white"); print(f)


if __name__ == "__main__": main(sys.argv[1], *map(float, sys.argv[2:6]), sys.argv[6])
