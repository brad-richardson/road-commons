"""429, errors and turns: when a server has had enough, all programs stop. With a small server on this machine."""
import http.server, json, subprocess, sys, threading, time, urllib.request

import pytest

from rst import fetch, hosts, look, robots


@pytest.fixture
def site(monkeypatch):
    """(address, answers still to give as (status, headers), the paths asked for, waits, the most requests at one time)"""
    answers, asked, waits, busy, most, lock = [], [], [], [0], [0], threading.Lock()

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            with lock:
                busy[0] += 1
                most[0] = max(most[0], busy[0])
            threading.Event().wait(0.02)
            asked.append(self.path)
            status, headers = (404, {}) if self.path == "/robots.txt" else answers.pop(0) if answers else (200, {})
            with lock:
                busy[0] -= 1
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k, v)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *a):
            pass
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    monkeypatch.setattr(time, "sleep", waits.append)
    robots.HOSTS.clear(), robots.DECIDED.clear(), robots.EARLIER.clear()
    yield f"http://127.0.0.1:{s.server_port}", answers, asked, waits, most
    s.shutdown()
    s.server_close()


def pages(asked):
    return [p for p in asked if p != "/robots.txt"]


def config(url, n=1):
    return {"id": "xx", "areas": {f"A{i}": str(i) for i in range(n)}, "fetch": {"method": "file", "files": {"a": url + "/{code}"}}}


@pytest.mark.parametrize("headers", [{}, {"Retry-After": "61"}, {"Retry-After": "Wed, 21 Oct 2099 07:28:00 GMT"}, {"Retry-After": "soon"}])
def test_the_first_429_ends_it_for_every_program(site, tmp_path, headers):
    url, answers, asked, waits, _ = site
    answers += [(429, headers)] * 9
    cfg = config(url, 8)
    with pytest.raises(SystemExit, match="answered 429.*closed for a day"):
        fetch.fetch(cfg, tmp_path, list(cfg["areas"]))
    assert len(pages(asked)) == 1 and not waits  # one request, though eight areas were waiting
    robots.HOSTS.clear()  # the next programs: a fetch, a licence page, a look
    for again in (lambda: fetch.fetch(cfg, tmp_path, ["A0"]), lambda: robots.opened(urllib.request.Request(url + "/other"), 5), lambda: look.page(url + "/other"), lambda: robots.read(url)):
        with pytest.raises(robots.Closed, match="answered 429.*until tomorrow"):
            again()
    assert len(pages(asked)) == 1


def test_a_429_that_look_gets_stops_fetch_too(site, tmp_path):
    url, answers, asked, _, _ = site
    with pytest.raises(SystemExit, match="call again"):
        look.page(url + "/a")
    answers.append((429, {}))
    for _ in range(2):
        with pytest.raises(robots.Closed, match="429"):
            look.page(url + "/a")
    with pytest.raises(robots.Closed, match="until tomorrow"):
        fetch.fetch(config(url), tmp_path, ["A0"])
    assert pages(asked) == ["/a"]


@pytest.mark.parametrize("ask", ["fetch", "look"])
def test_a_short_retry_after_allows_one_wait_a_day(site, ask):
    url, answers, asked, waits, _ = site
    if ask == "look":
        with pytest.raises(SystemExit, match="call again"):
            look.page(url + "/a")
    get = (lambda: fetch.get(url + "/a", {})) if ask == "fetch" else lambda: look.page(url + "/a")
    answers.append((429, {"Retry-After": "30"}))
    get()
    assert len(pages(asked)) == 2 and round(max(waits)) == 30
    answers.append((429, {"Retry-After": "30"}))  # another request, later the same day
    with pytest.raises(robots.Closed, match="closed for a day"):
        get()
    assert len(pages(asked)) == 3


def test_a_second_429_after_the_wait_ends_it(site):
    url, answers, asked, _, _ = site
    answers += [(429, {"Retry-After": "5"})] * 5
    with pytest.raises(robots.Closed, match="closed for a day"):
        fetch.get(url + "/a", {})
    assert len(pages(asked)) == 2


def test_a_429_inside_a_reply_counts(site, monkeypatch):
    url, _, asked, _, _ = site
    monkeypatch.setattr(fetch.json, "loads", lambda text, real=json.loads: {"error": {"code": 429, "message": "too many"}} if text == b"{}" else real(text))
    for _ in range(2):
        with pytest.raises(robots.Closed, match="429"):
            fetch.arcgis_json(url + "/query", {})
    assert len(pages(asked)) == 1


def test_a_429_for_robots_txt_closes_the_host(monkeypatch):
    asked = []

    def urlopen(req, **kw):
        asked.append(req.full_url)
        raise urllib.error.HTTPError(req.full_url, 429, "x", {}, None)
    monkeypatch.setattr(robots.urllib.request, "urlopen", urlopen)
    assert robots.read("https://example.org")["status"] == 429 and asked == ["https://example.org/robots.txt"]
    with pytest.raises(robots.Closed, match="until tomorrow"):
        robots.read("http://example.org:80")  # the same host


@pytest.mark.parametrize("status", [500, 503, 408])
def test_three_tries_after_an_error_and_then_the_run_stops(site, tmp_path, status, capsys):
    url, answers, asked, waits, _ = site
    answers += [(status, {})] * 99
    cfg = config(url, 8)
    with pytest.raises(SystemExit, match="failed: .*A7"):
        fetch.fetch(cfg, tmp_path, list(cfg["areas"]))
    assert len(pages(asked)) == 3 and len(waits) == 2 and "3 failures in a row" in capsys.readouterr().out
    answers.clear()
    fetch.fetch(cfg, tmp_path, list(cfg["areas"]))  # the next run asks again
    assert len(pages(asked)) == 11


def test_two_errors_are_forgiven(site):
    url, answers, asked, _, _ = site
    answers += [(503, {}), (500, {})]
    fetch.get(url + "/a", {})
    assert len(pages(asked)) == 3


def test_a_timeout_counts_like_an_error(monkeypatch):
    tried = []

    def once():
        tried.append(1)
        raise TimeoutError("timed out")
    monkeypatch.setattr(time, "sleep", lambda s: None)
    for _ in range(2):
        with pytest.raises(fetch.ServerGone, match="timed out"):
            fetch.retrying(once, "https://example.org/a")
    assert len(tried) == 3


def test_a_403_closes_the_host_to_what_is_still_in_the_queue(site, tmp_path):
    url, answers, asked, _, _ = site
    answers.append((403, {}))
    with pytest.raises(SystemExit, match="Look at the rules"):
        look.page(url + "/")
    with pytest.raises(SystemExit, match="answered 403"):  # the root refuses
        look.page(url + "/")
    for ask in (lambda: look.page(url + "/service"), lambda: fetch.get(url + "/service", {}), lambda: robots.opened(urllib.request.Request(url + "/service"), 5)):
        with pytest.raises(robots.Closed, match="answered 403.*whole host is closed.*until tomorrow"):
            ask()
    code = f"import urllib.request; from rst import robots; robots.opened(urllib.request.Request('{url}/other'), 20).close()"
    other = subprocess.run([sys.executable, "-c", code], cwd=robots.pathlib.Path(__file__).resolve().parent.parent, capture_output=True, text=True)
    assert other.returncode and "whole host is closed" in other.stderr and pages(asked) == ["/"]


@pytest.mark.parametrize("status", [401, 403])
def test_a_refused_address_is_not_asked_for_again(site, status, monkeypatch):
    url, answers, asked, _, _ = site
    monkeypatch.setattr(hosts, "SHARED", ("127.0.0.1",))  # a server of many owners: only the address is closed
    answers.append((status, {}))
    with pytest.raises(RuntimeError, match=str(status)):
        fetch.get(url + "/a", {"x": 1})
    with pytest.raises(robots.Closed, match="do not try another way"):
        fetch.get(url + "/a", {"x": 1})
    fetch.get(url + "/b", {})
    assert pages(asked) == ["/a?x=1", "/b?"] or pages(asked) == ["/a?x=1", "/b"]


def test_one_request_at_a_time_to_a_host(site, tmp_path):
    url, _, asked, _, most = site
    cfg = config(url, 12)
    fetch.fetch(cfg, tmp_path, list(cfg["areas"]))
    assert len(pages(asked)) == 12 and most == [1]


def test_another_program_waits_until_the_reply_is_read(site):
    url, _, asked, _, _ = site
    code = f"import urllib.request; from rst import robots; robots.opened(urllib.request.Request('{url}/second'), 20).close()"
    with robots.opened(urllib.request.Request(url + "/first"), 5) as r:
        other = subprocess.Popen([sys.executable, "-c", code], cwd=robots.pathlib.Path(__file__).resolve().parent.parent)
        with pytest.raises(subprocess.TimeoutExpired):
            other.wait(2)
        assert pages(asked) == ["/first"]
        r.read()
    assert other.wait(20) == 0 and pages(asked) == ["/first", "/second"]


def test_the_note_is_the_same_whatever_the_folders_of_a_program(monkeypatch):
    monkeypatch.delenv("RST_HOSTS")
    before = hosts.folder()
    monkeypatch.setenv("RST_TMP", "/elsewhere"), monkeypatch.setenv("RST_DATA", "/elsewhere")
    assert hosts.folder() == before


def test_a_host_can_be_closed_with_its_sister(site):
    url, _, asked, _, _ = site
    hosts.close(robots.split(url)[1], "is of the same owner as tie.example.org, which answered 429")
    with pytest.raises(robots.Closed, match="same owner as tie.example.org.*until tomorrow"):
        fetch.get(url + "/a", {})
    assert asked == []


@pytest.mark.parametrize("status", [401, 403])
def test_a_robots_txt_that_is_refused_means_no_rules_and_closes_nothing(tmp_path, status):
    url = "https://example.org/robots.txt"
    with hosts.turn("example.org") as t:
        t.heard(url, status, {})
        t.check(url), t.check("https://example.org/data")
        assert not t.known
        t.known["refused"] = {url: "a note of an older version"}  # as it lies in the shared folder: it stops nobody any more
        t.check(url)
        t.heard("https://example.org/data?robots.txt", status, {})  # any other address counts as before
        with pytest.raises(robots.Closed, match=f"answered {status}"):
            t.check("https://example.org/data?robots.txt")
