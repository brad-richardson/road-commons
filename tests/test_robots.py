"""robots.txt is read before anything else, and a closed address is never asked for. With a small server on this machine."""
import http.server, json, threading, urllib.request

import pytest

from rst import fetch, provenance, release, robots
from tests.test_provenance import CFG, RECORD, con, done  # noqa: F401  (fixtures)


@pytest.fixture
def site(monkeypatch):
    """(address, what robots.txt answers as [status, text], the paths asked for, waits in seconds). /go leads to /private/a."""
    answer, asked, waits = [200, ""], [], []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.path)
            status, body = answer if self.path == "/robots.txt" else (302, "") if self.path == "/go" else (200, "id,speed\n1,50\n")
            self.send_response(status)
            if self.path == "/go":
                self.send_header("Location", "/private/a")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body.encode())

        def log_message(self, *a):
            pass
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    monkeypatch.setattr(robots.time, "sleep", waits.append)
    robots.HOSTS.clear()
    robots.DECIDED.clear()
    robots.EARLIER.clear()
    yield f"http://127.0.0.1:{s.server_port}", answer, asked, waits
    s.shutdown()
    s.server_close()


def config(url, **more):
    return {"id": "xx", "areas": {"XX": None}, "fetch": {"method": "file", "files": {"a.csv": url}}, **more}


OURS = "User-agent: *\nDisallow: /private/\nAllow: /private/open/\n"


def test_an_open_address_is_fetched_and_robots_read_once(site, tmp_path):
    url, answer, asked, waits = site
    answer[1] = OURS
    cfg = config(url + "/private/open/a") | {"fetch": {"method": "file", "files": {"a.csv": url + "/private/open/a", "b.csv": url + "/b"}}}
    fetch.fetch(cfg, tmp_path, ["XX"])
    assert asked == ["/robots.txt", "/private/open/a", "/b"] and not waits
    said = json.loads((tmp_path / "robots.json").read_text())[url]
    assert (said["status"], said["text"]) == (200, OURS) and robots.problems(cfg, tmp_path) == ([], [])


@pytest.mark.parametrize("text", [OURS, "User-agent: road-data-pipeline\nDisallow: /private/a\n\nUser-agent: *\nDisallow:\n", "User-agent: *\nDisallow: /*/a$\n"])
def test_a_closed_address_is_not_asked_for(site, tmp_path, text):
    url, answer, asked, _ = site
    answer[1] = text
    with pytest.raises(SystemExit, match="closes the address to scripts: .*/private/a"):
        fetch.fetch(config(url + "/private/a"), tmp_path, ["XX"])
    assert asked == ["/robots.txt"] and not (tmp_path / "XX/a.csv").exists()


@pytest.mark.parametrize("name", ["ClaudeBot", "Claude-User", "Claude-SearchBot", "Claude-Web", "anthropic-ai", "claudebot"])
def test_rules_for_claude_are_ours_too(site, tmp_path, name):
    url, answer, asked, waits = site
    answer[1] = f"User-agent: *\nDisallow: /b\n\nUser-agent: GPTBot\nUser-agent: {name}\nDisallow: /a  # not for us\nCrawl-delay: 5\n"
    for path in ("/a", "/b"):  # closed for Claude, closed for everybody
        robots.HOSTS.clear()
        with pytest.raises(SystemExit, match="closes the address to scripts"):
            fetch.fetch(config(url + path), tmp_path, ["XX"])
    assert set(asked) == {"/robots.txt"}
    said = json.loads((tmp_path / "robots.json").read_text())[url]
    assert name in robots.why_not(url + "/a", said) and robots.why_not(url + "/c", said) is None
    robots.ask(url + "/c"), robots.ask(url + "/c")
    assert round(waits[-1]) == 5  # the slowest of the delays


def test_rules_for_other_robots_are_not_ours():
    said = {"read_at": "2026-12-22T05:00:00Z", "status": 200, "text": "User-agent: GPTBot\nDisallow: /\n\nUser-agent: ClaudeBot\nAllow: /\n"}
    assert robots.why_not("https://example.org/a", said) is None


def test_a_redirect_to_a_closed_address_is_not_followed(site, tmp_path):
    url, answer, asked, _ = site
    answer[1] = OURS
    with pytest.raises(SystemExit, match="closes"):
        fetch.fetch(config(url + "/go"), tmp_path, ["XX"])
    assert asked == ["/robots.txt", "/go"]


def test_a_redirect_to_a_new_host_stops_the_first_run(site, tmp_path):
    url, _, asked, _ = site
    seen, rules = [], ["User-agent: *\nDisallow:\n"]

    class Other(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.path)
            go = self.path.startswith("/from")
            body = rules[0] if self.path == "/robots.txt" else "" if go else "id\n1\n"
            self.send_response(302 if go else 200)
            if go:
                self.send_header("Location", url + "/a")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body.encode())

        def log_message(self, *a):
            pass
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Other)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    cfg = config(f"http://127.0.0.1:{s.server_port}/from")
    try:
        with pytest.raises(SystemExit, match="sends us on to another host"):
            fetch.fetch(cfg, tmp_path, ["XX"])
        assert asked == ["/robots.txt"] and url in json.loads((tmp_path / "robots.json").read_text())  # looked up and kept, nothing fetched
        robots.HOSTS.clear()
        fetch.fetch(cfg, tmp_path, ["XX"])  # the next run
        assert asked == ["/robots.txt", "/robots.txt", "/a"] and (tmp_path / "XX/a.csv").exists()
        robots.HOSTS.clear()
        with pytest.raises(SystemExit, match="another host"):  # another source has not seen it
            fetch.fetch(cfg, tmp_path / "other", ["XX"])
        robots.HOSTS.clear(), robots.EARLIER.clear(), robots.FOLDER.__setitem__(0, None)  # a script without a source
        ask = lambda: robots.opened(urllib.request.Request(cfg["fetch"]["files"]["a.csv"]), 10).read()
        with pytest.raises(SystemExit, match="robots.earlier"):
            ask()
        robots.HOSTS.clear()
        robots.earlier(url)
        assert ask() == b"id,speed\n1,50\n"
    finally:
        s.shutdown()
        s.server_close()


@pytest.mark.parametrize("status, goes_on", [(404, True), (403, True), (401, True), (500, False), (503, False), (429, False)])
def test_no_robots_txt_means_no_rules_and_a_failing_one_stay_away(site, tmp_path, status, goes_on):
    url, answer, asked, _ = site
    answer[:] = [status, "User-agent: *\nDisallow: /\n"]  # the text of an error page does not count
    if goes_on:
        fetch.fetch(config(url + "/a"), tmp_path, ["XX"])
        assert asked == ["/robots.txt", "/a"]
    else:
        with pytest.raises(SystemExit, match=f"could not be read .*{status}.*stay away"):
            fetch.fetch(config(url + "/a"), tmp_path, ["XX"])
        bad, notes = robots.problems(config(url + "/a"), tmp_path)
        assert set(asked) == {"/robots.txt"} and "the owner decides" in bad[0] and not notes


def test_no_answer_means_stay_away(site, tmp_path):
    with pytest.raises(SystemExit, match="could not be read"):
        fetch.fetch(config("http://127.0.0.1:9/a"), tmp_path, ["XX"])


def test_downloads_and_robots_use_the_same_certificates():
    https = [h for h in robots.OPENER.handlers if isinstance(h, urllib.request.HTTPSHandler)]
    assert [h._context for h in https] == [robots.TLS]


def test_crawl_delay_is_kept_between_requests(site):
    url, answer, asked, waits = site
    answer[1] = "User-agent: *\nCrawl-delay: 10\nDisallow:\n"
    for _ in range(3):
        robots.ask(url + "/a")
    assert asked == ["/robots.txt"] and [round(w) for w in waits] == [10, 20]  # sleep does not sleep here, so the turns add up


def test_the_licence_page_is_looked_up_too(site, tmp_path):
    url, answer, asked, _ = site
    answer[1] = OURS
    with pytest.raises(SystemExit, match="closes"):
        provenance.save_evidence(config(url, licence_evidence={"page.html": {"url": url + "/private/page"}}), tmp_path)
    assert asked == ["/robots.txt"]


def test_only_a_reasoned_and_dated_exception_opens_one_host(site, tmp_path):
    url, answer, asked, _ = site
    answer[1] = OURS
    host = url.removeprefix("http://")
    for wrong in (True, {}, {"reason": "they said yes"}, {"reason": "", "decided_on": "2026-12-22"}, {"reason": "a", "decided_on": "soon"}):
        with pytest.raises(SystemExit, match="needs a reason"):
            fetch.fetch(config(url + "/private/a", robots_exceptions={host: wrong}), tmp_path, ["XX"])
    cfg = config(url + "/private/a", robots_exceptions={host: {"reason": "the publisher wrote that we may", "decided_on": "2026-12-22"}})
    fetch.fetch(cfg, tmp_path, ["XX"])
    assert asked == ["/robots.txt", "/private/a"]
    bad, notes = robots.problems(cfg, tmp_path)
    assert not bad and "the publisher wrote" in notes[0]
    with pytest.raises(SystemExit, match="closes"):  # the next source does not have it
        fetch.fetch(config(url + "/private/a"), tmp_path / "other", ["XX"])


def test_data_from_a_closed_address_is_not_released_until_it_is_fetched_from_an_open_one(done):  # noqa: F811
    raw, out = done
    path, said = raw / "robots.json", {"read_at": "2026-12-22T05:00:00Z", "status": 200}
    problems = lambda: provenance.publish_problems(CFG, lambda a: RECORD, [RECORD], raw, out)[0]
    path.write_text(json.dumps({"https://roads.test": said | {"text": "User-agent: *\nDisallow: /a.csv\n"}}))
    assert "closes the address to scripts: https://roads.test/a.csv" in problems()[0]
    path.write_text(json.dumps({"https://roads.test": said | {"text": "User-agent: *\nDisallow: /b.csv\n"}}))
    assert problems() == []
    path.unlink()
    assert "was not read yet" in problems()[0]


def test_a_file_a_person_downloaded_does_not_count(tmp_path):
    (tmp_path / "XX").mkdir()
    (tmp_path / "XX/state.json").write_text(json.dumps({"files": {"a": {"url": "https://example.org/page", "name_at_publisher": "a.zip"}}}))
    cfg = config("file:///somewhere/*a.zip")
    cfg["fetch"]["by_hand"] = "https://example.org/page"
    assert robots.addresses(cfg, tmp_path) == ([], [])


def test_the_database_asks_too(site, con, tmp_path):  # noqa: F811
    """A sample may let DuckDB open an address by itself."""
    from rst import validate
    url, answer, asked, _ = site
    answer[1] = OURS
    out = tmp_path / "out"
    (out / "speed_limits").mkdir(parents=True)
    con.execute(f"copy (select '1' source_record_id, '50' speed_limit_original, 'XX' area, ST_GeomFromText('POINT (1 1)') geometry) to '{out}/speed_limits/XX.parquet'")
    sample = {"against": "x", "max_offset_m": 1, "sql": f"select * from ST_Read('/vsicurl/{url}/private/a')"}
    with pytest.raises(SystemExit, match="closes"):
        validate.check_file_sample(CFG | {"sample": sample}, tmp_path, out, ["XX"], tmp_path)
    assert asked == ["/robots.txt"]


def test_the_sample_from_the_api_asks_too(site, con, tmp_path):  # noqa: F811
    from rst import validate
    url, answer, asked, _ = site
    answer[1] = OURS
    cfg = CFG | {"fetch": {"method": "socrata", "url": f"{url}/private/a", "key": "id", "area_column": "state", "totals": {}}}
    (tmp_path / "speed_limits").mkdir()
    con.execute("copy (select '1' source_record_id, '50' speed_original, 50.0 speed_limit, 1.0 length_source_m, 'XX' area, ST_GeomFromText('LINESTRING (1 1, 2 2)') geometry) "
                f"to '{tmp_path}/speed_limits/XX.parquet'")
    with pytest.raises(SystemExit, match="closes"):
        validate.check_sample(cfg, tmp_path, tmp_path, ["XX"], tmp_path)
    assert asked == ["/robots.txt"]


def test_only_addresses_that_are_asked_for_count(tmp_path):
    cfg = config("https://a.org/{code}", licence_evidence={"p": {"url": "https://b.org/p", "says": ["see https://c.org/licence)"]}},
                 sample={"against": "https://d.org", "sql": "from ST_Read('/vsizip//vsicurl/https://e.org/x.zip/x.shp')", "requests": {"l": {"url": "https://f.org/q"}}})
    cfg["areas"] = {"XX": "7"}
    assert robots.addresses(cfg, tmp_path) == (["https://a.org/7"], ["https://b.org/p", "https://e.org/x.zip/x.shp", "https://f.org/q"])


@pytest.fixture
def gate(monkeypatch):
    """(address, robots.txt, [(path, cookie sent)]). /get/<x> sets a cookie for x and leads to /file/<x>, which leads back without it."""
    text, asked = [""], []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            what, x = (self.path.strip("/").split("/") + [""])[:2]
            sent = self.headers.get("Cookie")
            asked.append((self.path, sent))
            body = text[0] if what == "robots.txt" else "id\n1\n" if what == "file" and sent == f"pass={x}" else ""
            self.send_response(200 if body or what == "robots.txt" else 302)
            if what == "get":
                self.send_header("Set-Cookie", f"pass={x}; Path=/; Max-Age=60")
            if not body and what != "robots.txt":
                self.send_header("Location", f"/file/{x}" if what == "get" else f"/get/{x}")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body.encode())

        def log_message(self, *a):
            pass
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    monkeypatch.setattr(robots.time, "sleep", lambda s: None)
    robots.HOSTS.clear()
    robots.DECIDED.clear()
    robots.EARLIER.clear()
    yield f"http://127.0.0.1:{s.server_port}", text, asked
    s.shutdown()
    s.server_close()


def test_a_cookie_lives_for_one_download_and_is_written_nowhere(gate, tmp_path):
    url, _, asked = gate
    files = {"a.csv": url + "/get/a", "b.csv": url + "/get/b"}
    fetch.fetch({"id": "xx", "areas": {"XX": None}, "fetch": {"method": "file", "cookies": True, "files": files}}, tmp_path, ["XX"])
    assert asked == [("/robots.txt", None), ("/get/a", None), ("/file/a", "pass=a"), ("/get/b", None), ("/file/b", "pass=b")]
    assert not [p for p in tmp_path.rglob("*") if p.is_file() and b"pass=" in p.read_bytes()]


def test_without_the_setting_no_cookie_is_kept(gate, tmp_path):
    url, _, asked = gate
    with pytest.raises(SystemExit, match="failed"):
        fetch.fetch(config(url + "/get/a"), tmp_path, ["XX"])
    assert not any(cookie for _, cookie in asked)


def test_a_cookie_opens_no_closed_address(gate, tmp_path):
    url, text, asked = gate
    text[0] = "User-agent: *\nDisallow: /file/\n"
    with pytest.raises(SystemExit, match="closes"):
        fetch.fetch({"id": "xx", "areas": {"XX": None}, "fetch": {"method": "file", "cookies": True, "files": {"a.csv": url + "/get/a"}}}, tmp_path, ["XX"])
    assert [p for p, _ in asked] == ["/robots.txt", "/get/a"]
