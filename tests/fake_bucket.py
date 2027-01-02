"""A bucket that is a folder, an `aws` that knows the four commands of rst/bucket.py, and a server on this computer as the public address. For the tests of the two publish programs. Nothing here goes out."""
import contextlib, http.server, json, os, pathlib, sys, threading

from rst import bucket

AWS = """#!{python}
import datetime, hashlib, json, os, pathlib, shutil, sys
a = sys.argv[1:]; store = pathlib.Path(os.environ["STORE"]); home = store / "road-commons"; PART = 8 * 1024 ** 2
o = {{a[i]: a[i + 1] for i in range(2, len(a) - 1) if a[i].startswith("--") and a[i] not in ("--only-show-errors", "--no-progress")}}
assert o["--endpoint-url"] == "https://store.test" and os.environ["AWS_SHARED_CREDENTIALS_FILE"].endswith("credentials") and "AWS_SECRET_ACCESS_KEY" not in os.environ, o
def etag(p):
    b = p.read_bytes(); parts = [hashlib.md5(b[i:i + PART]).digest() for i in range(0, len(b), PART)]
    return hashlib.md5(b).hexdigest() if len(b) < PART else hashlib.md5(b"".join(parts)).hexdigest() + "-" + str(len(parts))
def put(source, key):
    if (store / "fail").exists() and key.endswith((store / "fail").read_text()): sys.exit("no luck")
    open(store / "log", "a").write(a[1] + " " + key + "\\n")
    to = home / key; to.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(source, to)
    if (store / "damage").exists() and key.endswith((store / "damage").read_text()): to.write_bytes(to.read_bytes()[:-1] + b"?")
    (to.parent / (to.name + ".head")).write_text(json.dumps({{"Content-Type": o["--content-type"], "Cache-Control": o["--cache-control"]}}))
if a[:2] == ["s3", "cp"]:
    source, target = [x for x in a[2:] if not x.startswith("--") and x not in o.values()]
    assert target.startswith("s3://road-commons/"), a
    put(source, target.removeprefix("s3://road-commons/"))
elif a[:2] == ["s3api", "copy-object"]:
    assert o["--bucket"] == "road-commons" and o["--metadata-directive"] == "REPLACE" and o["--copy-source"].startswith("road-commons/"), a
    put(home / o["--copy-source"].removeprefix("road-commons/"), o["--key"])
elif a[:2] == ["s3api", "list-objects-v2"]:
    of = lambda p: {{"Key": p.relative_to(home).as_posix(), "Size": p.stat().st_size, "ETag": '"' + ("another-kind" if (store / "etag").exists() else etag(p)) + '"', "LastModified": datetime.datetime.fromtimestamp(int(p.stat().st_mtime), datetime.UTC).isoformat()}}
    found = [of(p) for p in sorted(home.rglob("*")) if p.is_file() and p.suffix != ".head" and p.relative_to(home).as_posix().startswith(o.get("--prefix", ""))]
    print(json.dumps({{"Contents": found}}) if found else "")
else: sys.exit("not one of the commands of bucket.py: " + " ".join(a))
"""


@contextlib.contextmanager
def running(tmp_path, monkeypatch):
    """(the folder that stands for the bucket's place, the public address, the folder of the key). In the first: road-commons/ the files, each with a .head beside it; log; and switches: fail, damage (the end of a key), etag, cors, cache."""
    store, keys, bin_ = (tmp_path / n for n in ("store", "keys", "bin"))
    for d in (store / bucket.BUCKET, keys, bin_): d.mkdir(parents=True)

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            f = store / bucket.BUCKET / self.path.partition("?")[0].lstrip("/")
            body, code = (f.read_bytes(), 200) if f.is_file() else (b"", 404)
            slow = (store / "cache").read_text() if (store / "cache").exists() else ""  # a network that puts its own time on what it keeps
            if code == 200 and (part := self.headers.get("Range")):
                lo, hi = map(int, part.removeprefix("bytes=").split("-"))
                body, code = body[lo:hi + 1], 206
            self.send_response(code)
            for k, v in (json.loads(pathlib.Path(f"{f}.head").read_text()) if f.is_file() else {}).items():
                self.send_header(k, "public, max-age=14400" if k == "Cache-Control" and "latest/" in self.path and (slow == "all" or slow == "query" and "?" in self.path) else v)
            self.end(body)

        def end(self, body):
            self.send_header("Content-Length", str(len(body)))
            if (store / "cors").exists():
                self.send_header("Access-Control-Allow-Origin", "*"), self.send_header("Access-Control-Allow-Headers", "Range")
            self.end_headers()
            if self.command == "GET":
                self.wfile.write(body)

        def do_OPTIONS(self):
            self.send_response(204), self.end(b"")

        do_HEAD = do_GET

        def log_message(self, *a):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    (keys / "credentials").write_text("[road-commons]\naws_secret_access_key = very-secret\n"), (keys / "endpoint").write_text("https://store.test\n"), (store / "cors").write_text("")
    (bin_ / "aws").write_text(AWS.format(python=sys.executable)), (bin_ / "aws").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_}:{os.environ['PATH']}"), monkeypatch.setenv("STORE", str(store)), monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "of somebody else")
    monkeypatch.setattr(bucket.time, "sleep", lambda s: None)
    yield store, f"http://127.0.0.1:{server.server_port}", keys
    server.shutdown()


def log(store):
    """[(cp or copy-object, key)] in the order of sending"""
    return [tuple(x.split()) for x in (store / "log").read_text().splitlines()] if (store / "log").exists() else []
