"""What every program on this computer knows of a host, in one file per host, and whose turn it is to ask it. Used by robots.py, so by every fetch, sample and licence page, and by look.py.

One request at a time to one host: who asks holds the file's lock until the reply is read, across threads and programs. A host that answers 429 (too many requests) is closed to all of them for a day. Only if it
names a Retry-After of at most a minute there is one wait and one more try, once a day; the next 429 closes it. An address that answered 401 or 403 is not asked for again, and a 403 closes its
host to all of them for a day too, whatever a program still has in its list; only on servers that many owners share (SHARED) the others stay open. Other servers of the same owner have to be closed by hand: close().

The folder is the same whatever RST_DATA and RST_TMP say, as a note that each program keeps for itself is none. RST_HOSTS is for tests. Another computer cannot
see these notes: only one fetches, and on the others RST_NO_REQUESTS=1 stops every request before it is made."""
import email.utils, fcntl, json, os, pathlib, re, sys, threading, time

from . import places

DAY, SHORT = 86400, 60  # seconds: how long a 429 closes a host; the longest Retry-After that is worth a wait
OLD = pathlib.Path(places.MAC["RST_DATA"]) / "tmp/look"  # where the Mac kept the notes until 2026-12-23. Nothing is written on that disk now; a note is read there once, when a host has none in the new place
SHARED = ("arcgis.com", "amazonaws.com", "windows.net", "googleapis.com", "github.com", "github.io", "githubusercontent.com", "zenodo.org", "cloudfront.net")  # one owner's 403 says nothing about the next one's data
MINE = threading.local()  # the turns that this thread holds: it may take one again


class Closed(SystemExit):
    """The host or the address has turned us away. Ends the program."""


def folder():
    return pathlib.Path(os.environ.get("RST_HOSTS") or pathlib.Path.home() / ".cache/road-data-build/look")


def is_robots(url):
    """A robots.txt that answers 401 or 403 means that there are no rules (RFC 9309, 2.3.1.3), not that the host turns us away. Asked for as a page, it must not close the host for the others."""
    return url.partition("?")[0].partition("://")[2].partition("/")[2] == "robots.txt"


def plain(host):
    return re.sub(r":(80|443)$", "", host.lower().rpartition("@")[2])


def close(host, why):
    """Closes a host for a day that did not turn us away itself, such as another server of the same owner. `why` is what the note says."""
    with turn(host) as t:
        t.known.update(rest_until=max(time.time() + DAY, t.known.get("rest_until", 0)), rest_why=why)


class Turn:
    """The right to ask one host, with what is known of it in `known`, which is written back at the end. `with turn(host) as t`, or release() by hand."""
    def __init__(self, host):
        if os.environ.get("RST_NO_REQUESTS"):  # on a computer that only converts: the notes below are those of one computer, and two must not ask the same host
            raise Closed(f"{host} is not asked: RST_NO_REQUESTS is set on this computer")
        self.host, self.depth, self.mine = host, 1, MINE.__dict__.setdefault("turns", {})
        folder().mkdir(parents=True, exist_ok=True)
        self.path = folder() / (re.sub(r"[^\w.-]", "_", f"https://{host}") + ".json")
        self.file = open(self.path, "a+", encoding="utf-8")
        start, told = time.monotonic(), False
        while True:
            try:
                fcntl.flock(self.file, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                threading.Event().wait(0.1)
            if not told and time.monotonic() - start > 60:
                told = not print(f"  waiting: another request to {host} is under way", file=sys.stderr, flush=True)
        self.file.seek(0)
        self.was = self.file.read()
        if not self.was and not os.environ.get("RST_HOSTS") and (old := OLD / self.path.name).exists():
            self.was = old.read_text(encoding="utf-8")
            self.file.write(self.was)
        try:
            self.known = json.loads(self.was or "{}")
        except ValueError:
            self.file.close()
            raise SystemExit(f"{self.path} cannot be read, so it is not known whether {host} has turned us away. Look at it") from None
        self.mine[host] = self

    def keep(self):
        """Writes down what is known now, so that it is there also if the program is ended before the host answers."""
        now = json.dumps(self.known, indent=1, ensure_ascii=False)
        if now != self.was:
            self.file.seek(0)
            self.file.truncate()
            self.file.write(now)
            self.file.flush()
            self.was = now

    def release(self):
        self.depth -= 1
        if self.depth:
            return
        self.mine.pop(self.host, None)
        self.keep()
        self.file.close()  # gives up the lock

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.release()

    def check(self, url):
        """Stops the program if the host is closed for now or the address was refused."""
        if time.time() < self.known.get("rest_until", 0):
            raise Closed(f"{self.host} {self.known.get('rest_why') or 'answered 429, too many requests'}; leave it alone until tomorrow ({time.strftime('%Y-%m-%d %H:%M', time.localtime(self.known['rest_until']))}): {url}")
        if (why := self.known.get("refused", {}).get(url)) and not is_robots(url):
            raise Closed(f"{why}: {url}")

    def heard(self, url, code, headers):
        """Notes a refusal. After a 429 it stops the program, or returns if one more try is allowed: `next` is then set to when."""
        if code in (401, 403) and is_robots(url):
            return
        if code in (401, 403):
            self.known.setdefault("refused", {})[url] = f"{self.host} answered {code} on {time.strftime('%Y-%m-%d')}: closed, do not try another way"
        if code == 403 and not self.host.partition(":")[0].endswith(SHARED):
            close(self.host, f"answered 403 on {time.strftime('%Y-%m-%d')} to {url}, so the whole host is closed for the day")
        if code == 429:
            now, wait = time.time(), seconds((headers or {}).get("Retry-After"))
            if wait is not None and wait <= SHORT and now - self.known.get("waited", 0) > DAY:
                self.known.update(waited=now, next=now + wait)
                print(f"  {self.host} answered 429 and asks for {wait:.0f} s; one more try after that", file=sys.stderr, flush=True)
                return
            self.known.update(rest_until=now + DAY, rest_why=None)
            raise Closed(f"{self.host} answered 429, too many requests. It is closed for a day to every program on this computer: {url}")


def seconds(text):
    """A Retry-After in seconds, given as a number or a date; None if there is none."""
    try:
        return max(0.0, float(text) if re.fullmatch(r"\s*\d+\s*", text or "") else email.utils.parsedate_to_datetime(text).timestamp() - time.time())
    except (TypeError, ValueError):
        return None


def turn(host):
    """Waits until nobody else asks this host."""
    host = plain(host)
    if held := MINE.__dict__.setdefault("turns", {}).get(host):
        held.depth += 1
        return held
    return Turn(host)
