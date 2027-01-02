"""Asks our addresses, the new and the old, one of every kind, as browsers and DuckDB do. For the days around a move; README.md says when.

uv run python website/addresses.py files     the two addresses of the files: latest.json, tables of each edition, the tiles of the map in parts and for the site, the example in DuckDB
uv run python website/addresses.py site      the two addresses of the site, with www and http: every file, where the old ones lead to, and that no proxy stands before GitHub
uv run python website/addresses.py           both

Changes nothing. Exit code 1 if something is wrong. The addresses are those of rst/hosting.yaml."""
import json, pathlib, sys, urllib.error, urllib.request

import figures, map_files
from rst import hosting, public_names

PUBLIC = pathlib.Path(__file__).resolve().parent / "public"
NEW, OLD = hosting.NOW, hosting.BEFORE
bad = []


class Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):
        return None


def ask(url, method="GET", **headers):
    """(status, headers, body), without following a redirect."""
    request = urllib.request.Request(url, method=method, headers={"User-Agent": "road-commons-check/1", "Accept-Encoding": "identity", **{k.replace("_", "-"): v for k, v in headers.items()}})
    try:
        with urllib.request.build_opener(Stay).open(request, timeout=30) as r:
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


def look(what, test):
    """test returns what is wrong, or nothing."""
    try:
        wrong = test()
    except Exception as e:  # no such name, no certificate, no answer
        wrong = f"{type(e).__name__}: {e}"
    print(f"{'FAILED' if wrong else 'ok':6} {what}" + (f": {wrong}" if wrong else ""), flush=True)
    bad.extend([what] if wrong else [])


def files(base):
    ours = figures.our_files() or {"files": {}}
    tables = {f["path"].split("/")[0]: f for fs in ours["files"].values() for f in sorted(fs, key=lambda f: -f["bytes"])}  # a small one of each edition
    tiles = map_files.setting()

    def latest():
        status, _, body = ask(f"{base}/latest/latest.json")
        return f"answers {status}" if status != 200 else "" if public_names.ours(json.loads(body))["edition"] == ours.get("edition") else f"release {public_names.ours(json.loads(body))['edition']}, the page has {ours.get('edition')}"

    def table(f):
        status, h, body = ask(f"{base}/{f['path']}", Range="bytes=0-3")
        return "" if (status, body, h["Content-Range"]) == (206, b"PAR1", f"bytes 0-3/{f['bytes']}") else f"answers {status}, {h['Content-Range']}, {body[:20]!r}"

    def part(origin):
        status, h, body = ask(f"{base}/map/{tiles['name']}", Range="bytes=0-6", Origin=origin)
        if (status, body, h["Content-Range"]) != (206, b"PMTiles", f"bytes 0-6/{tiles['bytes']}"):
            return f"answers {status}, {h['Content-Range']}, {body[:20]!r}"
        return "" if h["Access-Control-Allow-Origin"] in ("*", origin) else f"not allowed for this site: {h['Access-Control-Allow-Origin']}"

    def preflight(origin):
        status, h, _ = ask(f"{base}/map/{tiles['name']}", "OPTIONS", Origin=origin, Access_Control_Request_Method="GET", Access_Control_Request_Headers="range")
        return "" if status in (200, 204) and h["Access-Control-Allow-Origin"] in ("*", origin) and "range" in (h["Access-Control-Allow-Headers"] or "").lower() else f"answers {status}, {h['Access-Control-Allow-Origin']}, {h['Access-Control-Allow-Headers']}"

    def query():
        import duckdb
        rows = duckdb.connect().execute(figures.example()).fetchall()
        return "" if rows else "no rows"

    look(f"{base}/latest/latest.json", latest)
    for f in tables.values():
        look(f"{base}/{f['path']}, a part", lambda: table(f))
    for origin in (NEW["site"], "/".join(OLD["site"].split("/")[:3])):
        look(f"{base}/map/{tiles['name']}, a part, for {origin}", lambda: part(origin))
        look(f"{base}/map/{tiles['name']}, the question before it, for {origin}", lambda: preflight(origin))
    look(f"{base}, the example in DuckDB", query)


def site():
    names = sorted(p.relative_to(PUBLIC).as_posix() for p in PUBLIC.rglob("*") if p.is_file() and p.name != "CNAME")
    host = NEW["site"].removeprefix("https://")

    def file(url, name):
        status, h, body = ask(url)
        if status != 200: return f"answers {status} {h['Location'] or ''}"
        if h["cf-ray"]: return "comes through Cloudflare's proxy; set the record to DNS only"
        return "" if body == (PUBLIC / name).read_bytes() else "not the file in website/public/; is the last build released?"

    def leads(url, goal):
        """The browser takes the # part along to the new address, as long as no step has its own."""
        steps = [url]
        while len(steps) < 6:
            status, h, _ = ask(steps[-1])
            if status not in (301, 302, 307, 308): break
            if "#" in h["Location"]: return f"{steps[-1]} has a # part of its own: {h['Location']}"
            steps.append(h["Location"])
        return "" if status == 200 and steps[-1] == goal and len(steps) > 1 else f"{' > '.join(steps)} answers {status}"

    for name in ("", *names):
        look(f"{NEW['site']}/{name}", lambda: file(f"{NEW['site']}/{name}", name or "index.html"))
    for start in (f"http://{host}", f"http://www.{host}", f"https://www.{host}", OLD["site"], OLD["site"].replace("https:", "http:")):
        for name in ("", "license-request.html", "sources.csv", "preview.png"):
            look(f"{start}/{name} leads to {NEW['site']}/{name}", lambda: leads(f"{start}/{name}", f"{NEW['site']}/{name}"))


if __name__ == "__main__":
    what = [a for a in sys.argv[1:]] or ["files", "site"]
    if set(what) - {"files", "site"}:
        sys.exit(__doc__)
    if "files" in what:
        files(NEW["base"]), files(OLD["base"])
    if "site" in what:
        site()
    sys.exit(f"{len(bad)} wrong" if bad else print("all addresses work"))
