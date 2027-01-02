"""Keeps the libraries that read files from asking a host by themselves. Only robots.py may, after a look at robots.txt and at the notes of hosts.py. Loaded with the package (rst/__init__.py), so any
script that opens files with DuckDB's spatial extension has to `import rst` first; tests/test_offline.py looks after that and opens each kind of file below with a server of its own listening.

GDAL, inside DuckDB's spatial extension, was seen to ask for: the schema that a GML file from a WFS names (DescribeFeatureType), the coordinate system of a GeoJSON whose `crs` is a `link` or `url`, the source
in a VRT, and everything that a saved WFS description leads to; for a file read by /vsicurl/ also for the list of its folder. It asks through a proxy if it is told one, so it is given one where nobody
listens. Without the schema GDAL guesses the types
of a GML file (a number of a station became an integer) and writes the guess beside it as a .gfs file; ST_Read(..., open_options=['WRITE_GFS=NO']) stops the second. Not seen to ask: other schemas, DTDs, entities and links in XML, pages after the first in Esri's or OGC's JSON, a link in KML, an address in a .prj.
PROJ, which changes coordinates, could fetch correction grids from cdn.proj.org. DuckDB's copy never does, whatever the setting: the results are equal. The setting is for pyproj and for later versions.
DuckDB itself loads its reader for http and s3 when a query names such an address: connect() in convert.py turns that off."""
import contextlib, os

NOWHERE = "http://127.0.0.1:9"  # port 9, `discard`: no program listens there
SETTINGS = {"GML_DOWNLOAD_SCHEMA": "NO", "GDAL_HTTP_PROXY": NOWHERE, "GDAL_HTTPS_PROXY": NOWHERE, "PROJ_NETWORK": "OFF"}
NO_HTTP = "set autoinstall_known_extensions=false; set autoload_known_extensions=false; "  # a later `load httpfs` still works, for overture() and editions()


def close():
    """GDAL and PROJ read these each time, from this process and the programs it starts."""
    os.environ.update(SETTINGS)


@contextlib.contextmanager
def overture(con):
    """Lets one connection read Overture's public bucket (s3://overturemaps-us-west-2), after its robots.txt and in the host's turn. DuckDB reads by itself, so a 429 is not noted in hosts.py."""
    from . import hosts, robots
    host = "overturemaps-us-west-2.s3.us-west-2.amazonaws.com"
    with hosts.turn(host):
        robots.ask(f"https://{host}/release/")
        con.execute("install httpfs; load httpfs; set s3_region='us-west-2'")
        yield con


def editions(con, addresses):
    """Lets one connection read tables of our own published editions, if every address is in our own bucket (`base` in hosting.yaml) and RST_NO_REQUESTS is not set. Otherwise nothing changes, and DuckDB refuses the address by itself.
    No publisher is asked, so there is no robots.txt to look at and no turn to wait for."""
    from . import hosting
    if addresses and hosting.BASE and all(a.startswith(hosting.BASE + "/") for a in addresses) and not os.environ.get("RST_NO_REQUESTS"):
        con.execute("install httpfs; load httpfs")
