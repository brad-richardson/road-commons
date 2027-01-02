"""Writes the list that the weekly check in the public repo asks from (road-commons/checks/sources.json): for every source of a published edition the addresses, the phrases of its license pages and the day of the copy that is in the edition.

index.csv is latest/index.csv of the download site (its address: rst/hosting.yaml).
uv run python website/checklist.py index.csv ~/dev/road-commons/checks/sources.json

Left out, so that the public table says "Not checked automatically": files that a person downloads, hosts that turned our programs away or are in areas/blocked_here.csv, addresses that carry a key or a signature, and files whose name carries the day they were made: the publisher renames them, so the old name says nothing.
Asks nobody."""
import datetime as dt, json, pathlib, re, sys, time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from rst import fresh, hosts, look, places, public_names, robots, source_check as check  # noqa: E402

SECRET = re.compile(r"[?&;](?:[a-z_-]*token|[a-z_-]*key|sig|signature|secret|password|pwd|user(?:name)?|auth)=|://[^/]*@", re.I)
KINDS = {"head", "arcgis", "socrata", "collection", "count"}


def dated(url, copy):
    """True if the name of the file has the day of our copy in it, or one close to it."""
    day = dt.date.fromisoformat(copy)
    return any((day - dt.timedelta(n)).strftime(f) in url for n in range(-1, 4) for f in ("%Y-%m-%d", "%Y%m%d", "%Y_%m_%d"))


def turned_away(host):
    """True if the notes of this computer say that the host is closed for now, or refused an address."""
    with look.memory(f"https://{host}") as turn:
        return time.time() < turn.known.get("rest_until", 0) or bool(turn.known.get("refused"))


def entries(asks, copies, records, closed):
    out = {}
    for source, about, url, how, known in asks:
        e = out.setdefault(source, {"source": source, "publisher": records[source]["publisher"], "place": records[source]["region"], "our_copy": copies[source], "data": [], "license": [], "out": 0})
        if about == "page":
            continue
        if not how or closed(robots.split(url)[1]) or SECRET.search(url) or about == "data" and dated(url, copies[source]):
            e["out" if about != "licence" else "license_out"] = 1
        elif about == "licence":
            if known.get("says") and not known.get("sha256") and not url.lower().split("?")[0].endswith(".pdf"):  # with a sha256 it is a file, such as a PDF behind an address without .pdf: no phrase can be found in it
                e["license"].append({"url": url, "words": known["says"], **({"encoding": known["encoding"]} if known.get("encoding") else {})})
        elif how in KINDS and {"kind": how, "url": url} not in e["data"]:
            e["data"].append({"kind": how, "url": url})
    for e in out.values():  # a source with one closed address is not half checked
        if e.pop("out"):
            e["data"] = []
        if e.pop("license_out", 0):
            e["license"] = []
    return sorted(out.values(), key=lambda e: e["source"])


if __name__ == "__main__":
    copies = {}
    with open(sys.argv[1], newline="", encoding="utf-8-sig") as f:
        for r in public_names.rows(f):
            copies[r["id"]] = min(copies.get(r["id"]) or "9", r["last_pulled"])
    chosen = sorted(copies)
    cfgs = {s: check.config(s) for s in chosen}
    asks, _ = check.plan(list(cfgs.values()), places.folder("RST_DATA") / "raw")
    blocked, seen = check.blocked(), {}
    rows = entries(asks, copies, check.records(chosen), lambda h: seen.setdefault(h, hosts.plain(h) in blocked or turned_away(h)))
    pathlib.Path(sys.argv[2]).expanduser().write_text(json.dumps(rows, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(rows)} sources, {sum(bool(e['data']) for e in rows)} with data to ask for, {sum(bool(e['license']) for e in rows)} with license words; turned away or blocked: {sum(seen.values())} of {len(seen)} hosts")
