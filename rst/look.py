"""Opens one public page for a person or an agent who looks something up, with the rules of robots.py and a memory that all programs on this computer share:

uv run python -m rst.look <address> [--raw] [--save file]

The first call for a host only reads and prints its robots.txt; look at it, then call again. After that every call waits until the host's Crawl-delay is over, at
least a second, whichever program asked last. A robots.txt that could not be read keeps scripts away, and is asked for again after an hour at the earliest. A reply 202, or an empty robots.txt with it, is a bot check and not an answer. Of a PDF the text is printed. An address that answered 401 or 403 is not asked for again, and a host that answered 429 not for a day; rst.fetch keeps to the same notes (hosts.py). A redirect to
another host is named and not followed. In a script: `from rst.look import page`, then `page(address)` gives the bytes.

Never put a person's name, an email address or anything else about a person into an address or a search. An address with an email address in it is refused."""
import argparse, csv, io, pathlib, re, threading, time, urllib.error, urllib.parse, urllib.request

from . import hosts, robots

LEAST, DAY, HOUR = 1.0, hosts.DAY, 3600  # seconds between two requests to a host that asks for less; how long what a host said holds; how long no answer holds
BLOCKED = pathlib.Path(__file__).resolve().parent.parent / "areas/blocked_here.csv"
EMAIL = r"[\w.+-]+(?:@|%40)[\w-]+(?:\.[\w-]+)+"


def memory(origin):
    """What is known of a host, for one program at a time; written back at the end, also after an error."""
    return hosts.turn(robots.split(origin)[1])


def about(known, origin):
    """The part of it that is about robots.txt: http and https of a host have one each."""
    return known if origin.startswith("https:") else known.setdefault("http", {})


class SameHost(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        (new, host), (old, was) = robots.split(newurl), robots.split(req.full_url)
        if new != old and not (new.startswith("https:") and hosts.plain(host) == hosts.plain(was)):  # from http to https of the same host is fine, after its own robots.txt
            raise SystemExit(f"{robots.split(req.full_url)[1]} sends us on to another host, which was not asked: {newurl}")
        robots.ask(newurl)
        again = super().redirect_request(req, fp, code, msg, headers, newurl)
        if again and req.get_method() == "HEAD":
            again.method = "HEAD"
        return again


OPENER = urllib.request.build_opener(urllib.request.HTTPSHandler(context=robots.TLS), SameHost)


def rules_of(turn, origin):
    """Reads robots.txt of a host into its memory. That there was no answer is written down first, for the case that this program is ended while it waits."""
    known, at = turn.known, time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    about(known, origin).update(at=time.time(), said={"read_at": at, "status": None, "text": "", "error": "no answer when it was last tried"})
    turn.keep()
    said = robots.read(origin, timeout=20, waits=(5,))
    about(known, origin).update(at=time.time(), said=said)
    known["next"] = max(known.get("next", 0), time.time() + LEAST)


def holds(note):
    """How long a robots.txt counts that was read before: a day, or an hour if there was no answer or a fault of the server. (A 429 closes the host itself, for a day.)"""
    return HOUR if note.get("said") and robots.failed(note["said"]) and note["said"]["status"] != 429 else DAY


def noted(host):
    """What areas/blocked_here.csv says of a host that does not answer."""
    if not BLOCKED.exists():  # a list for one network; a computer elsewhere has none
        return ""
    with open(BLOCKED, newline="", encoding="utf-8") as f:
        return "".join(f"\nareas/blocked_here.csv: {r['who_blocks']}, {r['seen_on_2026_12_23']}" for r in csv.DictReader(f) if r["host"] == hosts.plain(host))


def text_of(body):
    """The text of a PDF, page by page."""
    import pypdf
    return "\n".join(f"--- page {i}\n{p.extract_text()}" for i, p in enumerate(pypdf.PdfReader(io.BytesIO(body)).pages, 1))


def page(url, timeout=60, head=False, cookies=False):
    """The bytes of a page; with `head` only the headers of the reply, asked for with HEAD. cookies: see robots.opened."""
    if re.search(EMAIL, urllib.parse.urlsplit(url)._replace(netloc="").geturl()):
        raise SystemExit("There is an email address in this address. Nothing about a person goes into a request")
    origin, host = robots.split(url)
    if not origin.startswith("http"):
        raise SystemExit(f"not a web address: {url}")
    with memory(origin) as turn:
        known = turn.known
        turn.check(url)
        if time.time() - about(known, origin).get("at", 0) > holds(about(known, origin)):
            start = time.monotonic()
            rules_of(turn, origin)
            said = about(known, origin)["said"]
            if said["status"] is None:
                raise SystemExit(f"{host} gave no answer after {time.monotonic() - start:.2f} s ({said.get('error')}), so scripts stay away. It may be asked again in an hour{noted(host)}")
            raise SystemExit(f"robots.txt of {host} ({said['status'] or said.get('error')}):\n{said['text'][:3000]}\n"
                             f"{'A reply 202 is a bot check: leave this host alone' if said['status'] == 202 else robots.why_not(url, said) or 'The address is open. Look at the rules, then call again'}")
        said = about(known, origin)["said"]
        text = said["text"]
        if said["status"] == 202:
            raise SystemExit(f"{host} answered its robots.txt with 202, a bot check: not open to scripts, and no sign that nothing is there: {url}")
        if why := robots.why_not(url, said):
            raise SystemExit(f"{why}: {url}")
        delay = max(LEAST, *(float(robots.rules(text).crawl_delay(n) or 0) for n in robots.names(text)))
        time.sleep(max(0, known.get("next", 0) - time.time()))
        robots.HOSTS[origin] = {"lock": threading.Lock(), "said": said, "next": time.monotonic() + delay}  # for a redirect
        try:
            opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=robots.TLS), SameHost, urllib.request.HTTPCookieProcessor()) if cookies else OPENER
            with opener.open(urllib.request.Request(url, headers={"User-Agent": robots.USER_AGENT}, method="HEAD" if head else "GET"), timeout=timeout) as r:
                if r.status == 202:
                    raise SystemExit(f"{host} answered 202, a bot check or a page that is not ready: no sign that nothing is there: {url}")
                return r.headers if head else r.read()
        except urllib.error.HTTPError as e:
            turn.heard(url, e.code, e.headers)
            if e.code == 429:  # the host named a short wait
                return page(url, timeout, head, cookies)
            raise SystemExit(f"{host} answered {e.code}: {url}") from None
        except OSError as e:
            raise SystemExit(f"{host} did not answer ({e}): {url}{noted(host)}") from None
        finally:
            known["next"] = max(known.get("next", 0), time.time() + delay)


if __name__ == "__main__":
    from .provenance import words
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("address")
    p.add_argument("--raw", action="store_true", help="print the page as it came, not only its words")
    p.add_argument("--save", type=pathlib.Path, help="write the page to this file and print nothing of it")
    a = p.parse_args()
    body = page(a.address)
    if a.save:
        a.save.write_bytes(body)
        print(f"{len(body)} bytes in {a.save}")
    elif body.startswith(b"%PDF"):
        print(text_of(body))
    else:
        print(body.decode("utf-8", "replace") if a.raw else words(body.decode("utf-8", "replace")))
