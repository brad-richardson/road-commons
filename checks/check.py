# /// script
# requires-python = ">=3.12"
# dependencies = ["certifi==2026.11.20", "protego==0.7.0"]
# ///
"""Asks the publisher of every source once a week: is the data still there, is it newer than our copy, does the license page still say what it said?

    uv run checks/check.py                    asks, and writes checks/status.csv and checks/state.json
    uv run checks/check.py --only ID [ID ...] the same for some sources
    uv run checks/check.py --plan             says how many requests each host would get, and asks nobody

It asks for headers, for the day and number of rows that a service names, and for license pages. It never downloads the data.
robots.txt is read first and kept to, with its Crawl-delay; one that fails means we stay away. Each host is asked by one thread, with a pause.
After a 401, 403, 429 or a page that asks for a login, a host is left alone until the next run. Nothing is tried in another way."""
import argparse, collections, concurrent.futures as cf, csv, datetime as dt, email.utils, hashlib, html, json, os, pathlib, re, ssl, sys, time, urllib.error, urllib.parse, urllib.request

import certifi
import protego

HERE = pathlib.Path(__file__).resolve().parent
AGENT = "RoadCommons-check/1.0 (+https://roadcommons.org/)"
PAUSE, LONGEST_DELAY, TIMEOUT, SOME = 2, 60, 40, 5 << 20  # seconds between requests to a host; the longest Crawl-delay we wait for, else the host is left out; seconds; bytes of a reply that are read
WEEK = 5  # days after which a second failure counts as one of another week
COLUMNS = ("source", "publisher", "place", "our_copy", "checked_on", "data", "newest_date_named", "rows", "license_page", "since")
NOT_ASKED = "Not checked automatically"


class Closed(Exception):
    """The host does not want this, so the rest of the run goes on without it."""


class Failed(Exception):
    """No answer that says anything."""


class Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None  # Host.ask follows by itself, after a look at the robots.txt of the next host


OPEN = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=certifi.where())), Stay).open


def origin(url):
    u = urllib.parse.urlsplit(url)
    return f"{u.scheme}://{u.netloc}".lower()


def request(url, method="GET"):
    """(status, headers, bytes). An answer of any status is an answer."""
    try:
        with OPEN(urllib.request.Request(url, headers={"User-Agent": AGENT}, method=method), timeout=TIMEOUT) as r:
            return r.status, r.headers, r.read(SOME) if method == "GET" else b""
    except urllib.error.HTTPError as e:
        return e.code, e.headers, b""
    except Exception as e:  # timeouts, resets, certificates, names that are gone
        raise Failed(type(getattr(e, "reason", e)).__name__) from None


class Host:
    """One origin: its rules, and when it may be asked next."""
    def __init__(self, start):
        self.origin, self.rules, self.next, self.count = start, None, 0, 0

    def wait(self, pause):
        time.sleep(max(0, self.next - time.monotonic()))
        self.next = time.monotonic() + pause
        self.count += 1

    def learn(self):
        self.wait(PAUSE)
        try:
            status, headers, body = request(to := self.origin + "/robots.txt")
            for _ in range(5):  # as many as RFC 9309 asks for
                if status not in (301, 302, 303, 307, 308) or not headers.get("Location"):
                    break
                self.wait(PAUSE)
                status, headers, body = request(to := urllib.parse.urljoin(to, headers["Location"]))
        except Failed as e:
            raise Failed(f"robots.txt: {e}") from None
        if status >= 500 or status in (408, 429) or 300 <= status < 400:
            raise Closed(f"robots.txt answered {status}")
        self.rules = protego.Protego.parse(body.decode("utf-8", "replace") if status < 300 else "")  # 4xx: there are no rules (RFC 9309)
        self.pause = max(PAUSE, self.rules.crawl_delay(AGENT) or 0)
        if self.pause > LONGEST_DELAY:
            raise Closed(f"asks for {self.pause:.0f} seconds between requests")

    def ask(self, url, method, others):
        for _ in range(5):
            host = self if origin(url) == self.origin else others.setdefault(origin(url), Host(origin(url)))
            if host.rules is None:
                host.learn()
            if not host.rules.can_fetch(url, AGENT):
                raise Closed("robots.txt closes the address")
            host.wait(host.pause)
            status, headers, body = request(url, method)
            if status in (301, 302, 303, 307, 308) and headers.get("Location"):
                url = urllib.parse.urljoin(url, headers["Location"])
                continue
            if status in (401, 403, 429, 202):  # 202 without data: a check for robots
                raise Closed(f"answered {status}")
            if status >= 400:
                raise Failed(f"answered {status}")
            return headers, body
        raise Failed("too many redirects")


# ---- what an answer says

def words(page):
    """The text of a page, to look for a phrase in."""
    page = re.sub(r"(?s)<(script|style)\b.*?</\1>", " ", page)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", page)))


def of_day(seconds):
    return dt.datetime.fromtimestamp(seconds, dt.UTC).date().isoformat() if seconds else ""


def read(kind, headers, body):
    """{day, rows, mark} of an answer about data, each only if it is there. mark: what else would change with the file."""
    if kind == "head":
        try:
            at = email.utils.parsedate_to_datetime(headers["Last-Modified"]).timestamp()
        except (TypeError, ValueError):
            at = 0
        if at and abs(at - time.time()) < 600:  # made while we asked: its date says nothing, and neither does the rest
            return {}
        return {"day": of_day(at)} if at else {"mark": re.sub(r'^W/|"|(--?gzip)+(?="?$)', "", headers.get("ETag") or "") or headers.get("Content-Length") or ""}
    if kind == "count" and (found := re.search(rb'(?:numberMatched|numberOfFeatures)="?(\d+)', body)):
        return {"rows": int(found[1])}
    try:
        said = json.loads(body)
    except ValueError:
        raise Failed("no answer that can be read") from None
    if said.get("error"):
        code = (said["error"] or {}).get("code") if isinstance(said["error"], dict) else None
        raise (Closed if code in (401, 403, 429, 498, 499) else Failed)(f"answered {code or 'with an error'}")
    if kind == "count":
        return {"rows": said["count"]} if "count" in said else {}
    if kind == "socrata":
        return {"day": of_day(said.get("rowsUpdatedAt"))}
    if kind == "collection":
        return {"day": str(said.get("updated") or "")[:10]}
    edits = said.get("editingInfo") or {}
    return {"day": of_day((edits.get("dataLastEditDate") or edits.get("lastEditDate") or 0) / 1000)}


def talk(host, asks, until, others):
    """[(source, about, answer, problem)] of one host, one after the other. problem: "" or closed, failed, skipped."""
    out, shut, had = [], "", {}
    for source, about, ask in asks:
        if shut or time.monotonic() > until:
            out.append((source, about, {}, shut or "skipped"))
            continue
        try:
            how = ("HEAD" if ask.get("kind") == "head" else "GET", ask["url"])
            if how not in had:  # several sources name the same page
                try:
                    had[how] = host.ask(ask["url"], how[0], others)
                except Failed as e:
                    had[how] = e
            if isinstance(had[how], Failed):
                raise had[how]
            headers, body = had[how]
            if about == "license":
                text = body.decode(ask.get("encoding", "utf-8"), "replace")
                flat = words(text)
                answer = {"words": all(w in text or w in flat for w in ask["words"])}
            else:
                answer = read(ask["kind"], headers, body)
            out.append((source, about, answer, ""))
        except Closed as e:
            shut = "" if "closes the address" in str(e) else "closed"
            out.append((source, about, {}, "closed"))
            print(f"{host.origin}: {e}", flush=True)
        except Failed as e:
            shut = "failed" if host.rules is None else ""
            out.append((source, about, {}, "failed"))
            print(f"{host.origin}: {e} ({source})", flush=True)
    return out


# ---- what it means for a source

def judge(source, answers, old, today):
    """The new entry of state.json. A first week without an answer changes nothing; the second one is said."""
    fresh = old.get("our_copy") != source["our_copy"]  # a new copy of ours starts anew
    new = {"our_copy": source["our_copy"], **{k: old.get(k, "") for k in ("data", "since", "license", "license_since", "checked_on", "day", "rows", "mark", "failed", "license_failed")}}
    data, pages = [[a for a in answers if (a[1] == "license") is yes] for yes in (False, True)]

    def put(name, since, state):
        if new[name] != state:
            new[name], new[since] = state, today

    def failing(name, since, mark):
        new[mark] = new[mark] or today
        if (dt.date.fromisoformat(today) - dt.date.fromisoformat(new[mark])).days >= WEEK and new[name] != "No answer":
            new[name], new[since] = "No answer", new[mark]

    problems = {a[3] for a in data}
    if not data or "closed" in problems:
        put("data", "since", NOT_ASKED)
        new["failed"] = ""
    elif "failed" in problems:
        failing("data", "since", "failed")
    elif "skipped" not in problems:
        said = [a[2] for a in data]
        day, rows = max((x.get("day") or "" for x in said), default=""), sum(x.get("rows") or 0 for x in said)
        mark = hashlib.sha256(json.dumps(sorted(x["mark"] for x in said if x.get("mark"))).encode()).hexdigest()[:12] if any(x.get("mark") for x in said) else ""
        moved = not fresh and (old.get("rows") and rows != old["rows"] or old.get("mark") and mark != old["mark"])
        if source["our_copy"] and day > source["our_copy"]:
            state = "Newer than our copy"
        elif moved or not fresh and old.get("data") == "Changed since our copy":
            state = "Changed since our copy"
        else:
            state = "Nothing newer" if day else "No change seen, the publisher names no date" if rows or mark else "Reachable, gives nothing to compare"
        put("data", "since", state)
        new |= {"day": day, "rows": rows, "mark": mark, "failed": "", "checked_on": today}
    problems = {a[3] for a in pages}
    if not pages or "closed" in problems:
        put("license", "license_since", NOT_ASKED)
        new["license_failed"] = ""
    elif any(a[2].get("words") is False for a in pages):
        put("license", "license_since", "Page changed, to be read again")
    elif "failed" in problems:
        failing("license", "license_since", "license_failed")
    elif "skipped" not in problems:
        put("license", "license_since", "Same words")
        new["license_failed"] = ""
    return new


def table(sources, state):
    return [{"source": s["source"], "publisher": s["publisher"], "place": s["place"], "our_copy": s["our_copy"], "checked_on": e["checked_on"], "data": e["data"], "newest_date_named": e["day"],
             "rows": e["rows"] or "", "license_page": e["license"], "since": e["since"]} for s in sources if (e := state.get(s["source"]))]


def write(path, text):
    part = path.with_name(path.name + ".part")
    part.write_text(text, encoding="utf-8", newline="")
    os.replace(part, path)


def summary(rows, hosts, minutes):
    count = lambda c: "\n".join(f"| {k} | {n} |" for k, n in collections.Counter(r[c] or "Not reached yet" for r in rows).most_common())
    return f"{sum(h.count for h in hosts)} requests to {len(hosts)} hosts in {minutes:.0f} minutes.\n\n| Data | Sources |\n|---|--:|\n{count('data')}\n\n| License page | Sources |\n|---|--:|\n{count('license_page')}\n"


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--only", nargs="+", default=[])
    p.add_argument("--plan", action="store_true")
    p.add_argument("--minutes", type=float, default=50, help="after that nothing new is asked")
    p.add_argument("--folder", type=pathlib.Path, default=HERE, help="where status.csv and state.json are")
    a = p.parse_args()
    sources = json.loads((HERE / "sources.json").read_text(encoding="utf-8"))
    asks = collections.defaultdict(list)
    for s in sources:
        if not a.only or s["source"] in a.only:
            for about in ("data", "license"):
                for ask in s[about]:
                    asks[origin(ask["url"])].append((s["source"], about, ask))
    if a.plan:
        print("\n".join(f"{len(v):4} {k}" for k, v in sorted(asks.items(), key=lambda x: -len(x[1]))), f"\n{sum(map(len, asks.values()))} requests and {len(asks)} for robots.txt")
        return
    path, start, today = a.folder / "state.json", time.monotonic(), dt.datetime.now(dt.UTC).date().isoformat()
    state = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    hosts, answers, further = [Host(o) for o in asks], collections.defaultdict(list), {}
    with cf.ThreadPoolExecutor(8) as pool:
        for part in pool.map(lambda h: talk(h, asks[h.origin], start + 60 * a.minutes, further.setdefault(h.origin, {})), hosts):
            for source, *rest in part:
                answers[source].append((source, *rest))
    for s in sources:
        if not a.only or s["source"] in a.only:
            state[s["source"]] = judge(s, answers[s["source"]], state.get(s["source"], {}), today)
    known = {s["source"] for s in sources}
    state = {k: v for k, v in sorted(state.items()) if k in known}
    write(path, json.dumps(state, indent=1, ensure_ascii=False) + "\n")
    rows = table(sources, state)
    with open(a.folder / "status.csv", "w", newline="", encoding="utf-8") as fh:
        out = csv.DictWriter(fh, COLUMNS, lineterminator="\n")
        out.writeheader()
        out.writerows(rows)
    text = summary(rows, [*hosts, *(h for f in further.values() for h in f.values())], (time.monotonic() - start) / 60)
    print(text)
    if to := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(to, "a", encoding="utf-8") as fh:
            fh.write(text)


if __name__ == "__main__":
    main()
