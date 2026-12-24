"""uv run --with pytest --with certifi==2026.11.20 --with protego==0.7.0 python -m pytest checks    (asks nobody but a small server on this computer)"""
import http.server, json, threading, time

import pytest

import check


@pytest.fixture
def site(monkeypatch):
    monkeypatch.setattr(check, "PAUSE", 0)
    pages, asked = {"/robots.txt": (200, {}, b"User-agent: *\nDisallow: /private")}, []

    class Site(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append((self.command, self.path))
            status, headers, body = pages.get(self.path, (404, {}, b""))
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command == "GET":
                self.wfile.write(body)
        do_HEAD = do_GET

        def log_message(self, *_):
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", pages, asked
    server.shutdown()


def ask(base, *paths, kind="head"):
    return check.talk(check.Host(base), [("a", "data", {"kind": kind, "url": base + p}) for p in paths], time.monotonic() + 60, {})


def test_robots_are_read_first_and_kept(site):
    base, pages, asked = site
    assert [r[3] for r in ask(base, "/private/x", "/open")] == ["closed", "failed"]
    assert asked == [("GET", "/robots.txt"), ("HEAD", "/open")]


@pytest.mark.parametrize("status", [401, 403, 429])
def test_a_refusal_ends_the_talk_with_a_host(site, status):
    base, pages, asked = site
    pages["/x"] = (status, {}, b"")
    assert [r[3] for r in ask(base, "/x", "/y")] == ["closed", "closed"] and ("HEAD", "/y") not in asked


def test_robots_that_fail_keep_us_away_and_missing_ones_do_not(site):
    base, pages, asked = site
    pages["/robots.txt"] = (503, {}, b"")
    assert ask(base, "/x")[0][3] == "closed" and len(asked) == 1
    pages["/robots.txt"], pages["/x"] = (404, {}, b""), (200, {"ETag": '"1"'}, b"")
    assert ask(base, "/x")[0][2:] == ({"mark": "1"}, "")


def test_the_same_address_is_asked_once_also_if_it_fails(site):
    base, pages, asked = site
    pages["/good"] = (200, {"ETag": '"1"'}, b"")
    assert [r[3] for r in ask(base, "/bad", "/bad", "/good", "/good")] == ["failed", "failed", "", ""] and len(asked) == 3


def test_moved_robots_are_followed(site):
    base, pages, asked = site
    pages["/robots.txt"], pages["/r1"], pages["/r2"] = (302, {"Location": "/r1"}, b""), (301, {"Location": "/r2"}, b""), (200, {}, b"User-agent: *\nDisallow: /")
    assert ask(base, "/x")[0][3] == "closed" and asked[-1] == ("GET", "/r2")


def test_a_redirect_to_another_host_is_followed_only_by_its_rules(site):
    base, pages, asked = site
    other = base.replace("127.0.0.1", "localhost")
    pages["/a"], pages["/b"] = (302, {"Location": other + "/private/x"}, b""), (302, {"Location": other + "/open"}, b"")
    pages["/open"] = (200, {"Last-Modified": "Mon, 21 Dec 2026 10:00:00 GMT"}, b"")
    assert [r[2:] for r in ask(base, "/a", "/b")] == [({}, "closed"), ({"day": "2026-12-21"}, "")]


def test_a_file_made_while_we_ask_has_no_date():
    from email.utils import formatdate
    assert check.read("head", {"Last-Modified": formatdate(usegmt=True), "ETag": "x"}, b"") == {}


def test_services_name_a_day_or_a_number():
    say = lambda kind, d: check.read(kind, {}, json.dumps(d).encode())
    assert say("arcgis", {"editingInfo": {"lastEditDate": 1798000000000, "dataLastEditDate": 1797900000000}}) == {"day": "2026-12-22"}
    assert say("count", {"count": 7}) == {"rows": 7} and check.read("count", {}, b'<x numberMatched="12">') == {"rows": 12}
    with pytest.raises(check.Closed):
        say("arcgis", {"error": {"code": 499, "message": "Token Required"}})


SOURCE = {"source": "a", "our_copy": "2026-12-20"}
judge = lambda old, today, *answers: check.judge(SOURCE, [("a", *x) for x in answers], old, today)


def test_a_newer_day_a_changed_number_and_a_quiet_week():
    first = judge({}, "2026-12-28", ("data", {"rows": 5}, ""), ("license", {"words": True}, ""))
    assert (first["data"], first["license"]) == ("No change seen, the publisher names no date", "Same words")
    second = judge(first, "2027-01-04", ("data", {"rows": 5}, ""))
    assert second["since"] == "2026-12-28" and second["checked_on"] == "2027-01-04"
    third = judge(second, "2027-01-11", ("data", {"rows": 6}, ""))
    assert (third["data"], third["since"]) == ("Changed since our copy", "2027-01-11")
    assert judge(third, "2027-01-18", ("data", {"rows": 6}, ""))["data"] == "Changed since our copy"
    assert judge({}, "2026-12-28", ("data", {"day": "2026-12-22"}, ""))["data"] == "Newer than our copy"


def test_one_week_without_an_answer_says_nothing_and_two_do():
    good = judge({}, "2026-12-28", ("data", {"day": "2026-12-01"}, ""))
    once = judge(good, "2027-01-04", ("data", {}, "failed"))
    assert once["data"] == "Nothing newer" and once["checked_on"] == "2026-12-28"
    twice = judge(once, "2027-01-11", ("data", {}, "failed"))
    assert (twice["data"], twice["since"]) == ("No answer", "2027-01-04")
    assert judge(twice, "2027-01-18", ("data", {"day": "2026-12-01"}, ""))["data"] == "Nothing newer"


def test_words_that_are_gone_are_said_at_once_and_a_refusal_is_not_named():
    assert judge({}, "2026-12-28", ("license", {"words": False}, ""))["license"] == "Page changed, to be read again"
    assert judge({}, "2026-12-28", ("data", {}, "closed"))["data"] == check.NOT_ASKED
