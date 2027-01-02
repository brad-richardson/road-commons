"""Serves $RST_MAP/page on this machine only: python3 map/serve.py [port], then open http://127.0.0.1:8765/

Needed because the page reads parts of large tile files, which Python's own file server cannot do.
"""
import http.server, pathlib, re, sys
sys.path[:0] = [str(pathlib.Path(__file__).resolve().parent.parent)]
from rst import places  # noqa: E402

PAGE = places.folder("RST_MAP") / "page"


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = http.server.SimpleHTTPRequestHandler.extensions_map | {".mjs": "text/javascript", ".pmtiles": "application/octet-stream"}

    def __init__(self, *a): super().__init__(*a, directory=str(PAGE))

    def end_headers(self): self.send_header("Accept-Ranges", "bytes"); super().end_headers()

    def do_GET(self):
        m, p = re.fullmatch(r"bytes=(\d+)-(\d+)", self.headers.get("Range", "")), pathlib.Path(self.translate_path(self.path))
        if not m or not p.is_file(): return super().do_GET()
        size, a = p.stat().st_size, int(m[1]); b = min(int(m[2]), size - 1)
        if a > b: return self.send_error(416)
        self.send_response(206); self.send_header("Content-Type", self.guess_type(str(p))); self.send_header("Content-Length", str(b - a + 1))
        self.send_header("Content-Range", f"bytes {a}-{b}/{size}"); self.end_headers()
        with open(p, "rb") as f: f.seek(a); self.wfile.write(f.read(b - a + 1))

    def log_message(self, *a): pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    print(f"http://127.0.0.1:{port}/", flush=True); http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
