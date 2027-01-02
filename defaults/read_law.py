"""Opens one address of a law, politely, and prints its text or the parts around a pattern. Everything read is kept, so nothing is asked for twice.

uv run --with pypdf python defaults/read_law.py --who <label> <url> [--find REGEX] [--around 400] [--from 0] [--chars 6000] [--links REGEX] [--raw]
uv run --with pypdf python defaults/read_law.py --who <label> <url> --save <file> --mb <n>     one bulk file of up to n MB, kept as it came

The texts are kept in $LAW_STORE, or else in raw/_laws of $RST_DATA (see README.md of this repository for its place).

Rules it keeps: robots.txt (rst/robots.py: our own name, * and every agent of Anthropic named there); 401 or 403 closes the owner's servers for the
day, 429 the host; a page that asks for a captcha counts as a refusal; three requests at a time over all processes, at least 1.5 seconds between two
to one host (more with Crawl-delay); 100 MB for each label (--mb is for one large file that somebody has agreed to); redirects are looked up like any
other address. An office whose entry in closed.json says "stay" is left alone for good, on all its hosts. No cookies, no logins, no forms."""
import argparse, contextlib, datetime, fcntl, hashlib, html.parser, io, json, os, pathlib, re, shutil, subprocess, sys, tempfile, time, urllib.error, urllib.parse, urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from rst import places, robots

STORE = places.folder("LAW_STORE")
CAP, LONGEST, GAP = 100 << 20, 40 << 20, 1.5
TODAY = datetime.date.today().isoformat()
CAPTCHA = re.compile(r"captcha|request is made from an automated tool|<title>\s*(just a moment|attention required|access denied|human verification|request rejected)|accesso negato|richiesta (è stata )?bloccata", re.I)


@contextlib.contextmanager
def locked(name):
    STORE.mkdir(parents=True, exist_ok=True)
    with open(STORE / name, "a") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        yield


@contextlib.contextmanager
def slot():
    """One of three places; all processes together never have more than three requests open."""
    STORE.mkdir(parents=True, exist_ok=True)
    while True:
        for i in range(3):
            fh = open(STORE / f"slot{i}.lock", "a")
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                fh.close()
                continue
            try:
                yield
            finally:
                fh.close()
            return
        time.sleep(0.3)


@contextlib.contextmanager
def after(host):
    """Waits for the host's pause before a place is taken, so that a slow host does not hold up the others."""
    time.sleep(max(0, load("next.json").get(host, 0) - time.time()))
    yield


def load(name):
    p = STORE / name
    return json.loads(p.read_text()) if p.exists() else {}


def change(name, key, value):
    with locked("json.lock"):
        d = load(name)
        d[key] = value(d.get(key)) if callable(value) else value
        (STORE / (name + ".part")).write_text(json.dumps(d, indent=1))
        os.replace(STORE / (name + ".part"), STORE / name)


def owner(host):
    """The name under which an owner is closed for the day: the registered domain, roughly."""
    parts = host.split(":")[0].split(".")
    second = {"co", "com", "gov", "go", "gob", "gouv", "org", "ac", "state", "govt", "leg", "jus", "nic"}
    n = 3 if len(parts) > 2 and (parts[-2] in second or (parts[-1] == "us" and len(parts[-2]) == 2)) else 2
    return ".".join(parts[-n:])


def closed(host):
    e = load("closed.json").get(owner(host)) or load("closed.json").get(host)
    return e if e and (e.get("stay") or e["on"] >= (datetime.date.today() - datetime.timedelta(1)).isoformat()) else None  # a run may go past midnight


def may(url):
    """Stops the program unless robots.txt allows the address and its owner has not refused us today."""
    origin, host = robots.split(url)
    if e := closed(host):
        raise SystemExit(f"CLOSED for today: {host} ({e['why']}). Look for another official address, or mark the row secondary.")
    said = load("robots.json").get(origin)
    if not said or said["read_at"][:10] < (datetime.date.today() - datetime.timedelta(1)).isoformat():
        with locked(f"robots-{hashlib.sha1(origin.encode()).hexdigest()[:10]}.lock"):
            said = load("robots.json").get(origin)
            if not said:
                with slot():
                    said = robots.read(origin)
                change("robots.json", origin, said)
    if why := robots.why_not(url, said):
        raise SystemExit(f"NOT ALLOWED: {why}")
    if said["status"] < 400:
        return max([float(robots.rules(said["text"]).crawl_delay(n) or 0) for n in robots.names(said["text"])] + [GAP])
    return GAP


class Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def download(url, who, longest=LONGEST, cap=CAP):
    """(body, content type, last address), after every rule."""
    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=robots.TLS), Stay)
    for _ in range(8):
        host = robots.split(url)[1]
        gap = may(url)
        left = cap - load("bytes.json").get(who, 0)
        if left <= 0:
            raise SystemExit(f"{who} has used its 100 MB")
        with locked(f"host-{re.sub(r'[^a-z0-9.]', '_', host)}.lock"), after(host), slot():
            try:
                req = urllib.request.Request(url, headers={"User-Agent": robots.USER_AGENT, "Accept": "*/*"})
                with opener.open(req, timeout=90) as r:
                    body, kind = r.read(min(longest, left) + 1), r.headers.get("Content-Type", "")
                change("bytes.json", who, lambda n: (n or 0) + len(body))
                if len(body) > min(longest, left):
                    raise SystemExit(f"longer than {min(longest, left) >> 20} MB, or than what is left of the 100 MB of {who}: {url}")
                if "html" in kind and len(body) < 60000 and CAPTCHA.search(body.decode("utf-8", "replace")):
                    change("closed.json", owner(host), {"on": TODAY, "why": "asks for a captcha or shows a refusal page", "url": url})
                    raise SystemExit(f"REFUSED: {host} shows a captcha or refusal page; its owner is closed for today")
                return body, kind, url
            except urllib.error.HTTPError as e:
                if e.code in (301, 302, 303, 307, 308) and e.headers.get("Location"):
                    url = urllib.parse.urljoin(url, e.headers["Location"]).split("#")[0]
                    continue
                if e.code in (401, 403, 429):
                    key = host if e.code == 429 else owner(host)
                    change("closed.json", key, {"on": TODAY, "why": f"HTTP {e.code}", "url": url})
                    raise SystemExit(f"REFUSED: HTTP {e.code} from {host}; {key} is closed for today")
                raise SystemExit(f"HTTP {e.code}: {url}")
            except (urllib.error.URLError, OSError) as e:
                raise SystemExit(f"no answer: {url}: {e}")
            finally:
                change("next.json", host, time.time() + gap)
    raise SystemExit(f"too many redirects: {url}")


class Text(html.parser.HTMLParser):
    BLOCK = set("p div br li tr h1 h2 h3 h4 h5 h6 table section article dt dd blockquote pre".split())

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.links, self.skip, self.href, self.words = [], [], 0, None, []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self.skip += 1
        if tag in self.BLOCK:
            self.out.append("\n")
        if tag in ("td", "th"):
            self.out.append(" | ")
        if tag == "a":
            self.href, self.words = dict(attrs).get("href"), []

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript"):
            self.skip = max(0, self.skip - 1)
        if tag == "a" and self.href:
            self.links.append((" ".join("".join(self.words).split()), self.href))
            self.href = None

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)
            self.words.append(data)


def to_text(body, kind, url):
    """(text, [(words, link)]) of a page, a PDF, or a Word or RTF file."""
    if body[:5] == b"%PDF-" or b"%PDF-" in body[:1024]:
        import pypdf
        return "\n".join(f"[page {i}]\n{p.extract_text() or ''}" for i, p in enumerate(pypdf.PdfReader(io.BytesIO(body)).pages, 1)), []
    if body[:4] in (b"PK\x03\x04", b"\xd0\xcf\x11\xe0") or body[:5] == b"{\\rtf":
        with tempfile.NamedTemporaryFile(suffix=".rtf" if body[:1] == b"{" else ".docx" if body[:2] == b"PK" else ".doc") as fh:
            fh.write(body)
            fh.flush()
            if not shutil.which("textutil"):
                raise RuntimeError("Word and RTF files are read with textutil, which only a Mac has")
            return subprocess.run(["textutil", "-convert", "txt", "-stdout", fh.name], capture_output=True, timeout=60).stdout.decode("utf-8", "replace"), []
    if body[:2] in (b"\xfe\xff", b"\xff\xfe"):  # the law site of Bangladesh sends UTF-16 and names another charset
        body = body.decode("utf-16", "replace").encode("utf-8")
        kind = "text/html; charset=utf-8"
    charset = (re.search(r"charset=[\"']?([\w-]+)", kind) or re.search(r"charset=[\"']?([\w-]+)", body[:3000].decode("latin-1")))
    try:
        text = body.decode(charset[1] if charset else "utf-8", "replace")
    except LookupError:
        text = body.decode("utf-8", "replace")
    if "<" in text[:3000] and re.search(r"<(html|div|p|body|table|span|!doctype)\b", text[:20000], re.I):
        t = Text()
        t.feed(text)
        return "".join(t.out), [(w, urllib.parse.urljoin(url, h)) for w, h in t.links if not h.startswith(("javascript:", "mailto:"))]
    return text, []


def tidy(text):
    return re.sub(r"[ \t\xa0]*\n\s*", "\n", re.sub(r"[ \t\xa0\u2009\u202f]+", " ", text.replace("\xad", ""))).strip()


def path_of(url):
    return STORE / "pages" / hashlib.sha256(url.split("#")[0].encode()).hexdigest()[:24]


def page(url, who="nobody", again=False):
    """The kept record of an address, downloaded first if it was never read."""
    url = url.split("#")[0]
    p = path_of(url)
    if again or not p.with_suffix(".json").exists():
        body, kind, last = download(url, who)
        text, links = to_text(body, kind, last)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.with_suffix(".body").write_bytes(body)
        p.with_suffix(".json").write_text(json.dumps({
            "url": url, "last_url": last, "kind": kind, "bytes": len(body), "sha256": hashlib.sha256(body).hexdigest(), "read_on": TODAY, "who": who,
            "text": tidy(text), "links": links}, ensure_ascii=False))
    return json.loads(p.with_suffix(".json").read_text())


def main():
    a = argparse.ArgumentParser()
    a.add_argument("url")
    a.add_argument("--who", required=True)
    a.add_argument("--find")
    a.add_argument("--around", type=int, default=400)
    a.add_argument("--from", type=int, default=0, dest="start")
    a.add_argument("--chars", type=int, default=6000)
    a.add_argument("--links")
    a.add_argument("--raw", action="store_true", help="the bytes as they came, not the text")
    a.add_argument("--again", action="store_true")
    a.add_argument("--save", type=pathlib.Path, help="keep the file here as it came, without reading its text")
    a.add_argument("--mb", type=int, default=LONGEST >> 20, help="with --save: how long that one file may be")
    a = a.parse_args()
    if a.save:
        if a.save.exists():
            raise SystemExit(f"{a.save} is there already")
        body, kind, last = download(a.url, a.who, a.mb << 20, max(CAP, a.mb << 20))
        a.save.write_bytes(body)
        print(f"[{last} | {kind} | {len(body)} bytes | sha256 {hashlib.sha256(body).hexdigest()} | {a.save}]")
        return
    r = page(a.url, a.who, a.again)
    text = path_of(a.url).with_suffix(".body").read_bytes().decode("utf-8", "replace") if a.raw else r["text"]
    print(f"[{r['last_url']} | {r['kind']} | {r['bytes']} bytes | {len(text)} characters of text | read {r['read_on']}]")
    if a.links:
        for w, h in r["links"]:
            if re.search(a.links, w + " " + h, re.I):
                print(f"{w[:100]} -> {h}")
    elif a.find:
        last, n = -1, 0
        for m in re.finditer(a.find, text, re.I):
            if m.start() < last:
                continue
            last, n = m.end() + a.around, n + 1
            print(f"--- at {m.start()}\n{text[max(0, m.start() - a.around):last]}")
            if n == 12:
                print("--- more matches not shown")
                break
        if not n:
            print("pattern not found")
    else:
        print(text[a.start:a.start + a.chars])


if __name__ == "__main__":
    main()
