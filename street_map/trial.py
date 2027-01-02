"""The site with single roads on its map, on this computer only: a copy of website/ in $STREET_MAP/site, with the newest squares and the roads of join.py. Nothing in website/ changes and nothing is sent anywhere.

uv run --no-project --with duckdb,pyyaml python street_map/trial.py            http://127.0.0.1:8790/
uv run --no-project --with duckdb,pyyaml python street_map/trial.py --phone    also for other devices in the home network; prints the address
    --squares <folder>   a folder like $COVERAGE_MAP with page/coverage.json and its tiles; the one with "any data" for the world if not given
    --built              takes the copy as it is
"""
import gzip, http.server, json, os, pathlib, re, shutil, socket, subprocess, sys

import shapes

SQUARES = pathlib.Path(sys.argv[sys.argv.index("--squares") + 1] if "--squares" in sys.argv else shapes.places.folder("COVERAGE_MAP") / "any-trial")
SITE = shapes.folder() / "site"
PUBLIC, TILES = SITE / "website/public", shapes.folder() / "tiles"


def build():
    shutil.rmtree(SITE, ignore_errors=True); SITE.mkdir(parents=True)
    shutil.copytree(shapes.ROOT / "website", SITE / "website", ignore=shutil.ignore_patterns("screenshots", "potential-pictures", "__pycache__", "definitions", "draft"))
    for p in shapes.ROOT.iterdir():
        if p.name != "website" and not p.name.startswith("."): (SITE / p.name).symlink_to(p)
    squares = max((SQUARES / "page").glob("coverage-*.pmtiles"), key=lambda p: p.stat().st_mtime)
    run = lambda *what: subprocess.run([sys.executable, *what], check=True, cwd=SITE / "website", env=os.environ | {"COVERAGE_MAP": str(SQUARES)}, stdout=subprocess.PIPE, text=True).stdout
    run("map_files.py", squares.name); run("map_files.py", "--streets", str(TILES), "--part")
    # the figures of the last snapshot stay, also the way in which it took the general limits: this is about the map, and a new snapshot is a step of a new edition
    run("-c", "import json, runpy; import figures; from rst import general_limits; general_limits.LIVE = (json.loads((figures.HERE / 'snapshot.json').read_text()).get('general_rule') or {'switch': 'off'})['switch']; runpy.run_path('build.py', run_name='__main__')", "--ahead")  # to look at, so also while the edition online still has share-alike files


def page():
    """The front page, with the addresses of the tiles here, and without the counter of visits."""
    text = re.sub(r'(data-(?:tiles|streets)=")[^"]*/', r"\1/tiles/", (PUBLIC / "index.html").read_text(encoding="utf-8"))
    return re.sub(r"<!-- Cloudflare Web Analytics -->.*?<!-- End Cloudflare Web Analytics -->", "", text, flags=re.S).encode()


class Handler(http.server.SimpleHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    extensions_map = http.server.SimpleHTTPRequestHandler.extensions_map | {".mjs": "text/javascript", ".js": "text/javascript"}

    def __init__(self, *a):
        super().__init__(*a, directory=str(PUBLIC))

    def answer(self, status, kind, body, **more):
        if status == 200 and "gzip" in self.headers.get("Accept-Encoding", ""): body = gzip.compress(body, 6); more["Content_Encoding"] = "gzip"
        self.send_response(status)
        for k, v in {"Content-Type": kind, "Content-Length": len(body), **more}.items(): self.send_header(k.replace("_", "-"), str(v))
        self.end_headers(); self.wfile.write(body)

    def do_GET(self):
        path = self.path = self.path.partition("?")[0]
        if path in ("/", "/index.html"): return self.answer(200, "text/html; charset=utf-8", page())
        if m := re.fullmatch(r"/tiles/([\w.-]+)", re.sub(r"streets-\w+\.json$", "streets.json", path)):
            file = next((f for f in (TILES / m[1], SQUARES / "page" / m[1]) if f.is_file()), None)
            part = re.fullmatch(r"bytes=(\d+)-(\d+)", self.headers.get("Range", ""))
            if file and part:
                with open(file, "rb") as f: f.seek(int(part[1])); body = f.read(int(part[2]) - int(part[1]) + 1)
                return self.answer(206, "application/octet-stream", body, Content_Range=f"bytes {part[1]}-{int(part[1]) + len(body) - 1}/{file.stat().st_size}")
            if file and file.suffix == ".json": return self.answer(200, "application/json", file.read_bytes())
        file = pathlib.Path(self.translate_path(path))
        if not file.is_file(): return self.answer(404, "text/plain", b"not here")
        if file.suffix in (".js", ".mjs", ".css", ".json", ".html", ".svg"): return self.answer(200, self.guess_type(path), file.read_bytes())
        super().do_GET()

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache"); super().end_headers()

    def log_message(self, *a): pass


class Server(http.server.ThreadingHTTPServer):
    request_queue_size = 64  # a browser asks for many parts at once, and with the usual 5 some were turned away


def main():
    if "--built" not in sys.argv: build()
    phone, port = "--phone" in sys.argv, next((int(a) for a in sys.argv[1:] if a.isdigit()), 8790)
    server = Server(("0.0.0.0" if phone else "127.0.0.1", port), Handler)
    if phone:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s: s.connect(("192.0.2.1", 9)); here = s.getsockname()[0]  # nothing is sent: it only asks which of our addresses would be used
        print(f"on the phone: http://{here}:{port}/#map=14.5/42.3554/-71.0640", flush=True)
    print(f"here: http://127.0.0.1:{port}/#map=14.5/42.3554/-71.0640", flush=True)
    server.serve_forever()


if __name__ == "__main__": main()
