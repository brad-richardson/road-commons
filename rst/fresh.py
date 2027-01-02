"""Has a publisher changed something since our download? Asks politely, prints a table and changes nothing.

uv run python -m rst.fresh --plan                                 the hosts and how many requests each would get; asks nobody
uv run python -m rst.fresh --host data.example.org [--out t.csv]   one host
uv run python -m rst.fresh --source a_source [--out t.csv]         one source; without either, everything
uv run python -m rst.fresh --only list.csv --data [--out t.csv]    the sources of a list (its column `source`), and only the data, not the licence pages

For each source a few small requests about the data (for files the headers of up to SOME of them; for ArcGIS and Socrata the layer's own description with the day of the last edit; for ArcGIS, WFS and
OGC API also the number of rows) and one for each page the licence was read on. What we hold is read from the state.json beside the raw files, and only without one from fingerprints.csv. Through look.py: robots.txt is read first, in a step of its own; pauses, refusals and 429 are remembered on this computer. After a 401, 403 or 429 the host is left alone. A file that a
person downloaded is not asked for. With --out the rows are added to the table, or replace the older ones of the same address, so that it can be done in parts.

data: `unchanged` (same ETag, or same date and size), `changed`, `same count` (as many rows as we have, which does not say that no value was edited), `cannot tell` (the publisher gives nothing to compare).
`unchanged` is about the address we know: a file with a year in its name stays as it is when the next year comes out beside it. For that there is
page: `new files`, if the page of the data set links to files that it did not link to when we saved it, else `same files`.
licence: `unchanged` (the same file), `same words` (every phrase the licence was read from is still there), `WORDS GONE`. The last means: read the page again before anything else is published."""
import argparse, calendar, collections, csv, email.utils, gzip, hashlib, json, pathlib, re, sys, time, urllib.parse

from . import look, places, provenance, robots
from .fingerprints import FILE, of_state

COLUMNS = ("source", "about", "verdict", "then", "now", "note", "address", "checked_at")
STEP = 20  # seconds between reading a robots.txt and the first page of that host
SOME = 6  # of how many files of a source the headers are asked for
FILES = re.compile(r"""[^\s"'<>\\]+\.(?:csv|zip|xlsx?|gpkg|(?:geo)?json|shp|km[lz]|7z|parquet|xml|gml|ods)\b|https?://[^\s"'<>\\]+/(?:download|resource|datasets/r)/[^\s"'<>\\?]*""", re.I)


def held(folder, source):
    """What lies on this disk now: the rows of fingerprints.py, and for a layer how many rows the server had and when it was last edited."""
    out = []
    for p in sorted(p for p in folder.glob("*/state.json") if not p.parent.name.startswith(".")):
        s = json.loads(p.read_text())
        for r in of_state(source, p.parent.name, s):
            layer = (s.get("layers") or {}).get(r["name"].split(".")[0]) or {}
            server = layer.get("server") or {}
            whole = {} if "#" not in r["url"] else {"bytes": "", "etag": ""}  # a part that was taken out of a larger file has not its size
            out.append(r | whole | {"rows": server.get("rows") or layer.get("server_rows"), "edited": server.get("edited"), "path": p.parent / r["name"]})
    return out


def rows_in(path):
    """How many features or lines a file has that came in one piece, None if we cannot tell."""
    if not path or not path.is_file():
        return None
    with (gzip.open if path.suffix == ".gz" else open)(path, "rb") as fh:
        if path.name.removesuffix(".gz").endswith("json"):
            return len(re.findall(rb'"type"\s*:\s*"Feature"', fh.read()))
        if path.name.removesuffix(".gz").endswith("csv"):
            return sum(1 for _ in csv.reader(line.decode("utf-8", "replace") for line in fh)) - 1
    return None


def counting(method, url):
    """The address that says how many rows a layer has, None if there is none."""
    base, _, query = url.partition("?")
    q = [(k, v) for k, v in urllib.parse.parse_qsl(query, keep_blank_values=True)]
    if method == "arcgis" and base.endswith("/query"):
        where = dict(q).get("where", "1=1")
        return f"{base}?{urllib.parse.urlencode({'where': where, 'returnCountOnly': 'true', 'f': 'json'})}"
    if ("request", "getfeature") in [(k.lower(), v.lower()) for k, v in q] and not any(k.lower() == "version" and v == "1.0.0" for k, v in q):  # 1.0.0 cannot count
        rest = [(k, v) for k, v in q if k.lower() not in ("count", "startindex", "sortby", "outputformat", "propertyname", "resulttype", "maxfeatures")]
        return f"{base}?{urllib.parse.urlencode([*rest, ('resultType', 'hits')], safe=':,')}"
    return None


def day(value):
    """Seconds since 1970 of an ISO time or an HTTP date, None if it is neither."""
    try:
        return calendar.timegm(time.strptime(value[:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError:
        pass
    try:
        return email.utils.parsedate_to_datetime(value).timestamp()
    except (TypeError, ValueError):
        return None


def iso(seconds):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(seconds))


def requests(cfg, prints):
    """[(about, address, how, what we know)] of one source. how: head, arcgis, socrata, page; None if nobody is asked, and then what we know is the reason."""
    method, first, out = cfg["fetch"]["method"], prints[0] if prints else None, []
    if method == "arcgis" and (beside := [f for f in prints if "/query" not in f["url"]]) and len(beside) < len(prints):  # a file beside the layers
        layers = [f for f in prints if f not in beside]
        return requests(cfg | {"licence_evidence": {}}, layers) + requests(cfg | {"fetch": cfg["fetch"] | {"method": "file"}}, beside)
    more = f"the first of {len(prints)} files" if len(prints) > 1 else ""
    if not first:
        out.append(("data", "", None, "nothing downloaded yet"))
    elif cfg["fetch"].get("by_hand"):
        page = cfg["fetch"]["by_hand"]
        out.append(("data", " ".join(dict.fromkeys(page.values())) if isinstance(page, dict) else page, None, "a person downloads it, so a person looks"))
    elif method == "arcgis":
        for f in {f["url"].split("/query")[0]: f for f in reversed(prints)}.values():
            out.append(("data", f["url"].split("/query")[0] + "?f=json", "arcgis", f | {"more": f"{f['name'].split('.')[0]} of {f['area']}" if len(prints) > 1 else ""}))
        out += [("rows", counting(method, f["url"]), "count", f | {"more": f"{f['name'].split('.')[0]} of {f['area']}" if len(prints) > 1 else ""}) for f in prints if f.get("rows")]
    elif method == "socrata" and "/resource/" in (url := first["url"] or cfg["fetch"].get("url", "")):
        host, rest = url.split("/resource/")
        out.append(("data", f"{host}/api/views/{rest[:9]}.json", "socrata", first | {"more": more.replace("files", "areas")}))
    elif method == "ogcapi" and "/items" in first["url"]:
        out.append(("data", first["url"].split("/items")[0] + "?f=json", "collection", first))
    elif method in ("file", "held", "wfs") and any(counting(method, f["url"]) for f in prints):
        layers = {counting(method, f["url"]): f for f in reversed(prints) if counting(method, f["url"])}
        paths = {url: [f["path"] for f in prints if "path" in f and counting(method, f["url"]) == url] for url in layers}  # one layer can have come in several files
        out += [("rows", url, "count", f | {"paths": paths[url], "more": f"{f['name'].split('.')[0]} of {f['area']}" if len(layers) > 1 else ""}) for url, f in reversed(list(layers.items())[-SOME:])]
    elif method in ("file", "held"):  # of a held file the size on this disk is that of the columns we kept
        files = {f["url"]: f | ({"bytes": ""} if method == "held" else {}) for f in reversed(prints) if f["url"].startswith("http") and not (method == "held" and "?" in f["url"])}
        some = list(reversed(files.items()))[:SOME]
        more = f"{len(some)} of {len(files)} files were asked for" if len(files) > SOME else ""
        out += [("data", url, "head", f | {"more": more, "cookies": bool(cfg["fetch"].get("cookies"))}) for url, f in some] or [("data", first["url"], None, "made from files of another source, or from a live service without a date for the whole")]
    else:
        out.append(("data", first["url"].split("?")[0], None, "a live service without a date for the whole"))
    return out + [("licence", e["url"], "page", e | {"name": n}) for n, e in (cfg.get("licence_evidence") or {}).items() if e.get("url")]


def catalog_day(reply):
    """The newest day on which a catalog's own page says that a file or table was changed, "" if it names none."""
    days = [iso(int(v)) if v.isdigit() else v.decode() for v in re.findall(rb'"(?:last_modified|data_processed|rowsUpdatedAt)"\s*:\s*"?(\d{10}\b|\d{4}-\d\d-\d\d)', reply)]
    return max((d[:10] for d in days), default="")


def compare(how, known, reply):
    """(verdict, then, now) of one answer: the headers for `head`, else the bytes."""
    if how == "head":
        now = {"etag": reply.get("ETag") or "", "last_modified": reply.get("Last-Modified") or "", "bytes": reply.get("Content-Length") if reply.get("Content-Length") not in (None, "0") else ""}  # 0: a server that does not count it for HEAD
        for fields in (("etag",), ("last_modified", "bytes"), ("last_modified",), ("bytes",)):
            a, b = [str(known.get(f) or "") for f in fields], [now[f] for f in fields]
            if all(a) and all(b):
                if fields == ("etag",):  # the same file, whether or not it was packed on the way: W/"x--gzip--gzip" and "x--gzip"
                    a, b = [[re.sub(r'^W/|"|(--?gzip)+(?="?$)', "", x) for x in s] for s in (a, b)]
                same = all(x == y or (day(x) is not None and day(x) == day(y)) for x, y in zip(a, b))
                if fields == ("bytes",) and 0 < abs(int(a[0]) - int(b[0])) < 100:  # an archive that is packed anew for everyone who asks
                    return "cannot tell", a[0], b[0]
                return ("unchanged" if same else "changed"), " ".join(a), " ".join(b)
        return "cannot tell", "", " ".join(v for v in now.values() if v)
    if how == "links":
        before, after = [set(FILES.findall(b.decode("utf-8", "replace").replace("\\/", "/"))) for b in (known["path"].read_bytes(), reply)]
        return ("new files" if after - before else "same files" if after else "cannot tell"), f"{len(before)} files", " ".join([f"{len(after)} files", *sorted(after - before)[:5]])
    if how == "page":
        digest = hashlib.sha256(reply).hexdigest()
        if digest in (known.get("sha256"), known.get("saved_sha256")):
            return "unchanged", "", catalog_day(reply)
        if known.get("sha256"):
            return "WORDS GONE", "", "the file is another one than the one that was read"
        if reply.startswith(b"%PDF") and known.get("says"):  # its line ends fall where they like
            text = " ".join(look.text_of(reply).split())
            if any(s not in text for s in known["says"]) and not known.get("saved_sha256"):
                return "cannot tell", "", "a PDF in which a program does not find the words, and no copy to compare it with"
        else:
            text = reply.decode(known.get("encoding", "utf-8"), "replace")
        gone = [s for s in known.get("says") or [] if s not in text and s not in provenance.words(text)]
        return ("WORDS GONE" if gone else "same words" if known.get("says") else "cannot tell"), "", "; ".join(gone) or catalog_day(reply)
    if how == "count" and (found := re.search(rb'(?:numberMatched|numberOfFeatures)="?(\d+)', reply)):
        d = {"count": int(found[1])}
    else:
        d = json.loads(gzip.decompress(reply) if reply[:2] == b"\x1f\x8b" else reply)  # some send it packed, unasked
    if d.get("error"):
        return "gone", "", str(d["error"])[:200]
    if how == "count":
        ours = [rows_in(p) for p in known.get("paths") or [None]]
        a, b = known.get("rows") or (None if None in ours else sum(ours)), d.get("count")
        return ("cannot tell" if a is None or b is None else "same count" if int(a) == b else "changed"), "" if a is None else f"{a} rows", "" if b is None else f"{b} rows"
    edits = d.get("editingInfo") or {}
    edited = d.get("rowsUpdatedAt") if how == "socrata" else day(d.get("updated") or "") if how == "collection" else (edits.get("dataLastEditDate") or edits.get("lastEditDate") or 0) / 1000
    if how == "arcgis" and edited and known.get("edited"):  # the server's own word for both days
        return ("changed" if edited > known["edited"] / 1000 else "unchanged"), iso(known["edited"] / 1000), iso(edited)
    pulled = day(known["pulled_at"])
    if not edited or not pulled:
        return "cannot tell", known["pulled_at"], ""
    return ("changed" if edited > pulled else "unchanged"), known["pulled_at"], iso(edited)


def plan(cfgs, prints, raw, host=None):
    """[(source, about, address, how, known)], those of one host only if it is named."""
    out = []
    for c in cfgs:
        saved = provenance.raw_folder(c, raw.parent) / "licence/evidence.json"
        copies = {e["url"]: e["sha256"] for e in json.loads(saved.read_text())} if saved.exists() else {}
        asks = requests(c, prints.get(c["id"], []))
        asks += [("page", e["url"], "links", {"path": p, "more": f"since {e['saved_at'][:10]}"}) for e in (json.loads(saved.read_text()) if saved.exists() else []) if (p := saved.parent / e["file"]).suffix != ".pdf" and p.exists()
                 and FILES.search(p.read_bytes().decode("utf-8", "replace").replace("\\/", "/"))]
        for about, url, how, known in asks:
            if host is None or how and robots.split(url)[1] == host:
                out.append((c["id"], about, url, how, known | {"saved_sha256": copies.get(url)} if about == "licence" else known))
    return out


def learn(origin):
    """Reads the robots.txt of a host if what we know of it is too old. True if it was read now."""
    with look.memory(origin) as turn:
        note = look.about(turn.known, origin)
        if new := time.time() - note.get("at", 0) > look.holds(note) and time.time() > turn.known.get("rest_until", 0):
            look.rules_of(turn, origin)
    return new


def answer(url, head, cookies):
    """The reply. If the host sends us on to another one, the robots.txt of that one is read first and then it is asked, once."""
    try:
        return look.page(url, head=head, cookies=cookies)
    except SystemExit as e:
        on = re.search(r"sends us on to another host, which was not asked: (https?://\S+)", str(e))
        if not on:
            raise
        if head and re.search(r"[?&](X-\w+-)?Signature=", on[1], re.I):  # signed for one download: asking for the headers would be answered 403, which closes the address for everyone
            raise SystemExit(f"{robots.split(url)[1]} gives out signed addresses, which only a download may use: {url}") from None
    if learn(robots.split(on[1])[0]):
        time.sleep(STEP)
    return look.page(on[1], head=head, cookies=cookies)


def run(asks):
    """Asks, and yields a row for each. One request at a time, and one for an address that several sources share."""
    stopped, heard = {}, {}
    if any([learn(origin) for origin in dict.fromkeys(robots.split(u)[0] for _, _, u, how, _ in asks if how)]):
        time.sleep(STEP)
    for source, about, url, how, known in asks:
        row = {"source": source, "about": about, "verdict": "not asked", "then": "", "now": "", "note": "", "address": url, "checked_at": iso(time.time())}
        host = robots.split(url)[1]
        if how is None:
            yield row | {"note": known}
        elif host in stopped:
            yield row | {"note": stopped[host]}
        else:
            try:
                if (how == "head", url) not in heard:
                    heard[how == "head", url] = answer(url, how == "head", known.get("cookies", False))
                verdict, then, now = compare(how, known, heard[how == "head", url])
                yield row | {"verdict": verdict, "then": then, "now": now, "note": known.get("more") or known.get("name") or ""}
            except SystemExit as e:
                said = str(e)
                closed = "closes the address" in said or "stay away" in said or "closed, do not" in said
                if any(f"answered {n}" in said for n in (401, 403, 429)) and "closed, do not" not in said or "timed out" in said:  # an address that refused us on an earlier day was not asked now
                    stopped[host] = f"left alone: {said.split(': http')[0]}"
                yield row | {"verdict": "not asked" if closed else "no answer", "note": said.split("\n")[0][:300]}
            except ValueError as e:
                yield row | {"verdict": "cannot tell", "note": f"the reply could not be read: {e}"[:200]}


def merged(old, new):
    key = lambda r: (r["source"], r["about"], r["address"])
    return sorted(({key(r): r for r in old} | {key(r): r for r in new}).values(), key=key)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--host")
    p.add_argument("--source")
    p.add_argument("--only", type=pathlib.Path)
    p.add_argument("--data", action="store_true")
    p.add_argument("--out", type=pathlib.Path)
    p.add_argument("--plan", action="store_true")
    a = p.parse_args()
    raw = places.folder("RST_DATA") / "raw"
    folder = pathlib.Path(__file__).resolve().parent.parent / "pipelines"
    cfgs = [provenance.config(f) for f in sorted(folder.glob("*.yaml")) if not f.name.startswith(".") and a.source in (None, f.stem)]
    if a.only:
        listed = {r["source"] for r in csv.DictReader(a.only.open(newline="", encoding="utf-8"))}
        cfgs = [c for c in cfgs if c["id"] in listed]
    prints = collections.defaultdict(list)
    with open(FILE, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            prints[r["source"]].append(r)
    prints |= {c["id"]: here for c in cfgs if (here := held(provenance.raw_folder(c, raw.parent), c["id"]))}
    asks = [x for x in plan(cfgs, prints, raw, a.host) if not a.data or x[1] != "licence"]
    if a.plan:
        hosts = collections.Counter(robots.split(url)[1] for how, url in {(x[3], x[2]) for x in asks if x[3]})
        print("\n".join(f"{n:4} {h}" for h, n in hosts.most_common()))
        print(f"{sum(hosts.values())} requests to {len(hosts)} hosts about {len({x[0] for x in asks})} sources; {sum(x[3] is None for x in asks)} not asked")
        sys.exit()
    rows = []
    try:
        for row in run(asks):
            rows.append(row)
            print("  ".join(str(row[c]) for c in ("source", "about", "verdict", "then", "now", "note") if row[c]), flush=True)
    finally:  # what was asked is not asked again because a later answer failed
        if a.out:
            old = list(csv.DictReader(a.out.open(newline="", encoding="utf-8"))) if a.out.exists() else []
            with a.out.open("w", newline="", encoding="utf-8") as fh:
                w = csv.DictWriter(fh, COLUMNS, lineterminator="\n")
                w.writeheader(), w.writerows(merged(old, rows))
