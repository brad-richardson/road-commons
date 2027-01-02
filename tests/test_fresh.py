"""The freshness check: what counts as changed, robots.txt first, refusals end the talk with a host. With a small server on this machine."""
import hashlib, http.server, json, threading

import pytest

from rst import fresh, look, robots

FILE = {"etag": "", "last_modified": "Tue, 01 Dec 2026 08:33:40 GMT", "bytes": "10", "pulled_at": "2026-12-22T07:00:00Z", "url": ""}


@pytest.mark.parametrize("known, reply, verdict", [
    ({"etag": '"a"'}, {"ETag": '"a"', "Last-Modified": "Wed, 02 Dec 2026 08:33:40 GMT"}, "unchanged"),
    ({"etag": '"a"'}, {"ETag": '"b"'}, "changed"),
    ({"etag": 'W/"a---gzip8--gzip--gzip"'}, {"ETag": '"a---gzip8--gzip"'}, "unchanged"),
    ({}, {"Last-Modified": "2026-12-01T08:33:40Z", "Content-Length": "10"}, "unchanged"),
    ({}, {"Last-Modified": "Tue, 01 Dec 2026 08:33:40 GMT", "Content-Length": "11"}, "changed"),
    ({}, {"Last-Modified": "Tue, 01 Dec 2026 08:33:40 GMT", "Content-Length": "0"}, "unchanged"),
    ({}, {"Content-Length": "10"}, "unchanged"), ({}, {"Content-Length": "12"}, "cannot tell"), ({}, {"Content-Length": "110"}, "changed"), ({}, {}, "cannot tell")])
def test_files(known, reply, verdict):
    assert fresh.compare("head", FILE | known, reply)[0] == verdict


def test_services_say_when_they_were_edited():
    layer = lambda ms: json.dumps({"editingInfo": {"dataLastEditDate": ms}}).encode()
    assert fresh.compare("arcgis", FILE, layer(1798000000000))[0] == "changed" and fresh.compare("arcgis", FILE, layer(1700000000000))[0] == "unchanged"
    assert fresh.compare("arcgis", FILE, b"{}")[0] == "cannot tell" and fresh.compare("arcgis", FILE, b'{"error": {"code": 400}}')[0] == "gone"
    assert fresh.compare("socrata", FILE, b'{"rowsUpdatedAt": 1798000000}')[0] == "changed"
    assert [fresh.compare("collection", FILE, reply)[0] for reply in (b'{"updated": "2026-11-04T21:32:20Z"}', b'{"updated": "2026-12-23T21:32:20Z"}', b"{}")] == ["unchanged", "changed", "cannot tell"]


def test_licence_pages():
    page = b"<p>Open  under <b>CC BY 4.0</b></p>"
    assert fresh.compare("page", {"says": ["Open under CC BY 4.0"]}, page)[0] == "same words"
    assert fresh.compare("page", {"says": ["CC BY 4.0", "for any use"]}, page) == ("WORDS GONE", "", "for any use")
    assert fresh.compare("page", {"says": ["x"], "saved_sha256": hashlib.sha256(page).hexdigest()}, page)[0] == "unchanged"
    assert fresh.compare("page", {"sha256": "0" * 64}, b"%PDF")[0] == "WORDS GONE"


def test_what_is_asked():
    ask = lambda fetch, url="https://a.org/x": fresh.requests({"fetch": fetch}, [FILE | {"url": url}])[0]
    assert ask({"method": "file", "by_hand": "https://a.org/page"})[2] is None and ask({"method": "file"})[2] == "head"
    assert ask({"method": "file", "by_hand": {"a.csv": "https://a.org/1", "b.csv": "https://a.org/2", "c.csv": "https://a.org/1"}})[1] == "https://a.org/1 https://a.org/2"
    assert ask({"method": "file", "cookies": True})[3]["cookies"]
    assert ask({"method": "arcgis"}, "https://a.org/FeatureServer/0/query?f=geojson")[1] == "https://a.org/FeatureServer/0?f=json"
    layer, book = FILE | {"url": "https://a.org/FeatureServer/0/query?where=1", "name": "roads.json", "area": "XX"}, FILE | {"url": "https://a.org/volumes.xlsx", "name": "v.xlsx", "area": "XX"}
    assert [a[1:3] for a in fresh.requests({"fetch": {"method": "arcgis"}}, [book, layer])] == [("https://a.org/FeatureServer/0?f=json", "arcgis"), ("https://a.org/volumes.xlsx", "head")]
    assert ask({"method": "socrata"}, "https://a.org/resource/abcd-1234.csv?$limit=1")[1] == "https://a.org/api/views/abcd-1234.json"


def test_what_lies_on_the_disk_is_what_is_compared(tmp_path):
    ask = lambda name, rows: {"url": f"https://a.org/{name}/FeatureServer/0/query?f=geojson&where=%28x+%3E+0%29&resultRecordCount=9", "bytes": 1, "sha256": "0", "modified": None}
    (tmp_path / "XX").mkdir()
    (tmp_path / "XX/state.json").write_text(json.dumps({"files": {f"{n}.0000{i}.json.gz": ask(n, 5) for n in ("roads", "paths") for i in (1, 2)}, "retrieved_at": "2026-12-22T07:00:00Z",
                                                        "layers": {"roads": {"server": {"rows": 5, "edited": 1797764792916}}, "paths": {"server": {"rows": None, "edited": None}}}}))
    here = fresh.held(tmp_path, "s")
    assert [(r["name"], r["files"], r["rows"]) for r in here] == [("roads.json.gz", 2, 5), ("paths.json.gz", 2, None)]
    asks = fresh.requests({"fetch": {"method": "arcgis"}}, here)
    assert sorted(a[:3] for a in asks) == [("data", "https://a.org/paths/FeatureServer/0?f=json", "arcgis"), ("data", "https://a.org/roads/FeatureServer/0?f=json", "arcgis"),
                                           ("rows", "https://a.org/roads/FeatureServer/0/query?where=%28x+%3E+0%29&returnCountOnly=true&f=json", "count")]
    edited = lambda ms: json.dumps({"editingInfo": {"dataLastEditDate": ms}}).encode()  # the server's own day decides, not the day of the download
    assert [fresh.compare("arcgis", here[0], edited(ms))[0] for ms in (1797764792916, 1797764799999)] == ["unchanged", "changed"]


def test_counts(tmp_path):
    wfs = "https://a.org/ows?service=WFS&version=2.0.0&request=GetFeature&typeNames=a:b&outputFormat=csv&count=10&startIndex=0"
    assert fresh.counting("file", wfs) == "https://a.org/ows?service=WFS&version=2.0.0&request=GetFeature&typeNames=a:b&resultType=hits"
    assert fresh.counting("file", wfs.replace("2.0.0", "1.0.0")) is None and fresh.counting("file", "https://a.org/x.zip") is None
    say = lambda rows, reply: fresh.compare("count", {"rows": rows}, reply)
    assert say(5, b'<wfs:FeatureCollection numberMatched="5" numberReturned="0"/>') == ("same count", "5 rows", "5 rows") and say(5, b'{"count": 6}') == ("changed", "5 rows", "6 rows")
    assert say(None, b'<x numberOfFeatures="7"/>') == ("cannot tell", "", "7 rows") and say(5, b'{"error": {"code": 400}}')[0] == "gone"
    (tmp_path / "x.geojson").write_text('{"type": "FeatureCollection", "features": [{"type": "Feature"}, {"type":"Feature"}]}'), (tmp_path / "x.csv").write_text('a,b\n1,"2\n3"\n')
    assert [fresh.rows_in(tmp_path / n) for n in ("x.geojson", "x.csv", "none")] == [2, 1, None]
    assert fresh.compare("count", {"paths": [tmp_path / "x.geojson", tmp_path / "x.csv"]}, b'<x numberMatched="3"/>')[0] == "same count"
    pages = [{"url": wfs.replace("startIndex=0", f"startIndex={i}"), "name": f"p{i}.csv", "area": "XX", "path": tmp_path / "x.csv"} for i in (0, 10)]
    (one,) = fresh.requests({"fetch": {"method": "file"}}, pages)
    assert one[2] == "count" and fresh.compare("count", one[3], b'<x numberMatched="2"/>') == ("same count", "2 rows", "2 rows")


def test_a_new_year_beside_the_old_one(tmp_path):
    old, new = [f'<a href="/files/counts_{y}.csv">'.encode() for y in (2024, 2025)]
    (tmp_path / "page.html").write_bytes(old + b'<img src="logo.png">')
    say = lambda page: fresh.compare("links", {"path": tmp_path / "page.html"}, page)
    assert say(old) == ("same files", "1 files", "1 files") and say(old + new) == ("new files", "1 files", "2 files /files/counts_2025.csv") and say(b"no link")[0] == "cannot tell"


def test_a_talk_with_a_host(monkeypatch, tmp_path):
    asked, waits = [], []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append((self.command, self.path))
            body = b"User-agent: *\nDisallow: /closed\n" if self.path == "/robots.txt" else b"CC0"
            self.send_response(403 if self.path == "/no" else 200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command == "GET":
                self.wfile.write(body)
        do_HEAD = do_GET

        def log_message(self, *a):
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("RST_TMP", str(tmp_path))
    monkeypatch.setattr(robots.time, "sleep", waits.append)
    robots.HOSTS.clear()
    url = f"http://127.0.0.1:{server.server_port}"
    licence = {"says": ["CC0"], "name": "page"}
    rows = list(fresh.run([("a", "data", url + "/f", "head", FILE | {"bytes": "3"}), ("a", "licence", url + "/l", "page", licence), ("b", "licence", url + "/l", "page", licence),
                           ("b", "data", url + "/closed", "head", FILE), ("c", "data", url + "/no", "head", FILE), ("c", "licence", url + "/l2", "page", licence), ("d", "data", "", None, "by hand")]))
    server.shutdown()
    server.server_close()
    assert [r["verdict"] for r in rows] == ["unchanged", "same words", "same words", "not asked", "no answer", "not asked", "not asked"]
    assert asked == [("GET", "/robots.txt"), ("HEAD", "/f"), ("GET", "/l"), ("HEAD", "/no")] and fresh.STEP in waits
    assert "left alone" in rows[5]["note"] and rows[6]["note"] == "by hand"


def test_sent_on_to_another_host(monkeypatch, tmp_path):
    monkeypatch.setenv("RST_HOSTS", str(tmp_path)); monkeypatch.setattr(fresh.time, "sleep", lambda s: asked.append("wait"))
    asked = []

    def page(url, head, cookies):
        asked.append(url)
        if "b.org" in url:
            return "headers"
        raise SystemExit(f"a.org sends us on to another host, which was not asked: https://b.org/f.zip?x=1" if url.endswith("/f") else "a.org answered 404: " + url)
    monkeypatch.setattr(look, "page", page); monkeypatch.setattr(look, "rules_of", lambda known, origin: asked.append(origin))
    assert fresh.answer("https://a.org/f", True, False) == "headers" and asked == ["https://a.org/f", "https://b.org", "wait", "https://b.org/f.zip?x=1"]
    with pytest.raises(SystemExit, match="404"):
        fresh.answer("https://a.org/g", True, False)
    monkeypatch.setattr(look, "page", lambda *a, **k: (_ for _ in ()).throw(SystemExit("a.org sends us on to another host, which was not asked: https://b.org/f.zip?X-Goog-Signature=1")))
    with pytest.raises(SystemExit, match="signed"):
        fresh.answer("https://a.org/f", True, False)


def test_parts_go_into_one_table():
    row = lambda s, v: {"source": s, "about": "data", "address": "x", "verdict": v}
    assert [r["verdict"] for r in fresh.merged([row("b", "old"), row("a", "old")], [row("b", "new")])] == ["old", "new"]
