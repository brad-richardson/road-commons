"""The weekly check: who is asked, what an answer means, one failure is not two, and what never goes into the public table. With a small server on this machine."""
import csv, http.server, threading

import pytest

from rst import fresh, hosts, look, robots, source_check as sc

TOKEN = "s3cret-0451"
RECORD = {"publisher": "City of A", "region": "A, Ohio", "license": {"hold": "the terms are in doubt"}}
PAGES = {"terms": {"url": "https://a.org/terms", "says": ["CC0"]}}
row = lambda verdict="unchanged", about="data", note="", now="", url="https://a.org/f.zip": {"source": "s", "about": about, "verdict": verdict, "then": "", "now": now, "note": note, "address": url, "checked_at": "2026-12-24T12:00:00Z"}
words = lambda verdict="same words", **more: row(verdict, "licence", **more)


def judge(old, *rows, today="2026-12-24", fetch=None, copy="2026-12-20"):
    return sc.judged({"id": "s", "areas": {"A": None}, "fetch": fetch or {"method": "file"}, "licence_evidence": PAGES}, old, rows, copy, today, len(rows))


@pytest.fixture
def server(monkeypatch):
    answers, asked = {"/robots.txt": (200, b"User-agent: *\nDisallow: /closed\n", {})}, []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.path)
            status, body, headers = answers.get(self.path, (200, b"CC0", {}))
            self.send_response(status)
            for k, v in {"Content-Length": str(len(body)), **headers}.items():
                self.send_header(k, v)
            self.end_headers()
            if self.command == "GET":
                self.wfile.write(body)
        do_HEAD = do_GET

        def log_message(self, *a):
            pass
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    monkeypatch.setattr(robots.time, "sleep", lambda s: None)
    robots.HOSTS.clear()
    yield f"http://127.0.0.1:{httpd.server_port}", answers, asked
    httpd.shutdown(), httpd.server_close()


def ask(url, *paths):
    return sc.ask_all([("s", "data", url + p, "head", {"bytes": "3"}) for p in paths], 2, 1)


def test_a_closed_address_is_not_asked_for_and_needs_a_person(server):
    url, _, asked = server
    rows = ask(url, "/closed")
    assert asked == ["/robots.txt"] and [sc.kind(r) for r in rows] == ["refused"]
    new = judge({}, rows[0], words())
    assert new["state"] == "needs a person" and sc.public_table([new], {"s": RECORD})[0]["state"] == "Could not be compared"


def test_after_a_429_the_host_is_left_alone_without_a_second_try(server):
    url, answers, asked = server
    answers["/a"] = (429, b"", {"Retry-After": "1"})
    rows = ask(url, "/a", "/b", "/c")
    assert asked == ["/robots.txt", "/a"] and [sc.kind(r) for r in rows] == ["refused", "skipped", "skipped"] and hosts.SHORT == 60
    assert judge({"state": "same", "since": "2026-12-01"}, rows[1], words())["state"] == "same"  # that nobody asked says nothing about the source


def test_an_arcgis_429_in_a_reply_with_status_200(server):
    url, answers, asked = server
    answers["/0?f=json"] = (200, b'{"error": {"code": 429}}', {})
    rows = sc.ask_all([("s", "data", url + p, "arcgis", {"pulled_at": "2026-12-20T00:00:00Z"}) for p in ("/0?f=json", "/1?f=json")], 1, 1)
    assert asked == ["/robots.txt", "/0?f=json"] and [sc.kind(r) for r in rows] == ["refused"]
    with pytest.raises(hosts.Closed):
        look.page(url + "/2")


def test_an_address_that_refused_us_last_week_does_not_keep_us_from_the_others(server):
    url, _, asked = server
    with hosts.turn(robots.split(url)[1]) as t:
        t.known["refused"] = {url + "/a": "it answered 403 on 2026-12-01: closed, do not try another way"}
    assert [sc.kind(r) for r in ask(url, "/a", "/b")] == ["refused", "same"] and asked == ["/robots.txt", "/b"]


def test_words_gone_come_first():
    new = judge({"words": "same", "words_since": "2026-12-01"}, row("changed"), words("WORDS GONE", now="CC0", note="terms"))
    assert (new["words"], new["words_since"], new["state"]) == ("WORDS GONE", "2026-12-24", "changed") and "license page terms: CC0" in new["note"]
    assert sc.report([new], "2026-12-24").strip().startswith("THE WORDS OF THE LICENSE ARE GONE")
    (public,) = sc.public_table([new], {"s": RECORD})
    assert public["state"] == "Newer data at the publisher" and "icense" not in str(public)
    assert [h["what"] for h in sc.changes({"state": "same", "words": "same"}, new, "2026-12-24")] == ["data", "license"]


def test_one_failure_is_not_two():
    lost = row("no answer", note="a.org answered 500: https://a.org/f.zip")
    good = judge({}, row(), words(), today="2026-12-01")
    first = judge(good, lost, words(), today="2026-12-08")
    assert (first["state"], first["failed_since"], first["last_good"]) == ("same", "2026-12-08", "2026-12-01") and not list(sc.changes(good, first, "2026-12-08"))
    assert sc.public_table([first], {"s": RECORD})[0] == {"source": "s", "publisher": "City of A", "place": "A, Ohio", "last_checked": "2026-12-01", "state": "Same as our copy"}
    assert judge(first, lost, words(), today="2026-12-09")["state"] == "same"  # the same week
    second = judge(first, lost, words(), today="2026-12-15")
    assert (second["state"], second["since"]) == ("no answer", "2026-12-08") and sc.public_table([second], {"s": RECORD})[0]["state"] == "No answer since 2026-12-08"
    back = judge(second, row(), words(), today="2026-12-22")
    assert (back["state"], back["since"], back["failed_since"]) == ("same", "2026-12-22", "")


def test_a_silent_robots_txt_is_a_failure_and_a_missing_head_is_not():
    assert sc.kind(row("not asked", note="robots.txt of a.org could not be read on 2026-12-24 (503), so scripts stay away")) == "failed"
    assert sc.kind(row("no answer", note="a.org answered 405: https://a.org/x")) == "silent"


def test_by_hand_is_never_asked(monkeypatch):
    made = {"id": "s", "areas": {"A": None}, "fetch": {"method": "file", "by_hand": "https://a.org/page", "files": {"x.csv": "file:///x/*.csv"}}, "licence_evidence": PAGES}
    asks, _ = sc.plan([made], sc.REPO / "no such folder")
    assert not [a for a in asks if a[3]] and not sc.by_host(asks)
    new = judge({}, fetch=made["fetch"])
    assert (new["state"], new["words"], new["last_good"]) == ("by hand", "by hand", "2026-12-20") and sc.public_table([new], {"s": RECORD})[0]["state"] == "Checked by hand on 2026-12-20"
    assert "got on 2026-12-20, 4 days ago" in sc.report([new], "2026-12-24")


def test_closed_hosts_are_never_asked(monkeypatch):
    monkeypatch.setattr(sc, "blocked", lambda: {"a.org"})
    asks, _ = sc.plan([{"id": "s", "areas": {"A": None}, "fetch": {"method": "file", "files": {"x": "https://a.org/x"}}, "licence_evidence": PAGES}], sc.REPO / "no such folder")
    assert len(asks) == 2 and not sc.by_host(asks)


def test_no_token_in_any_table(tmp_path):
    url = f"https://user:{TOKEN}@a.org/{TOKEN}/wzdx?access_token={TOKEN}"
    new = judge({}, row("no answer", url=url, note=f"a.org did not answer (reset): {url}\nmore"), words("WORDS GONE", url=url, now=f"see {url}", note="terms"))
    sc.save(tmp_path, [new], list(sc.changes({}, new, "2026-12-24")), [dict.fromkeys(sc.RUNS, "") | {"date": "2026-12-24"}])
    assert "a.org did not answer" in new["note"] and not [p for p in tmp_path.iterdir() if TOKEN in p.read_text()]
    (public,) = sc.public_table(sc.load(tmp_path)[0], {"s": RECORD | {"data_url": url}})
    assert tuple(public) == sc.PUBLIC and not any(x in str(public) for x in (TOKEN, "a.org", "doubt"))


def test_a_date_that_moves_where_there_was_nothing_to_compare():
    told = lambda day: row("cannot tell", now=f"{day} Dec 2026 10:00:00 GMT 5")
    first = judge({}, told("Tue, 01"), words())
    assert first["state"] == "cannot tell" and judge(first, told("Tue, 01"), words())["state"] == "cannot tell"
    later = judge(first, told("Tue, 22"), words())
    assert later["state"] == "changed" and judge(later, told("Tue, 22"), words())["state"] == "changed"
    assert judge(later, told("Tue, 22"), words(), copy="2026-12-23")["state"] == "cannot tell"  # we have fetched it again
    assert judge(first, row("cannot tell", now="Thu, 24 Dec 2026 12:00:01 GMT 5"), words())["state"] == "cannot tell"  # made when we asked


def test_a_quiet_week_changes_no_row(tmp_path):
    for day in ("2026-12-24", "2026-12-31"):
        old, runs = sc.load(tmp_path)
        rows = [judge(dict(next(iter(old), {})), row(), words(), today=day)]
        assert not old or old[0]["last_good"] == "2026-12-24"
        before = (tmp_path / "sources.csv").read_text() if old else ""
        sc.save(tmp_path, rows, [], [*runs, dict.fromkeys(sc.RUNS, "") | {"date": day}])
    assert (tmp_path / "sources.csv").read_text() == before and len(list(csv.DictReader((tmp_path / "runs.csv").open()))) == 2


def test_pdf_and_catalog(monkeypatch):
    monkeypatch.setattr(look, "text_of", lambda body: "open\n data for all")
    page = lambda **known: fresh.compare("page", {"says": ["open data"]} | known, b"%PDF-1.7")[0]
    assert page() == "same words" and page(says=["closed"]) == "cannot tell" and page(says=["closed"], saved_sha256="0") == "WORDS GONE" and page(sha256="0") == "WORDS GONE"
    assert fresh.catalog_day(b'{"last_modified": "2026-11-04T21:32:20", "x": {"rowsUpdatedAt" : 1798000000}}') == "2026-12-23" and fresh.catalog_day(b"<p>") == ""
