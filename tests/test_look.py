"""The shared fetch helper: robots.txt in a step of its own, the pause kept across programs, refusals remembered. With a small server on this machine."""
import http.server, json, socket, threading

import pytest

from rst import look, robots


@pytest.fixture
def site(monkeypatch, tmp_path):
    """(address, answers by path, the paths asked for, waits in seconds)"""
    answers, asked, waits = {"/robots.txt": (200, "User-agent: *\nCrawl-delay: 10\nDisallow: /private/\n")}, [], []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.path)
            status, body = answers.get(self.path, (200, "<p>hello</p>"))
            self.send_response(status)
            if status == 302:
                self.send_header("Location", body)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body.encode())

        def log_message(self, *a):
            pass
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    monkeypatch.setenv("RST_TMP", str(tmp_path))
    monkeypatch.setattr(robots.time, "sleep", waits.append)
    robots.HOSTS.clear()
    yield f"http://127.0.0.1:{s.server_port}", answers, asked, waits
    s.shutdown()
    s.server_close()


def first(url):
    with pytest.raises(SystemExit, match="Crawl-delay: 10") as e:
        look.page(url)
    return str(e.value)


def test_the_first_call_only_reads_robots_txt(site):
    url, _, asked, _ = site
    assert "call again" in first(url + "/a") and asked == ["/robots.txt"]
    assert look.page(url + "/a") == b"<p>hello</p>" and asked == ["/robots.txt", "/a"]


def test_the_pause_holds_for_the_next_program_too(site):
    url, _, _, waits = site
    first(url + "/a")
    look.page(url + "/a")
    robots.HOSTS.clear()  # another program knows only what is in the shared folder
    look.page(url + "/b")
    assert round(waits[-1]) == 10


def test_a_closed_address_is_not_asked_for(site):
    url, _, asked, _ = site
    assert "closes the address" in first(url + "/private/x")
    with pytest.raises(SystemExit, match="closes the address"):
        look.page(url + "/private/x")
    assert asked == ["/robots.txt"]


@pytest.mark.parametrize("status, path, says", [(403, "/a", "closed"), (429, "/b", "until tomorrow")])
def test_a_refusal_is_remembered(site, status, path, says):
    url, answers, asked, _ = site
    first(url + "/a")
    answers["/a"] = (status, "")
    with pytest.raises(SystemExit, match=str(status)):
        look.page(url + "/a")
    with pytest.raises(SystemExit, match=says):
        look.page(url + path)
    assert asked == ["/robots.txt", "/a"]


def test_a_redirect_to_another_host_is_named_and_not_followed(site):
    url, answers, _, _ = site
    answers["/a"] = (302, "https://example.org/x")
    first(url + "/a")
    with pytest.raises(SystemExit, match="https://example.org/x"):
        look.page(url + "/a")


@pytest.mark.parametrize("query", ["gis@example.org", "gis%40example.org"])
def test_nobodys_address_goes_into_a_request(site, query):
    with pytest.raises(SystemExit, match="email address"):
        look.page(f"{site[0]}/search?q={query}")
    assert site[2] == []


def test_a_bot_check_is_not_open(site):
    url, answers, asked, _ = site
    answers["/robots.txt"] = (202, "")
    with pytest.raises(SystemExit, match="bot check: leave"):
        look.page(url + "/a")
    with pytest.raises(SystemExit, match="bot check"):
        look.page(url + "/a")
    assert asked == ["/robots.txt"]


def test_a_page_that_answers_202_is_no_empty_page(site):
    url, answers, _, _ = site
    first(url + "/a")
    answers["/a"] = (202, "")
    with pytest.raises(SystemExit, match="answered 202"):
        look.page(url + "/a")


def test_a_failed_robots_txt_is_asked_for_again_after_an_hour_and_not_before(site, monkeypatch):
    url, answers, asked, _ = site
    good, answers["/robots.txt"] = answers["/robots.txt"], (503, "")
    for _ in range(2):
        with pytest.raises(SystemExit, match="could not be read"):
            look.page(url + "/a")
    assert asked == ["/robots.txt"] * 2  # two tries of the first call, none of the second
    answers["/robots.txt"] = good
    now = look.time.time
    monkeypatch.setattr(look.time, "time", lambda: now() + 3700)
    first(url + "/a")
    monkeypatch.setattr(look.time, "time", lambda: now() + 7500)  # and what was read holds a day
    assert look.page(url + "/a") == b"<p>hello</p>"


def test_an_ended_program_leaves_a_note(site, monkeypatch):
    url, _, asked, _ = site

    def ended(*a, **k):
        raise KeyboardInterrupt
    with monkeypatch.context() as m:
        m.setattr(robots, "read", ended)
        with pytest.raises(KeyboardInterrupt):
            look.page(url + "/a")
    with pytest.raises(SystemExit, match="no answer when it was last tried"):
        look.page(url + "/a")
    assert asked == []


def test_a_name_that_does_not_exist_is_tried_once(site, monkeypatch):
    tries = []

    def nobody(*a, **k):
        tries.append(1)
        raise look.urllib.error.URLError(socket.gaierror(socket.EAI_NONAME, "not known"))
    monkeypatch.setattr(robots.urllib.request, "urlopen", nobody)
    with pytest.raises(SystemExit, match="gave no answer after"):
        look.page("https://nobody.invalid/a")
    assert len(tries) == 1


def test_what_we_know_of_a_silent_host_is_said(tmp_path, monkeypatch):
    (tmp_path / "b.csv").write_text("host,country_of_address,who_blocks,seen_on_2026_12_23,noted_in\nx.example,RU,blocked by our own network,refused after 1 ms,\n")
    monkeypatch.setattr(look, "BLOCKED", tmp_path / "b.csv")
    assert "our own network" in look.noted("x.example:443") and look.noted("y.example") == ""


def test_the_text_of_a_pdf():
    import io

    import pypdf
    w, out = pypdf.PdfWriter(), io.BytesIO()
    w.add_blank_page(100, 100)
    w.write(out)
    assert look.text_of(out.getvalue()).startswith("--- page 1")
