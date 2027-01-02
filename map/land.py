"""Land, lakes, borders and place names for the local page, from Natural Earth (public domain).

uv run --no-project --with duckdb python map/land.py     writes $RST_MAP/page/land.pmtiles and copies the page there
"""
import pathlib, shutil, subprocess, sys
import duckdb
sys.path[:0] = [str(pathlib.Path(__file__).resolve().parent.parent)]
from rst import places  # noqa: E402  with the package GDAL asks no host by itself (rst/offline.py)

MAP = places.folder("RST_MAP")
con = duckdb.connect(config={"geometry_minimum_shredding_size": -1}); con.execute("load spatial; set geometry_always_xy=true"); layers = []
for name, src, cols in (("land", "ne_10m_land", "geom"), ("lakes", "ne_10m_lakes", "geom"), ("borders", "ne_10m_admin_0_countries", "ST_Boundary(geom) as geom"), ("places", "ne_50m_populated_places", "NAME as name, SCALERANK::int as rank, geom")):
    out = MAP / "tmp" / f"{name}.geojsonl"; out.unlink(missing_ok=True)
    con.execute(f"copy (select {cols} from st_read('{MAP}/naturalearth/{src}/{src}.shp')) to '{out}' (format gdal, driver 'GeoJSONSeq')"); layers += ["-L", f"{name}:{out}"]
subprocess.run(["tippecanoe", "-q", "-f", "-o", MAP / "page" / "land.pmtiles", "-Z0", "-z7", "-r1", "-t", MAP / "tmp", *layers], check=True)
for name in ("land", "lakes", "borders", "places"): (MAP / "tmp" / f"{name}.geojsonl").unlink()
shutil.copy(pathlib.Path(__file__).parent / "page" / "index.html", MAP / "page" / "index.html")
