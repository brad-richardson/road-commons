"""The site as visitors get it, on this machine only: uv run python website/serve.py [port], then open http://127.0.0.1:8770/

The address of before the move, /road-commons/…, forwards as GitHub does it: 301, with the path and without a # part.
The tiles of the map come from $COVERAGE_MAP/page, so that a new map can be looked at before its upload. --remote uses the uploaded ones."""
import http.server, pathlib, re, sys

import map_files

HERE = pathlib.Path(__file__).resolve().parent
TILES = map_files.tiles_in(map_files.FROM)
ADDRESS = map_files.setting()["tiles"]


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = http.server.SimpleHTTPRequestHandler.extensions_map | {".mjs": "text/javascript", ".js": "text/javascript"}

    def __init__(self, *a):
        super().__init__(*a, directory=str(HERE / "public"))

    def answer(self, status, kind, body, **more):
        self.send_response(status)
        for k, v in {"Content-Type": kind, "Content-Length": len(body), **more}.items():
            self.send_header(k.replace("_", "-"), str(v))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path, _, rest = self.path.partition("?")
        if path == "/tiles" and (m := re.fullmatch(r"bytes=(\d+)-(\d+)", self.headers.get("Range", ""))):
            with open(TILES, "rb") as f:
                f.seek(int(m[1]))
                body = f.read(int(m[2]) - int(m[1]) + 1)
            return self.answer(206, "application/octet-stream", body, Content_Range=f"bytes {m[1]}-{int(m[1]) + len(body) - 1}/{TILES.stat().st_size}")
        if path.startswith("/road-commons"):
            return self.answer(301, "text/plain", b"", Location="/" + path.removeprefix("/road-commons").lstrip("/"))
        self.path = "/index.html" if path == "/" else path
        if self.path in ("/", "/index.html") and "--remote" not in sys.argv:
            return self.answer(200, "text/html; charset=utf-8", (HERE / "public/index.html").read_text(encoding="utf-8").replace(ADDRESS, "/tiles").encode())
        if not pathlib.Path(self.translate_path(self.path)).is_file():
            return self.answer(404, "text/html; charset=utf-8", (HERE / "public/404.html").read_bytes())
        super().do_GET()

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    if not TILES and "--remote" not in sys.argv: sys.exit(f"The tiles of map_files.json are not in {map_files.FROM}")
    port = next((int(a) for a in sys.argv[1:] if a.isdigit()), 8770)
    print(f"http://127.0.0.1:{port}/", flush=True)
    http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
