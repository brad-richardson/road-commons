"""python -m rst.fingerprints          writes rst/fingerprints.csv: what every download looked like, so that a later run can say what changed

One row per file, or per layer that was read in pages, from the state.json beside the raw data; nothing is fetched or read again. `sha256` is the file's, or for pages
that of the lines '<sha256>  <name>'. Internal: not in a release. compare() says `unchanged`, `changed`, `new` or `gone` of a later table against this one. Pages of a live service can
come out changed although no road did, for example after a new order of the rows; the reverse does not happen."""
import csv, hashlib, json, pathlib, re

from . import places

FILE = pathlib.Path(__file__).with_name("fingerprints.csv")
COLUMNS = ("source", "area", "name", "files", "bytes", "sha256", "last_modified", "etag", "pulled_at", "url")


def of_state(source, area, s):
    """The rows of one state.json."""
    if "files" not in s:  # Socrata's pages, whose common hash the metadata step worked out
        return [{"source": source, "area": area, "name": "pages", "files": s["pages"], "bytes": s["bytes"], "sha256": s.get("sha256", ""), "last_modified": s.get("source_modified") or "", "etag": "",
                 "pulled_at": s.get("retrieved_at") or "", "url": s.get("url") or ""}]
    groups = {}
    for name, f in s["files"].items():
        groups.setdefault(re.sub(r"\.\d{5}(?=\.)", "", name), []).append((name, f))
    out = []
    for name, files in groups.items():
        lines, first = "".join(f"{f['sha256']}  {n}\n" for n, f in sorted(files, key=lambda x: x[0])), files[0][1]
        out.append({"source": source, "area": area, "name": name, "files": len(files), "bytes": sum(f["bytes"] for _, f in files),
                    "sha256": first["sha256"] if len(files) == 1 else hashlib.sha256(lines.encode()).hexdigest(), "last_modified": first.get("modified") or "", "etag": first.get("etag") or "",
                    "pulled_at": first.get("retrieved_at") or s.get("retrieved_at") or "", "url": first["url"]})
    return out


def collect(raw):
    return [row for p in sorted(raw.glob("*/*/state.json")) if not p.parent.name.startswith(".") for row in of_state(p.parts[-3], p.parts[-2], json.loads(p.read_text()))]


def compare(old, new):
    """{(source, area, name): unchanged, changed, new or gone}. By hash; where the later table has none, because only the headers were asked for, by ETag, else date and size."""
    key = lambda r: (r["source"], r["area"], r["name"])
    old, new = {key(r): r for r in old}, {key(r): r for r in new}
    def same(a, b):
        for fields in (("sha256",), ("etag",), ("last_modified", "bytes")):
            if all(a[f] not in ("", None) and b[f] not in ("", None) for f in fields):
                return all(str(a[f]) == str(b[f]) for f in fields)
        return False
    return {k: "gone" if k not in new else "new" if k not in old else "unchanged" if same(old[k], new[k]) else "changed" for k in sorted(old.keys() | new.keys())}


if __name__ == "__main__":
    rows = collect(places.folder("RST_DATA") / "raw")
    with open(FILE, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, COLUMNS, lineterminator="\n")
        w.writeheader(), w.writerows(rows)
    print(f"{FILE.name}: {len(rows)} rows, {len({r['source'] for r in rows})} sources, {sum(int(r['files']) for r in rows)} files; {sum(not r['sha256'] for r in rows)} without a hash, "
          f"{sum(bool(r['last_modified']) for r in rows)} with a date from the server, {sum(bool(r['etag']) for r in rows)} with an ETag")
