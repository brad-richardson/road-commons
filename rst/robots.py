"""Opens every address the pipeline asks for, after a look at the host's robots.txt (RFC 9309): read once per run before the first
request, matched for the name we send and for every agent of Anthropic that it names, Crawl-delay kept. No robots.txt (4xx) means no rules; one that fails (5xx, 429) or does not answer
means scripts stay away. There is no switch to turn this off. One request at a time to a host, and a refusal is remembered by all programs: hosts.py. What a host said is kept in <raw>/robots.json, for publish-check.

uv run python -m rst.robots [source id ...]   reads the robots.txt of every host of these sources again (default: all), and nothing else"""
import concurrent.futures as cf, functools, http.cookiejar, json, os, pathlib, re, ssl, sys, threading, time, urllib.error, urllib.parse, urllib.request

import certifi, protego

from . import hosts, places
from .hosts import Closed  # noqa: F401

USER_AGENT = "road-data-pipeline/0.1"
TLS = ssl.create_default_context(cafile=certifi.where())  # the Python uv installs finds no system certificates here
NO_SUCH_NAME = (8, -2)  # what the Mac and Linux answer for a host that does not exist
LONGEST = 5 << 20  # bytes of a robots.txt that are read; the RFC asks for at least 500 KB
HOSTS, DECIDED, LOCK = {}, {}, threading.Lock()  # what each origin said in this run; the source's own exceptions
EARLIER, FOLDER = set(), [None]  # origins whose robots.txt was read in an earlier run; the raw folder of the source


def earlier(*origins):
    """Names origins (https://host) whose robots.txt was read in an earlier step, for a script that has no source: a redirect to them is followed."""
    EARLIER.update(o.lower().rstrip("/") for o in origins)


def decided(cfg, raw):
    """Starts on one source: what its hosts said in earlier runs, from <raw>/robots.json, and `robots_exceptions: {host: {reason, decided_on}}` of one source: a closed host that the owner decided to use all the same."""
    found = cfg.get("robots_exceptions") or {}
    for host, e in found.items():
        if not (isinstance(e, dict) and e.get("reason") and re.fullmatch(r"\d{4}-\d\d-\d\d", str(e.get("decided_on")))):
            raise SystemExit(f"{cfg['id']}: robots_exceptions of {host} needs a reason and decided_on, a date")
    DECIDED.clear()
    DECIDED.update(found)
    EARLIER.clear()
    path = raw / "robots.json"
    EARLIER.update(json.loads(path.read_text()) if path.exists() else {})
    FOLDER[0] = raw


def split(url):
    """(origin, host) of an address; robots.txt holds for one origin."""
    u = urllib.parse.urlsplit(url)
    return f"{u.scheme}://{u.netloc}".lower(), u.netloc.lower()


def read(origin, timeout=60, waits=(5, 20)):
    """What robots.txt of an origin says: {read_at, status, text}, status None if there was no answer. Uses the certificates of the downloads. One try more than there are `waits`."""
    url = origin + "/robots.txt"
    with hosts.turn(split(origin)[1]) as t:
        t.check(url)
        return asked(url, t, timeout, waits)


def asked(url, t, timeout=60, waits=(5, 20)):
    """Three tries at most; a 429 ends them at once, unless the host names a short wait, and so does a name that does not exist."""
    for wait in (*waits, None):
        said = {"read_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "status": None, "text": ""}
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": USER_AGENT}), timeout=timeout, context=TLS) as r:
                return said | {"status": r.status, "text": r.read(LONGEST).decode("utf-8", "replace")}
        except urllib.error.HTTPError as e:
            said["status"] = e.code
            if e.code == 429:
                try:
                    t.heard(url, e.code, e.headers)
                except Closed:
                    return said
                wait = wait and max(0, t.known["next"] - time.time())
            if not failed(said):
                return said
        except Exception as e:  # timeouts, resets, certificates
            said["error"] = str(e)[:200]
            why = getattr(e, "reason", None)
            if type(why).__name__ == "gaierror" and why.errno in NO_SUCH_NAME:
                return said
        if wait is None:
            return said
        time.sleep(wait)


def failed(said):
    return said["status"] is None or said["status"] >= 500 or said["status"] in (408, 429)


@functools.lru_cache(maxsize=None)
def rules(text):
    return protego.Protego.parse(text)


@functools.lru_cache(maxsize=None)
def names(text):
    """The agents whose rules we keep: our own name (or *, where nobody names it) and each agent of Anthropic that this robots.txt names,
    as this tool is also run by Claude."""
    named = re.findall(r"(?im)^[ \t]*user-agent[ \t]*:[ \t]*([^\s#]+)", text)
    return [USER_AGENT, *dict.fromkeys(n for n in named if re.search("claude|anthropic", n, re.I))]


def why_not(url, said):
    """Why scripts may not ask for this address, or None."""
    host, day = split(url)[1], said["read_at"][:10]
    if failed(said):
        return f"robots.txt of {host} could not be read on {day} ({said['status'] or said.get('error')}), so scripts stay away"
    for name in names(said["text"]) if said["status"] < 400 else ():
        if not rules(said["text"]).can_fetch(url, name):
            return f"robots.txt of {host}, read on {day}, closes the address to scripts" + ("" if name == USER_AGENT else f" (it names {name})")


def ask(url):
    """Returns when the address may be asked for: at once, or after the host's Crawl-delay, whichever program asked last. Stops the program if it is closed."""
    origin, name = split(url)
    if not origin.startswith("http"):
        return
    with LOCK:
        host = HOSTS.setdefault(origin, {"lock": threading.Lock(), "said": None, "next": 0})
    with hosts.turn(name) as t, host["lock"]:
        t.check(url)
        host["said"] = host["said"] or read(origin)
        why = why_not(url, host["said"])
        if why and name not in DECIDED:
            raise SystemExit(f"{why}: {url}\nLook for an open address of the publisher, or have a person download the file (by_hand)")
        delay = max(float(rules(host["said"]["text"]).crawl_delay(name) or 0) for name in names(host["said"]["text"]))
        wait = max(host["next"] - time.monotonic(), t.known.get("next", 0) - time.time())
        host["next"] = max(time.monotonic(), host["next"]) + delay
        if delay:
            t.known["next"] = max(time.time(), t.known.get("next", 0)) + delay
        if wait > 0:
            time.sleep(wait)


class Redirects(urllib.request.HTTPRedirectHandler):
    """A redirect to a host that was not looked up before stops the program after its robots.txt was read and kept, so that a person can
    look at the new host first. The next run follows it."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        origin, host = split(newurl)
        if (held := getattr(req, "held", None)) and hosts.plain(host) != held[-1].host:  # give up the old host's turn before waiting for the new one's
            fp.read()
            held.pop().release()
            held.append(hosts.turn(host))
        new = origin.startswith("http") and host != split(req.full_url)[1] and origin not in EARLIER and not (HOSTS.get(origin) or {}).get("said")
        try:
            ask(newurl)
        finally:
            if new and FOLDER[0]:
                save(FOLDER[0], {origin})
        if new:
            raise SystemExit(f"{split(req.full_url)[1]} sends us on to another host, {host}. Its robots.txt was read just now and allows the address, but nothing "
                             f"was fetched there: {newurl}\nLook at the host and its rules, then run this again" + ("" if FOLDER[0] else f" after robots.earlier('{origin}')"))
        again = super().redirect_request(req, fp, code, msg, headers, newurl)
        if again:
            again.held = held
        return again


class Reply:
    """A reply that keeps the host's turn until it is closed."""
    def __init__(self, reply, turn):
        self.reply, self.turn = reply, turn

    def __getattr__(self, name):
        return getattr(self.reply, name)

    def read(self, *size):  # not through __getattr__: in opened(...).read() only this keeps the turn while it reads
        return self.reply.read(*size)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        self.reply.close()
        turn, self.turn = self.turn, None
        if turn:
            turn.release()

    def __del__(self):
        self.close()


OPENER = urllib.request.build_opener(urllib.request.HTTPSHandler(context=TLS), Redirects)


def opened(req, timeout, cookies=False):
    """urlopen for everything but robots.txt itself. Each redirect is looked up too. With `cookies`, what a redirect sets is sent back
    until this one reply is there, from a jar in memory that nothing else sees. Close the reply: until then nobody else can ask the host.
    A 429 ends the program (Closed), but for the one wait that hosts.py allows."""
    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=TLS), Redirects, urllib.request.HTTPCookieProcessor(
        http.cookiejar.CookieJar())) if cookies else OPENER
    while True:
        held = req.held = [hosts.turn(split(req.full_url)[1])]
        try:
            ask(req.full_url)
            return Reply(opener.open(req, timeout=timeout), held.pop())
        except urllib.error.HTTPError as e:
            held[-1].heard(e.url, e.code, e.headers)
            if e.code != 429:
                raise
        finally:
            while held:
                held.pop().release()


def strings(value, leave_out=()):
    if isinstance(value, dict):
        return [s for k, v in value.items() if k not in leave_out for s in strings(v)]
    return [s for v in value for s in strings(v)] if isinstance(value, list) else re.findall(r"https?://[^\s'\"<>]+", str(value))


def addresses(cfg, raw):
    """(addresses the data came from or would come from, addresses of the licence pages and the sample). A file that a person downloaded
    is not counted: no script asked for it."""
    from .fetch import fill
    data = {fill(u, cfg, a) for u in strings(cfg["fetch"], leave_out=("by_hand",)) for a in cfg["areas"]}
    for area in cfg["areas"]:
        path = raw / area / "state.json"
        s = json.loads(path.read_text()) if path.exists() else {}
        data |= {f["url"] for f in (s.get("files") or {}).values() if "name_at_publisher" not in f} | ({s["url"]} if s.get("url") else set())
    sample = cfg.get("sample") or {}
    pages = [e["url"] for e in [*(cfg.get("licence_evidence") or {}).values(), sample, *(sample.get("requests") or {}).values()] if e.get("url")]
    other = {fill(u, cfg, a) for u in pages + re.findall(r"/vsicurl/(https?://[^\s'\"]+)", str(sample.get("sql"))) for a in cfg["areas"]}
    return sorted(u for u in data if u.startswith("http")), sorted(other)


def save(raw, origins=None):
    """Adds what the hosts said in this run to <raw>/robots.json."""
    path = raw / "robots.json"
    old = json.loads(path.read_text()) if path.exists() else {}
    new = {o: h["said"] for o, h in list(HOSTS.items()) if h["said"] and (origins is None or o in origins)}
    if new:
        raw.mkdir(parents=True, exist_ok=True)
        path.with_name("robots.json.part").write_text(json.dumps(old | new, indent=1, ensure_ascii=False), encoding="utf-8")
        os.replace(path.with_name("robots.json.part"), path)


def problems(cfg, raw):
    """(reasons why the data may not be published, remarks), from what the hosts said when they were last read. Asks nobody.
    A robots.txt that failed does not show that the address is closed; the data waits all the same."""
    path = raw / "robots.json"
    said, exceptions = json.loads(path.read_text()) if path.exists() else {}, cfg.get("robots_exceptions") or {}
    found = []
    for urls in addresses(cfg, raw):
        why = {}
        for u in urls:
            origin, host = split(u)
            reason = why_not(u, said[origin]) if origin in said else f"robots.txt of {host} was not read yet (run python -m rst.robots {cfg['id']})"
            if reason and origin in said and failed(said[origin]):
                reason = f"robots.txt answers with an error or not at all; the owner decides. {reason}"
            if reason and host not in exceptions:
                why.setdefault(reason, u)
        found.append([f"{reason}: {u}" for reason, u in why.items()])
    return [f"where the data came from: {w}" for w in found[0]], [f"licence page or sample: {w}" for w in found[1]] + [
        f"robots.txt of {h} is set aside, decided on {e['decided_on']}: {e['reason']}" for h, e in exceptions.items()]


def look(cfgs, data):
    """Reads robots.txt of every host of these sources and keeps it with each of them."""
    from . import provenance
    needed = {c["id"]: {split(u)[0] for urls in addresses(c, provenance.raw_folder(c, data)) for u in urls} for c in cfgs}
    origins = sorted(set().union(*needed.values()))
    def unless_closed(origin):
        try:
            return read(origin)
        except Closed as e:
            print(f"not read: {e}")
    with cf.ThreadPoolExecutor(3) as pool:
        for origin, said in zip(origins, pool.map(unless_closed, origins)):
            HOSTS[origin] = {"lock": threading.Lock(), "said": said, "next": 0}
    for c in cfgs:
        save(provenance.raw_folder(c, data), needed[c["id"]])
        for what in problems(c, provenance.raw_folder(c, data)):
            for w in what:
                print(f"{c['id']}: {w}")
    print(f"{len(origins)} hosts of {len(cfgs)} sources")


if __name__ == "__main__":
    from . import provenance
    folder = pathlib.Path(__file__).resolve().parent.parent / "pipelines"
    look([provenance.config(p) for p in sorted(folder.glob("*.yaml")) if not p.name.startswith(".") and (len(sys.argv) == 1 or p.stem in sys.argv[1:])],
         places.folder("RST_DATA"))
