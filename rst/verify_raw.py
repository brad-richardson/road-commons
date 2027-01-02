"""uv run python -m rst verify-raw [source] [--areas US-RI] [--out list.csv]

Reads every downloaded file from the disk again, past what the system holds in memory, and compares it with the SHA-256 that `fetch` wrote down while the bytes came in. Fetches nothing and changes nothing.
Until 2026-12-23 `fetch` worked out the hash of a whole-file download from the file it had just written, most likely from memory; those hashes still say what was meant, unless the disk gave back other bytes
at that moment already. Exit code 1 if a file is damaged or missing.

- `damaged`: other bytes. `missing`: written down, but not there.
- `no hash`: written down without one: some old fetches in pages, whose hash was made at the first conversion or not at all, and tables of the project road-attributes of which a part was taken. A table is then decoded in full
  instead, a .gz or .zip read to its end by its own checksum.
- `not written down`: a file that no state.json names. Only counted."""
import collections, concurrent.futures as cf, csv, hashlib, json, os, time

from . import safely
from .fetch import opens

NOT_DATA = {"state.json", "robots.json", "evidence.json", "readings.jsonl"}


def expected(folder):
    """[(name, SHA-256 or None)] of one area's folder, from its state.json, and the hash of all pages together or None."""
    path = folder / "state.json"
    s = json.loads(path.read_text())
    if tables := (s.get("read_by") or {}).get("tables"):  # copied from road-attributes; `files` are then that project's own downloads
        return [(n, t.get("sha256_here") or (None, t["sha256"])) for n, t in tables.items()], None
    if "files" in s:
        return [(n, f.get("sha256")) for n, f in s["files"].items()], None
    names = [f"p{i:05}.csv.gz" for i in range(1, s["pages"] + 1)]
    each = s.get("page_sha256") or []
    return [(n, h) for n, h in zip(names, each if len(each) == len(names) else [None] * len(names))], None if len(each) == len(names) else s.get("sha256")


def look(path, want, sha256=safely.sha256):
    """(result, SHA-256 of what the disk gives)"""
    if not path.exists():
        return "missing", ""
    got = sha256(path)
    part = isinstance(want, tuple)  # the hash of the table that this is a copy of, or a part of
    if got == (want[1] if part else want):
        return "ok", got
    if want and not part:
        return "damaged", got
    try:
        if path.suffix == ".parquet":
            from .convert import connect
            if error := safely.read_in_full(connect(), path)["error"]:
                return f"damaged: {error}", got
            return "no hash; decoded in full", got
        return f"no hash; {opens(path) or 'not looked into'}", got
    except OSError as e:
        return f"damaged: {e}", got


def folder_of(folder, sha256=safely.sha256):
    """[(name, result, bytes, SHA-256)]. sha256: what reads a file, for raw_versions.py, which has read them already."""
    if (folder / "evidence.json").exists():
        want, whole = [(e["file"], e["sha256"]) for e in json.loads((folder / "evidence.json").read_text())], None
        if (folder / "readings.jsonl").exists():  # older copies too
            want = list(dict.fromkeys(want + [(r["file"], r["sha256"]) for r in map(json.loads, (folder / "readings.jsonl").read_text(encoding="utf-8").splitlines()) if r.get("file")]))
    elif (folder / "state.json").exists():
        want, whole = expected(folder)
    else:
        want, whole = [], None
    rows = [(n, *look(folder / n, h, sha256)) for n, h in want]
    if whole and all(r != "missing" for _, r, _ in rows):  # one hash for all pages
        good = hashlib.sha256("".join(f"{h}  {n}\n" for n, _, h in rows).encode()).hexdigest() == whole
        rows = [(n, "ok, by the hash of all pages" if good else "damaged: the hash of all pages differs", h) for n, _, h in rows]
    rows = [(n, r, (folder / n).stat().st_size if (folder / n).exists() else 0, h) for n, r, h in rows]
    known = NOT_DATA | {n for n, *_ in rows}
    return rows + [(p.name, "not written down", p.stat().st_size, "") for p in sorted(folder.iterdir()) if p.is_file() and p.name not in known and not p.name.startswith(".")]


def verify(raw, source=None, areas=None, out=None):
    """Prints what is wrong; returns whether nothing is. raw: the folder of all sources."""
    folders = [d for s in sorted(raw.iterdir()) if s.is_dir() and not s.name.startswith(".") and source in (None, s.name)
               for d in sorted(s.iterdir()) if d.is_dir() and not d.name.startswith(".") and (not areas or d.name in areas)]
    if not folders:
        raise SystemExit(f"nothing at {raw / (source or '')}")
    t0, count, size, rows = time.time(), collections.Counter(), 0, []
    with cf.ThreadPoolExecutor(min(4, int(os.environ.get("RST_THREADS", 3)))) as pool:
        for folder, found in zip(folders, pool.map(folder_of, folders)):
            for name, result, n, digest in found:
                size += n if result != "not written down" else 0
                count[result.partition(":")[0].partition(";")[0].partition(",")[0]] += 1
                rows.append((folder.parent.name, folder.name, name, n, digest, result))
                if result.startswith(("damaged", "missing")):
                    print(f"{result.upper()}  {folder / name}", flush=True)
    if out:
        with open(out, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(("source", "area", "name", "bytes", "sha256", "result"))
            w.writerows(rows)
    seconds = max(time.time() - t0, 1e-9)
    print(f"{len({f.parent for f in folders})} sources, {', '.join(f'{n:,} {k}' for k, n in sorted(count.items())) or 'no files'}; {size / 1e9:.2f} GB read in {seconds:.0f} s, {size / 1e6 / seconds:.0f} MB/s"
          + (f"; {len(safely.CACHED)} files came partly from memory" if safely.CACHED else ""))
    return not (count["damaged"] or count["missing"])
