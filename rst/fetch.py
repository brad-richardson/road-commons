"""Resumable downloads. Each fetch method leaves its files in <raw>/<area>/ plus state.json, which says when it is done."""
import calendar, concurrent.futures as cf, csv, email.utils, fnmatch, gzip, hashlib, io, json, pathlib, random, re, threading, time, http.client, urllib.error, urllib.parse, urllib.request, zipfile, zlib

from . import checked, hosts, places, robots, safely
from .robots import USER_AGENT, opened

MAX_PARALLEL = 4
csv.field_size_limit(1 << 30)  # one line can be megabytes of coordinates


class SourceChanged(RuntimeError):
    pass


class ServerGone(RuntimeError):
    """A server that failed or did not answer three times in a row. This run does not ask it again."""


GONE, LINES, LOCK = {}, {}, threading.Lock()  # host: why it is not asked again in this run; the lock behind which its requests stand in line


def retrying(once, url, tries=3, moved=lambda: False):
    """once(), at most three times in a row after server errors, timeouts and cut connections; a try that brought something, which `moved` says, does not count. Other threads that ask the same host wait meanwhile, so the tries do not add up. A 429 ends the program at once: it is not tried
    again, but for the one short wait that hosts.py allows."""
    host = hosts.plain(robots.split(url)[1])
    with LOCK:
        line = LINES.setdefault(host, threading.RLock())
    with line:
        failures = 0
        while True:
            if host in GONE:
                raise ServerGone(f"{host} is not asked again in this run: {GONE[host]}")
            wait = None
            try:
                return once()
            except urllib.error.HTTPError as e:
                if e.code == 429:  # in the text of a reply with status 200, as from ArcGIS; opened() has dealt with all others
                    with hosts.turn(host) as t:
                        t.heard(url, e.code, e.headers)
                    continue
                if e.code != 408 and e.code < 500:
                    raise RuntimeError(f"HTTP {e.code} {url}\n{e.read()[:500]!r}") from e
                err, wait = e, hosts.seconds(e.headers.get("Retry-After"))
            except Exception as e:  # timeouts, resets, IncompleteRead, bad gzip
                err = e
            failures = 1 if moved() else failures + 1
            if failures == tries or (wait or 0) > 300:
                if isinstance(err, (OSError, http.client.HTTPException)):  # with HTTPError and URLError
                    GONE[host] = f"{failures} failures in a row, the last: {err}"
                    raise ServerGone(f"{url}: {GONE[host]}") from err
                raise err
            wait = 2 ** failures + random.random() if wait is None else wait
            print(f"  retry in {wait:.0f}s: {err}", flush=True)
            time.sleep(wait)


def get(url, params, headers=None, check=None):
    """GET with gzip. Returns (gzipped bytes, headers). check(plain bytes) may raise, and is retried like the request."""
    full = url + "?" + urllib.parse.urlencode(params)

    def once():
        req = urllib.request.Request(full, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip", **(headers or {})})
        with opened(req, timeout=300) as r:
            body = r.read()
            if r.headers.get("Content-Encoding") != "gzip":
                body = gzip.compress(body, 6)
            plain = gzip.decompress(body)  # raises if the body was cut short
            if check:
                check(plain)
            return body, r.headers
    return retrying(once, full)


def utc_now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def write_atomic(path, data):
    safely.data(path, data)


def socrata_totals(cfg, raw):
    f, t = cfg["fetch"], cfg["fetch"]["totals"]
    keys = [f["area_column"], t["class_column"]]
    select = keys + [f"{expr} as {name}" for name, expr in t["select"].items()]
    body, headers = get(f["url"] + ".json", {"$select": ",".join(select), "$group": ",".join(keys), "$limit": 50000})
    codes = {str(v): k for k, v in cfg["areas"].items()}
    out = []
    for row in json.loads(gzip.decompress(body)):
        code = row.pop(keys[0], None)
        out.append({"area": codes.get(code, f"unlisted:{code}"), "class": row.pop(keys[1], None),
                    **{k: float(row.get(k) or 0) for k in t["select"]}})
    write_atomic(raw / "totals.json", json.dumps(
        {"source_modified": headers.get("X-SODA2-Truth-Last-Modified"), "rows": out}).encode())


def socrata_area(cfg, raw, area):
    f, key, cols = cfg["fetch"], cfg["fetch"]["key"], cfg["fetch"]["columns"].split()
    d = raw / area
    d.mkdir(parents=True, exist_ok=True)
    state_path = d / "state.json"
    s = json.loads(state_path.read_text()) if state_path.exists() else {
        "pages": 0, "rows": 0, "last": None, "done": False, "source_modified": None, "seconds": 0, "bytes": 0}
    where = f"{f['area_column']}={cfg['areas'][area]} and ({f['where']})"
    while not s["done"]:
        t0 = time.time()
        body, headers = get(f["url"] + ".csv", {
            "$select": ",".join(cols), "$order": key, "$limit": f["page_rows"],
            "$where": where + (f" and {key} > {s['last']}" if s["last"] else "")})
        modified = headers.get("X-SODA2-Truth-Last-Modified")
        if s["source_modified"] not in (None, modified):
            raise SourceChanged(f"{area}: source changed from {s['source_modified']} to {modified} partway; "
                                f"delete {d} and fetch it again")
        rows = list(csv.DictReader(io.TextIOWrapper(io.BytesIO(gzip.decompress(body)), "utf-8", newline="")))
        if rows:
            s["pages"] += 1
            write_atomic(d / f"p{s['pages']:05}.csv.gz", body)
            if len(have := s.setdefault("page_sha256", [])) == s["pages"] - 1:  # not for a fetch that was begun before these were kept
                have.append(hashlib.sha256(body).hexdigest())
            s["last"] = rows[-1][key]
        s.update(rows=s["rows"] + len(rows), source_modified=modified, done=len(rows) < f["page_rows"],
                 seconds=round(s["seconds"] + time.time() - t0, 1), bytes=s["bytes"] + len(body), retrieved_at=utc_now())
        write_atomic(state_path, json.dumps(s).encode())
    return s


def fill(text, cfg, area):
    """{code} is the area's value in the config; if that is a mapping, each {key} is its value. For names and addresses; for SQL of ours it is checked.fill."""
    for key, value in checked.area_values(cfg, area).items():
        text = text.replace(f"{{{key}}}", str(value))
    return text


def opens(path):
    """Reads an archive (zip, xlsx, gpkg.zip, gzip) to its end; says what it is, or None if it is something else. Raises OSError if it is broken."""
    with open(path, "rb") as fh:
        start = fh.read(4)
    try:
        if start[:2] == b"PK":
            with zipfile.ZipFile(path) as z:
                if z.testzip():
                    raise zipfile.BadZipFile(f"bad file inside: {z.testzip()}")
            return "zip"
        if start[:2] == b"\x1f\x8b":
            with gzip.open(path) as fh:
                while fh.read(1 << 20):
                    pass
            return "gzip"
    except (zipfile.BadZipFile, EOFError, zlib.error) as e:
        raise OSError(f"the reply was cut or broken: {e}") from e


def close_in_time(a, b):
    """Two dates of HTTP that are the same or at most an hour apart: one file, copied to several servers."""
    try:
        return a == b or abs(email.utils.parsedate_to_datetime(a) - email.utils.parsedate_to_datetime(b)).total_seconds() <= 3600
    except (TypeError, ValueError):
        return False


WORTH = 10 << 20  # bytes that a cut download has to bring for the try not to count as failed


def download(folder, name, url, cookies=False):
    """Saves one plain file and returns its record, with the SHA-256 of the bytes as they came, which the file has to have when it is read back from the disk. cookies: see robots.opened. A cut download goes on where it stopped, unless the file changed in the meantime.
    Several servers behind one name can each have an ETag of their own for the same file. If the size is the same and the dates are at most an hour apart, the rest is asked for without the tag, and an archive is then read to its end.
    If the server does not say how long the file is, the record says so in `no_size_given`, with what was checked instead."""
    part, seen = folder / (name + ".part"), {}
    part.unlink(missing_ok=True)
    came = {"digest": hashlib.sha256(), "bytes": 0}

    def moved():
        """Has a try brought at least WORTH more than any before?"""
        size = part.stat().st_size if part.exists() else 0
        if size < seen.get("best", 0) + WORTH:
            return False
        seen["best"] = size
        return True

    def once():
        have = part.stat().st_size if part.exists() else 0
        if have != came["bytes"]:  # the disk took less than came: read it all again
            part.unlink(missing_ok=True)
            have = 0
        headers = {"User-Agent": USER_AGENT}
        if have and seen.get("by_date"):
            headers |= {"Range": f"bytes={have}-"}
        elif have and seen.get("etag"):
            headers |= {"Range": f"bytes={have}-", "If-Range": seen["etag"]}
        try:
            reply = opened(urllib.request.Request(url, headers=headers), timeout=300, cookies=cookies)
        except urllib.error.HTTPError as e:
            if e.code != 416:
                raise
            part.unlink()  # nothing is left after what we have, but that reply was cut, so read it all again
            raise OSError("no more bytes to go on with") from e
        with reply as r:
            resumed = r.status == 206
            size = (r.headers.get("Content-Range") or "").rpartition("/")[2] if resumed else r.headers.get("Content-Length")
            same = size and size == seen.get("size") and close_in_time(r.headers.get("Last-Modified"), seen.get("modified"))
            again = have and not resumed and same and not seen.get("by_date")
            if seen.get("by_date") and not same:
                part.unlink()
                seen.clear()
                raise OSError("the file changed meanwhile, so it is read again from its start")
            if not again:
                take(r, have, resumed)
        if again:  # the same file with another tag: ask for the rest alone, and compare date and size in the reply
            seen["by_date"] = True
            once()

    def take(r, have, resumed):
        length, chunked = r.headers.get("Content-Length"), "chunked" in (r.headers.get("Transfer-Encoding") or "").lower()
        if resumed and r.headers.get("Last-Modified") != seen.get("modified"):
            seen["dates_differ"] = True
        else:
            seen.update(etag=r.headers.get("ETag"), modified=r.headers.get("Last-Modified"))
        seen["note"] = None
        if not resumed:
            seen["size"] = length
            came.update(digest=hashlib.sha256(), bytes=0)
        with open(part, "ab" if resumed else "wb") as fh:
            while piece := r.read(1 << 20):  # raises if a chunked reply stops before its last chunk
                came["digest"].update(piece)
                came["bytes"] += len(piece)
                fh.write(piece)
        got = came["bytes"]
        if length is not None:
            size = (have if resumed else 0) + int(length)
            if got != size:
                raise OSError(f"got {got} of {size} bytes")
        elif chunked:
            seen["note"] = "chunked reply, read to its last chunk"
        else:
            try:
                kind = opens(part)
            except OSError:
                part.unlink()
                raise
            seen["note"] = f"connection closed at the end; the {kind} file opens and is whole" if kind else "NOT CHECKED: a cut could not be seen"
            if not kind:
                print(f"  warning: {name}: the server gave no size and closed the connection, so a cut could not be seen", flush=True)
    retrying(once, url, moved=moved)
    if seen.get("by_date"):
        try:
            whole = opens(part)
            if seen.get("dates_differ") and not whole:
                raise OSError("pieces of copies with different dates, and no archive that would show whether they fit")
        except OSError:
            part.unlink()
            raise
        seen["note"] = "pieces from several servers, put together by the file's size and date" + ("; the archive is whole" if whole else "")
    record = {"url": url, "bytes": came["bytes"], "modified": seen["modified"], "sha256": came["digest"].hexdigest()}
    if seen["etag"]:
        record["etag"] = seen["etag"]
    if seen["note"]:
        record["pieces" if seen.get("by_date") else "no_size_given"] = seen["note"]
    safely.kept(part, folder / name, record["bytes"], record["sha256"])
    return record


def zip_member(folder, name, url):
    """Saves one table of a large zip on the server, `https://.../export.zip#table.txt`, without the rest: its place is in the list at the end of the zip, and only those bytes are asked for. Checked against the size and
    checksum in that list. Kept gzipped if our name ends in .gz. Returns its record, like download."""
    address, member = url.split("#", 1)

    def piece(first, last=""):
        def once():
            want = f"bytes={first}" if first < 0 else f"bytes={first}-{last}"
            with opened(urllib.request.Request(address, headers={"User-Agent": USER_AGENT, "Range": want}), timeout=600) as r:
                if r.status != 206:
                    raise RuntimeError(f"the server does not send parts of a file: {r.status} {address}")
                body = r.read()
                if len(body) != int(r.headers["Content-Length"]):
                    raise OSError("the reply was cut")
                return body, r.headers
        return retrying(once, address)

    end, headers = piece(-(1 << 16))
    size = int(headers["Content-Range"].rpartition("/")[2])
    start = size - len(end)

    class Tail(io.RawIOBase):  # the zip as zipfile sees it: its end is here, the rest is not asked for
        at = 0
        def seekable(self): return True
        def readable(self): return True
        def tell(self): return self.at
        def seek(self, to, whence=0):
            self.at = to + (0, self.at, size)[whence]
            return self.at
        def read(self, n=-1):
            if self.at < start:
                raise RuntimeError(f"the list of {address} is longer than the {len(end)} bytes read")
            out = end[self.at - start:] if n is None or n < 0 else end[self.at - start:self.at - start + n]
            self.at += len(out)
            return out
    z = zipfile.ZipFile(Tail()).getinfo(member)
    head, _ = piece(z.header_offset, z.header_offset + 29)
    first = z.header_offset + 30 + int.from_bytes(head[26:28], "little") + int.from_bytes(head[28:30], "little")
    body, now = piece(first, first + z.compress_size - 1)
    if now.get("ETag") != headers.get("ETag") or now.get("Last-Modified") != headers.get("Last-Modified"):
        raise SourceChanged(f"{address} was changed while it was read")
    plain = zlib.decompress(body, -15) if z.compress_type == zipfile.ZIP_DEFLATED else body
    if len(plain) != z.file_size or zlib.crc32(plain) != z.CRC:
        raise OSError(f"{member} does not have the size and checksum that the zip gives")
    data = gzip.compress(plain, 6, mtime=0) if name.endswith(".gz") else plain
    write_atomic(folder / name, data)
    return {"url": url, "bytes": len(data), "modified": headers.get("Last-Modified"), "sha256": hashlib.sha256(data).hexdigest()} | ({"etag": headers["ETag"]} if headers.get("ETag") else {})


def load_state(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    return json.loads(path.read_text()) if path.exists() else {
        "done": False, "files": {}, "source_modified": None, "seconds": 0, "bytes": 0}


def missing(cfg, area, folder, s):
    """{name: url} of the config's `files` that are not in the folder and its state. Names and URLs may use the area's values, see fill."""
    named = {fill(n, cfg, area): fill(u, cfg, area) for n, u in (cfg["fetch"].get("files") or {}).items()}
    return {n: u for n, u in named.items() if n not in s.get("files", {}) or not (folder / n).exists()}


def placed_by_hand(page, url):
    """The one file that matches a file:// address, in which * stands for what is not known beforehand, such as a date in the name."""
    path = pathlib.Path(urllib.request.url2pathname(url.removeprefix("file://")))
    found = [p for p in path.parent.iterdir() if fnmatch.fnmatchcase(p.name, path.name) and not p.name.startswith("._")] if path.parent.is_dir() else []
    if len(found) != 1:
        raise SystemExit(f"{len(found)} files match {path}, and it has to be one. A person has to download it at {page} and put it there")
    return found[0]


def plain_files(cfg, area, path, s):
    """Downloads the config's `files: {name: url}` (`export.zip#table.txt` is one table of a zip, see zip_member) that state `s`, kept at `path`, does not have yet, also when they were added to
    the config after everything else was fetched. For `file` that is all; the methods that read layers do it first."""
    whole = s["done"]
    for name, url in missing(cfg, area, path.parent, s).items():
        if whole:
            print(f"  {area}: {name} is not there, though the fetch was finished{' on ' + s['retrieved_at'][:10] if s.get('retrieved_at') else ''}; fetching it now", flush=True)
        elif s["files"] and time.time() - calendar.timegm(time.strptime(s["retrieved_at"], "%Y-%m-%dT%H:%M:%SZ")) > 86400:
            raise SourceChanged(f"{area}: the first files are of {s['retrieved_at']}, so the rest may be of another edition; "
                                f"delete {path.parent} and fetch it again")
        t0 = time.time()
        by_hand = cfg["fetch"].get("by_hand")  # the page, or {name: page} when the files are on several
        by_hand = by_hand.get(name) if isinstance(by_hand, dict) else by_hand
        placed = placed_by_hand(by_hand, url) if by_hand and url.startswith("file://") else None
        if re.search(r"(?i)\.zip#.", url) and not placed:
            record = zip_member(path.parent, name, url)
        else:
            record = download(path.parent, name, placed.as_uri() if placed else url, cfg["fetch"].get("cookies", False))
        if placed:  # the page it came from, not a folder of this computer; the date of the file is only that of the download
            record |= {"url": by_hand, "name_at_publisher": placed.name, "modified": None}
        s["files"][name] = record
        if whole:
            record["retrieved_at"] = utc_now()  # its own; the date of the rest stays
        s.update(source_modified=s["source_modified"] or record["modified"], seconds=round(s["seconds"] + time.time() - t0, 1),
                 bytes=s["bytes"] + record["bytes"], retrieved_at=s.get("retrieved_at") if whole else utc_now())
        write_atomic(path, json.dumps(s).encode())


def file_area(cfg, raw, area):
    """One or more plain files."""
    path = raw / area / "state.json"
    s = load_state(path)
    plain_files(cfg, area, path, s)
    s["done"] = True
    write_atomic(path, json.dumps(s).encode())
    return s


def wfs_area(cfg, raw, area):
    """Layers of a WFS (GeoServer) as CSV: {name: {type, key, columns, where}}. Pages go by "key > last key", which loses rows
    if the key repeats; for such a key set `step`, and a page is all rows with a key in a range that wide. Either way the rows
    have to add up to the server's own count."""
    f, d = cfg["fetch"], raw / area
    state_path = d / "state.json"
    s = load_state(state_path)
    s.setdefault("layers", {})
    plain_files(cfg, area, state_path, s)
    base = {"service": "WFS", "version": "2.0.0", "request": "GetFeature"}

    def rows_of(body, key):
        rows = list(csv.DictReader(io.TextIOWrapper(io.BytesIO(gzip.decompress(body)), "utf-8", newline="")))
        if rows and key not in rows[0]:
            raise RuntimeError(f"the reply is not the expected CSV: {gzip.decompress(body)[:300]!r}")
        return rows

    def next_key(layer, where):
        body, _ = get(f["url"], {**base, "typeNames": layer["type"], "outputFormat": "csv", "count": 1, "propertyName": layer["key"],
                                 "sortBy": layer["key"], **({"cql_filter": where} if where else {})})
        return next((int(r[layer["key"]]) for r in rows_of(body, layer["key"])), None)

    def hits(layer):
        where = {"cql_filter": fill(layer["where"], cfg, area)} if layer.get("where") else {}
        body, _ = get(f["url"], {**base, "typeNames": layer["type"], "resultType": "hits", **where})
        return int(re.search(rb'numberMatched="(\d+)"', gzip.decompress(body))[1])

    for name, layer in f["layers"].items():
        now, key = s["layers"].setdefault(name, {"pages": 0, "rows": 0, "last": None, "done": False}), layer["key"]
        if "server_rows" not in now and not now["done"]:
            now["server_rows"] = hits(layer)
        columns = {"propertyName": layer["columns"].replace(" ", "")} if layer.get("columns") else {}
        while not now["done"]:
            t0, last, step = time.time(), now["last"], layer.get("step")
            only = [f"({fill(layer['where'], cfg, area)})"] if layer.get("where") else []
            after = [] if last is None else [f"{key} > " + ("'" + last.replace("'", "''") + "'" if layer.get("text_key") else str(last))]
            if step:  # keys can have wide gaps, so each range starts at the next key there is
                start = next_key(layer, " and ".join(only + after))
                after = [f"{key} between {start} and {start + step - 1}"] if start is not None else after
            where = " and ".join(only + after)
            params = {**base, "typeNames": layer["type"], "outputFormat": "csv", "count": f["page_rows"], "sortBy": key, **columns,
                      **({"cql_filter": where} if where else {})}
            body, _ = get(f["url"], params)
            rows = rows_of(body, key)
            if step and len(rows) >= f["page_rows"]:
                raise RuntimeError(f"{name}: a range of {step} keys fills a page, so some may be missing; make step smaller")
            if rows:
                now["pages"] += 1
                file = f"{name}.{now['pages']:05}.csv.gz"
                write_atomic(d / file, body)
                s["files"][file] = {"url": f["url"] + "?" + urllib.parse.urlencode(params), "bytes": len(body), "modified": None,
                                    "sha256": hashlib.sha256(body).hexdigest()}
                now["last"] = rows[-1][key]
            if step and rows:
                now["last"] = start + step - 1
            now.update(rows=now["rows"] + len(rows), done=not rows if step else len(rows) < f["page_rows"])
            s.update(seconds=round(s["seconds"] + time.time() - t0, 1), bytes=s["bytes"] + len(body), retrieved_at=utc_now())
            if now["done"] and now["rows"] not in (now["server_rows"], again := hits(layer)):
                raise SourceChanged(f"{area} {name}: {now['rows']} rows read, the server counted {now['server_rows']} before and "
                                    f"{again} after; delete {d} and fetch it again")
            write_atomic(state_path, json.dumps(s).encode())
    s["done"] = True
    write_atomic(state_path, json.dumps(s).encode())
    return s


class Pages:
    """Numbered JSON pages of one or more layers in an area's folder, after any plain files, and the state.json that says how far each got."""
    def __init__(self, cfg, raw, area):
        self.dir, self.area = raw / area, area
        self.s = load_state(self.dir / "state.json")
        self.s.setdefault("layers", {})
        plain_files(cfg, area, self.dir / "state.json", self.s)

    def layer(self, name):
        return self.s["layers"].setdefault(name, {"pages": 0, "rows": 0, "last": None, "read": False, "done": False})

    def add(self, name, url, body, rows, last, read, seconds):
        """Saves a page. `last` is where the next one starts; `read` says that there is none."""
        now = self.layer(name)
        if rows:
            now["pages"] += 1
            file = f"{name}.{now['pages']:05}.json.gz"
            write_atomic(self.dir / file, body)
            self.s["files"][file] = {"url": url, "bytes": len(body), "modified": None, "sha256": hashlib.sha256(body).hexdigest()}
        now.update(rows=now["rows"] + rows, last=last, read=read)
        self.s.update(seconds=round(self.s["seconds"] + seconds, 1), bytes=self.s["bytes"] + len(body), retrieved_at=utc_now())
        self.save()

    def save(self):
        write_atomic(self.dir / "state.json", json.dumps(self.s).encode())

    def finish(self, name, ok, why):
        """Only a layer that passed its count is done, so running fetch again cannot step over a failed one."""
        if not ok:
            raise SourceChanged(f"{self.area} {name}: {why}; delete {self.dir} and fetch it again")
        self.layer(name)["done"] = True
        self.save()


def nvdb_area(cfg, raw, area):
    """Road objects of Norway's NVDB: {name: object type}. `params` holds `tidspunkt`, the day that every page is for; each page
    names the start of the next. The rows have to add up to the publisher's own count for that day. A layer can also be {type, params}, with a filter
    of its own, or {type, params, of: layer}: the objects of that type that the ones of an earlier layer name as their parent or child, asked for by id; `gone`: how many of those the publisher has ended and does not return."""
    f, p = cfg["fetch"], Pages(cfg, raw, area)
    client = {"X-Client": USER_AGENT.split("/")[0]}  # the publisher asks for a name
    for name, layer in f["layers"].items():
        layer = layer if isinstance(layer, dict) else {"type": layer}
        now, url, own = p.layer(name), f"{f['url']}/{layer['type']}", {**f["params"], **(layer.get("params") or {})}
        if layer.get("of") and not now["done"]:
            ids = nvdb_relatives(p.dir, layer["of"], layer["type"])
            for i in range(now["last"] or 0, len(ids), 100):
                t0, params = time.time(), {**own, "ider": ",".join(map(str, ids[i:i + 100])), "antall": 100}
                body, _ = get(url, params, client)
                p.add(name, url + "?" + urllib.parse.urlencode(params), body, json.loads(gzip.decompress(body))["metadata"]["returnert"], i + 100, False, time.time() - t0)
                time.sleep(1)
            now["read"] = True
            p.finish(name, now["rows"] == len(ids) - layer.get("gone", 0), f"{now['rows']} rows read, {len(ids)} asked for by id, {layer.get('gone', 0)} known as ended")
        while not now["read"]:
            t0, params = time.time(), {**own, "antall": f["page_rows"], **({"start": now["last"]} if now["last"] else {})}
            body, _ = get(url, params, client)
            meta = json.loads(gzip.decompress(body))["metadata"]
            after = (meta.get("neste") or {}).get("start") if meta["returnert"] else None
            if after and after == now["last"]:
                raise RuntimeError(f"{name}: the page after {after} starts there again")
            p.add(name, url + "?" + urllib.parse.urlencode(params), body, meta["returnert"], after, not after, time.time() - t0)
        if not now["done"]:
            body, _ = get(url + "/statistikk", {k: own[k] for k in ("tidspunkt", "egenskap") if k in own}, client)
            now["server_rows"] = json.loads(gzip.decompress(body))["antall"]
            p.finish(name, now["rows"] == now["server_rows"], f"{now['rows']} rows read, the publisher counts {now['server_rows']}")
    p.s["done"] = True
    p.save()
    return p.s


def nvdb_relatives(folder, name, kind):
    """Ids of the objects of one type that the objects of a fetched layer name under `relasjoner`, in order."""
    out = set()
    for page in sorted(q for q in folder.glob(f"{name}.*.json.gz") if not q.name.startswith("._")):
        for o in json.loads(gzip.decompress(page.read_bytes()))["objekter"]:
            out |= {i for side in ("foreldre", "barn") for r in (o.get("relasjoner") or {}).get(side) or [] if r["type"]["id"] == kind for i in r["vegobjekter"]}
    return sorted(out)


def arcgis_json(url, params):
    """(gzipped bytes, parsed reply). ArcGIS sends its errors with status 200; the code is inside."""
    def check(plain):
        error = json.loads(plain).get("error")
        if error:
            raise urllib.error.HTTPError(url, int(error.get("code") or 500), error.get("message"), {}, io.BytesIO(plain))
    body, _ = get(url, params, check=check)
    return body, json.loads(gzip.decompress(body))


def arcgis_area(cfg, raw, area):
    """Layers of an ArcGIS feature or map service: {name: {url, where, columns, params}}, url with the layer number; {code} in it is the area's value. Pages are GeoJSON in
    EPSG:4326 unless `params` says otherwise, and go by object id. The layer's edit date and its number of rows have to be the same
    before and after; if not, the publisher was changing it. `at_least` is the fewest rows a layer may have, for one that is emptied
    and filled again every night: halfway through it can look at rest."""
    f, p = cfg["fetch"], Pages(cfg, raw, area)

    def about(layer, where):
        info = arcgis_json(layer["url"], {"f": "json"})[1]
        count = arcgis_json(layer["url"] + "/query", {"f": "json", "where": where, "returnCountOnly": "true"})[1]["count"]
        key = info.get("objectIdField") or next(c["name"] for c in info["fields"] if c["type"] == "esriFieldTypeOID")
        edits = info.get("editingInfo") or {}
        return {"key": key, "edited": edits.get("dataLastEditDate") or edits.get("lastEditDate"), "rows": count}

    for name, layer in f["layers"].items():
        now, where, layer = p.layer(name), fill(layer.get("where", "1=1"), cfg, area), layer | {"url": fill(layer["url"], cfg, area)}
        if now["done"]:
            continue
        if "server" not in now:
            server = about(layer, where)
            if server["rows"] < layer.get("at_least", 0):
                raise RuntimeError(f"{name}: only {server['rows']} rows, expected at least {layer['at_least']}; the publisher may be loading it. "
                                   "Run fetch again later")
            now["server"] = server
        server = now["server"]
        key, columns = server["key"], layer.get("columns", "*").replace(" ", "")
        if columns != "*" and key not in columns.split(","):
            columns = f"{key},{columns}"
        while not now["read"]:
            t0 = time.time()
            params = {"f": "geojson", "outSR": 4326, "outFields": columns, "orderByFields": key, "resultRecordCount": f["page_rows"],
                      "where": f"({where})" + (f" and {key} > {now['last']}" if now["last"] is not None else ""), **(layer.get("params") or {})}
            body, reply = arcgis_json(layer["url"] + "/query", params)
            ids = [(r.get("properties") or r.get("attributes"))[key] for r in reply["features"]]
            if ids and (ids != sorted(ids) or now["last"] is not None and ids[0] <= now["last"]):
                raise RuntimeError(f"{name}: the server does not sort by {key}, so pages could miss rows")
            p.add(name, layer["url"] + "/query?" + urllib.parse.urlencode(params), body, len(ids), ids[-1] if ids else now["last"],
                  not ids or now["rows"] + len(ids) >= server["rows"], time.time() - t0)
        after = about(layer, where)
        p.finish(name, after == server and now["rows"] == server["rows"], f"{now['rows']} rows read; the server said {server} before and {after} after")
    edited = [n["server"]["edited"] for n in p.s["layers"].values() if n["server"]["edited"]]
    if edited:
        p.s["source_modified"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(max(edited) / 1000))
    p.s["done"] = True
    p.save()
    return p.s


def held_area(cfg, raw, area):
    """Tables that the project road-attributes (on this computer) has read from the publisher's files. `tables: {our name: its table}` are copied, with `where` (SQL)
    only the rows of the area; `files_of` are the raw folders they were read from, whose files with address, date and hash go into state.json as those of the data.
    A set of many pages becomes one entry, its hash made as in provenance.raw_facts."""
    f, folder, path = cfg["fetch"], raw / area, raw / area / "state.json"
    home, s = places.folder("RST_HELD"), load_state(path)
    if s["done"]:
        return s
    from .provenance import sha256
    files, times = {}, []
    for of in f["files_of"]:
        origin = home / "raw" / of
        o = json.loads((origin / "state.json").read_text())
        have, address = {n: r for n, r in (o.get("files") or {}).items()}, (f.get("url_of") or {}).get(of) or o.get("url")
        times.append(o.get("retrieved_at") or max(r["retrieved_at"] for r in have.values()))
        if len(have) == 1 and all(r.get("sha256") for r in have.values()):
            files |= have
            continue
        parts = sorted(p for p in origin.iterdir() if p.name != "state.json" and not p.name.startswith("._") and (p.name in have or not have or len(have) == 1))
        lines = "".join(f"{have.get(p.name, {}).get('sha256') or sha256(p)}  {p.name}\n" for p in parts)
        files[f"{of.split('/')[0]}: {f'the lines <sha256>  <name> of {len(parts)} files' if len(parts) > 1 else parts[0].name}"] = {
            "url": address or next(iter(have.values()))["url"], "bytes": sum(p.stat().st_size for p in parts), "modified": o.get("source_modified"),
            "sha256": hashlib.sha256(lines.encode()).hexdigest() if len(parts) > 1 else sha256(parts[0])}
    made = {}
    for name, table in f["tables"].items():
        src = home / table
        if f.get("where"):
            from .convert import connect, lit
            here = safely.table(connect(), f"select * from read_parquet({lit(src)}) where {checked.fill(f['where'], cfg, area)}", folder / name, "format parquet, compression zstd")["sha256"]
            made[name] = {"table": table, "sha256": sha256(src), "sha256_here": here}
        else:
            made[name] = {"table": table, "sha256": safely.copy(src, folder / name)}
    s.update(files=files, retrieved_at=max(times), source_modified=f.get("source_modified") or next((r["modified"] for r in files.values() if r.get("modified")), None), read_by={"project": "road-attributes", "commit": f["commit"], "tables": made},
             bytes=sum((folder / n).stat().st_size for n in f["tables"]), done=True)
    write_atomic(path, json.dumps(s).encode())
    return s


def ogcapi_area(cfg, raw, area):
    """Collections of an OGC API Features service: {name: {url, params}}, url up to and with /items. Pages are GeoJSON as the server sends them, and
    each reply names the address of the next. `last` keeps that address, so a stopped run goes on there. A server that counts (numberMatched) has to
    count what came; one that does not says so in `no_count`, and `expected` in the config is then the only check of the number of rows."""
    f, p = cfg["fetch"], Pages(cfg, raw, area)
    for name, layer in f["layers"].items():
        now = p.layer(name)
        if now["done"]:
            continue
        while not now["read"]:
            t0 = time.time()
            address, _, asked = (now["last"] or "").partition("?")
            url, params = (address, urllib.parse.parse_qsl(asked, keep_blank_values=True)) if address else (
                layer["url"], list({"f": "json", "limit": f["page_rows"], **(layer.get("params") or {})}.items()))
            body, _ = get(url, params, check=lambda plain: json.loads(plain)["features"])
            reply = json.loads(gzip.decompress(body))
            onward = next((x["href"] for x in reply.get("links", []) if x["rel"] == "next"), None)
            if onward and (urllib.parse.urlsplit(onward).netloc != urllib.parse.urlsplit(layer["url"]).netloc or not reply["features"]):
                raise RuntimeError(f"{name}: the next page is on another server, or this one is empty: {onward}")
            now.setdefault("server_rows", reply.get("numberMatched"))
            p.add(name, url + "?" + urllib.parse.urlencode(params), body, len(reply["features"]), onward, not onward, time.time() - t0)
        if now["server_rows"] is None:
            now["no_count"] = "the server does not say how many there are; read to the page that names no next one"
        p.finish(name, now["server_rows"] in (None, now["rows"]), f"{now['rows']} rows read, the server counted {now['server_rows']}")
    p.s["done"] = True
    p.save()
    return p.s


METHODS = {"socrata": (socrata_totals, socrata_area), "file": (None, file_area), "wfs": (None, wfs_area),
           "nvdb": (None, nvdb_area), "arcgis": (None, arcgis_area), "held": (None, held_area), "ogcapi": (None, ogcapi_area)}  # None: the publisher gives no totals


def fetch(cfg, raw, areas):
    totals, one_area = METHODS[cfg["fetch"]["method"]]
    raw.mkdir(parents=True, exist_ok=True)
    robots.decided(cfg, raw)
    GONE.clear()
    try:
        run(cfg, raw, areas, totals, one_area)
    finally:
        robots.save(raw)


def run(cfg, raw, areas, totals, one_area):
    t0 = time.time()
    if totals and not (raw / "totals.json").exists():
        totals(cfg, raw)
    failed, stop = [], threading.Event()

    def one(area):
        if stop.is_set():
            raise ServerGone("not asked for, as the run has stopped")
        try:
            return one_area(cfg, raw, area)
        except (ServerGone, SystemExit):  # the server is gone, or has turned us away
            stop.set()
            raise
    with cf.ThreadPoolExecutor(MAX_PARALLEL) as pool:  # one host still gets one request at a time
        jobs = {pool.submit(one, a): a for a in areas}
        for job in cf.as_completed(jobs):
            try:
                s = job.result()
                rows = f"rows={s['rows']} pages={s['pages']} " if "pages" in s else ""
                print(f"{jobs[job]} {rows}MB={s['bytes'] / 1e6:.0f} "
                      f"elapsed={time.time() - t0:.0f}s", flush=True)
            except Exception as e:
                failed.append(jobs[job])
                print(f"{jobs[job]} FAILED: {e}", flush=True)
    if failed:
        raise SystemExit(f"failed: {failed}. Run the same command again to resume.")
