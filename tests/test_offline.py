"""No library asks a host by itself, and in the package only the programs named here open connections. A server on this computer stands for the host; whoever asks it is seen."""
import ast, http.server, os, pathlib, re, subprocess, sys, threading

import pytest

import rst
from rst import offline

REPO = pathlib.Path(__file__).resolve().parent.parent
XSI, WFS = "xmlns:xsi='http://www.w3.org/2001/XMLSchema-instance'", "xmlns:wfs='http://www.opengis.net/wfs' xmlns:gml='http://www.opengis.net/gml' xmlns:xlink='http://www.w3.org/1999/xlink'"
POINT = "<gml:Point srsName='EPSG:4326'><gml:pos>53 10</gml:pos></gml:Point>"
GML = "<?xml version='1.0'?>{pre}<wfs:FeatureCollection " + WFS + " xmlns:a='http://a.example/x' " + XSI + " {at}><gml:featureMember><a:t gml:id='t.1'><a:v>5</a:v>{more}<a:g>{shape}</a:g></a:t></gml:featureMember></wfs:FeatureCollection>"
JSON = '{"type": "FeatureCollection", "crs": %s, "features": [{"type": "Feature", "properties": {"a": 1}, "geometry": {"type": "Point", "coordinates": [1, 2]}}]}'


def gml(at="", pre="", more="", shape=POINT):
    return GML.format(at=at, pre=pre, more=more, shape=shape)


FILES = {  # name: (text with {url}, whether GDAL asks when nobody holds it back)
    "schema.gml": (gml("xsi:schemaLocation='http://a.example/x {url}/s?SERVICE=WFS&amp;VERSION=1.1.0&amp;REQUEST=DescribeFeatureType&amp;TYPENAME=t'"), True),
    "xsd.gml": (gml("xsi:schemaLocation='http://a.example/x {url}/x.xsd'"), False),
    "dtd.gml": (gml(pre="<!DOCTYPE x SYSTEM '{url}/x.dtd'>"), False),
    "entity.gml": (gml(pre="<!DOCTYPE x [<!ENTITY e SYSTEM '{url}/e'>]>", more="<a:w>&e;</a:w>"), False),
    "link.gml": (gml(shape="<gml:CompositeCurve><gml:curveMember xlink:href='{url}/c#x'/></gml:CompositeCurve>"), False),
    "crs_url.geojson": (JSON % '{"type": "url", "properties": {"url": "{url}/crs"}}', True),
    "crs_link.geojson": (JSON % '{"type": "link", "properties": {"href": "{url}/crs", "type": "proj4"}}', True),
    "source.vrt": ("<OGRVRTDataSource><OGRVRTLayer name='x'><SrcDataSource>/vsicurl/{url}/v.geojson</SrcDataSource></OGRVRTLayer></OGRVRTDataSource>", True),
    "wfs.xml": ("<OGRWFSDataSource><URL>{url}/wfs</URL></OGRWFSDataSource>", True),
    "link.kml": ("<?xml version='1.0'?><kml xmlns='http://www.opengis.net/kml/2.2'><Document><NetworkLink><Link><href>{url}/n.kml</href></Link></NetworkLink>"
                 "<Placemark><name>a</name><Point><coordinates>1,2</coordinates></Point></Placemark></Document></kml>", False)}


@pytest.fixture
def host():
    asked = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.path)
            self.send_response(404)
            self.end_headers()
        do_HEAD = do_POST = do_GET

        def log_message(self, *a):
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", asked
    server.shutdown()


def read(con, sql):
    try:
        return con.execute(sql).fetchall()
    except Exception as e:
        return str(e)


@pytest.mark.parametrize("name", FILES)
def test_a_file_that_names_an_address_is_read_without_asking(name, host, tmp_path):
    from rst import convert
    url, asked = host
    (tmp_path / name).write_text(FILES[name][0].replace("{url}", url))
    rows = read(convert.connect(), f"select * from st_read('{tmp_path / name}')")
    assert asked == [] and (name in ("source.vrt", "wfs.xml") or len(rows) == 1)


@pytest.mark.parametrize("name", [n for n, (_, asks) in FILES.items() if asks])
def test_without_the_settings_gdal_asks(name, host, tmp_path):
    """The server hears what these tests look for; if a later GDAL no longer asks, the sentence in offline.py is out of date."""
    url, asked = host
    (tmp_path / name).write_text(FILES[name][0].replace("{url}", url))
    code = f"import duckdb; c = duckdb.connect(); c.execute('load spatial'); c.execute(\"select * from st_read('{tmp_path / name}')\").fetchall()"
    subprocess.run([sys.executable, "-c", code], env={k: v for k, v in os.environ.items() if k not in offline.SETTINGS}, capture_output=True, timeout=60)
    assert asked


@pytest.mark.parametrize("sql", ["st_read('/vsicurl/{url}/a.shp')", "st_read('/vsizip//vsicurl/{url}/a.zip/a.shp')", "st_read('{url}/a.geojson')", "read_csv('{url}/a.csv')", "read_parquet('{url}/a.parquet')",
                                 "read_json('{url}/a.json')"])
def test_a_query_with_an_address_does_not_ask(sql, host):
    from rst import convert
    url, asked = host
    assert isinstance(read(convert.connect(), f"select * from {sql.replace('{url}', url)}"), str) and asked == []


def test_coordinates_are_the_same_with_and_without_the_network():
    """PROJ inside DuckDB has no way to fetch its grids, so PROJ_NETWORK changes nothing. If this fails, a new version of DuckDB can."""
    code = "import duckdb; c = duckdb.connect(); c.execute('load spatial; set geometry_always_xy=true'); print(c.execute(\"select ST_AsText(ST_Transform(ST_Point(-90, 40), 'EPSG:4267', 'EPSG:4269'))\").fetchall())"
    said = {n: subprocess.run([sys.executable, "-c", code], env=os.environ | {"PROJ_NETWORK": n, "PROJ_NETWORK_ENDPOINT": offline.NOWHERE}, capture_output=True, text=True, timeout=60).stdout for n in ("ON", "OFF")}
    assert said["ON"] == said["OFF"] != ""


def test_every_script_that_opens_files_with_gdal_loads_the_settings():
    assert rst.offline is offline and all(os.environ.get(k) == v for k, v in offline.SETTINGS.items())
    found = [p for d in ("rst", "map", "coverage_map", "areas", "built_up", "defaults", "website", "sources") for p in sorted((REPO / d).rglob("*.py")) if re.search(r"load spatial|import (geopandas|pyogrio|fiona)|osgeo", p.read_text())]
    assert len(found) > 10
    assert [str(p.relative_to(REPO)) for p in found if not re.search(r"(?m)^\s*(import rst\b|from rst\b|from \.)", p.read_text())] == []


def test_gml_among_the_raw_files_is_read_without_leaving_a_file_there():
    """With no schema to be had, GDAL writes what it guessed into a .gfs beside the file, and reads that the next time. Only the open option stops it."""
    found = [m for p in sorted((REPO / "pipelines").glob("*.yaml")) for m in re.findall(r"(?i)st_read\('[^']*\{dir\}[^']*\.gml'[^)]*\)", p.read_text())]
    assert found and all("WRITE_GFS=NO" in m for m in found), found


# Who in the package may open connections. Everything else goes through robots.opened, look.page or fetch, which look at robots.txt and hosts.py first.
OPENS = {"robots.py": "the way itself", "look.py": "the same rules, for one page", "bucket.py": "asks only our own bucket"}
STARTS = {"jartic.py": {"unzip", "iconv"}, "jartic_limits.py": {"unzip", "iconv"}, "jartic_controls.py": {"unzip", "iconv"}, "provenance.py": {"git"}, "mend.py": {"uv"}, "bucket.py": {"aws"}, "safely.py": {"mount"}, "raw_versions.py": {"rclone"}, "refresh.py": {"python -m rst", "rclone"}}  # programs, none of which asks a publisher


def test_nothing_else_in_the_package_opens_connections():
    ways = {"urlopen", "build_opener", "install_opener", "urlretrieve", "URLopener", "HTTPConnection", "HTTPSConnection", "create_connection", "socket"}
    for p in sorted((REPO / "rst").glob("*.py")):
        tree = ast.parse(p.read_text())
        used = {n.attr if isinstance(n, ast.Attribute) else n.id for n in ast.walk(tree) if isinstance(n, (ast.Attribute, ast.Name))}
        modules = {a.name.partition(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names} | {(n.module or "").partition(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and not n.level}
        assert not modules & {"requests", "httpx", "aiohttp", "socket", "ftplib", "boto3", "urllib3", "websockets"}, p.name
        assert p.name in OPENS or not used & ways, (p.name, used & ways)
        assert p.name in STARTS or not modules & {"subprocess"} and not used & {"system", "popen"}, p.name
        assert p.name == "offline.py" or "load httpfs" not in p.read_text(), p.name


def test_only_our_own_editions_are_read_from_afar(monkeypatch):
    """release.py reads the tables of the edition before at their public address: no other host, and nothing where RST_NO_REQUESTS is set."""
    from rst import hosting
    class Con(list):
        execute = list.append
    asked = lambda *addresses: (con := Con(), offline.editions(con, addresses))[0]
    ours = f"{hosting.BASE}/2026-12-24/open/a.parquet"
    monkeypatch.delenv("RST_NO_REQUESTS", raising=False)
    assert len(asked(ours)) == 1
    assert asked() == asked("https://roads.test/a.parquet") == asked(ours, "https://roads.test/a.parquet") == asked(f"{hosting.BASE}.roads.test/a.parquet") == []
    monkeypatch.setenv("RST_NO_REQUESTS", "1")
    assert asked(ours) == []


def test_the_guard_of_the_tests_stops_a_request():
    """conftest.py: a connection from Python to another computer, by whatever library."""
    import socket
    with pytest.raises(BaseException, match="without the turn"):
        socket.create_connection(("192.0.2.1", 80), timeout=1)  # an address reserved for documents
