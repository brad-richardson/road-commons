"""Brings the work of one computer to another, and finds out if both changed the same file.

    python -m rst.handover list <data> <list.csv> [--parts out,raw]                     every file of raw/ and out/ with its size and SHA-256
    python -m rst.handover compare <start.csv> <here.csv> <there.csv> [--take take.txt]     what became of each file on both sides

`start` is the list from the day on which the work moved, `there` that of the place that counted since (rst/writer.yaml), `here` the place that shall count next. A file that changed only there is to be taken; its
name goes into take.txt, for `rsync --files-from`. One that changed here is named, because nobody should have written here, and one that changed on both sides is a conflict: exit code 1, and nothing is to be copied before a
person has looked. After the copying list `here` again: compare then says that all are the same. Reads only, but for the list. The editions out/release* are not in it: they never change, and have lists of their own."""
import argparse, collections, concurrent.futures as cf, csv, os, pathlib, sys

from . import safely


def listed(data, parts=("out", "raw")):
    """[(path below data, bytes, SHA-256)]"""
    files = []
    for part in parts:
        for at, folders, names in os.walk(data / part, followlinks=True):
            folders[:] = sorted(d for d in folders if not d.startswith(".") and not (part == "out" and pathlib.Path(at) == data / part and d.startswith("release")))
            files += [pathlib.Path(at) / n for n in names if not n.startswith("._") and not n.endswith(".part")]
    if not files:
        raise SystemExit(f"no files in {' or '.join(str(data / p) for p in parts)}")
    with cf.ThreadPoolExecutor(min(4, int(os.environ.get("RST_THREADS", 3)))) as pool:
        return sorted((f.relative_to(data).as_posix(), f.stat().st_size, digest) for f, digest in zip(files, pool.map(safely.sha256, files)))


def read(path):
    with open(path, newline="", encoding="utf-8") as fh:
        return {r["path"]: r["sha256"] for r in csv.DictReader(fh)}


def compare(start, here, there):
    """{path: what became of it}, without the files that are the same on both sides"""
    out = {}
    for p in sorted(start.keys() | here.keys() | there.keys()):
        s, h, t = start.get(p), here.get(p), there.get(p)
        if h != t:
            out[p] = "CONFLICT" if h != s and t != s else "changed here" if h != s else "take" if t else "gone there"
    return out


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    steps = p.add_subparsers(dest="step", required=True)
    a = steps.add_parser("list")
    a.add_argument("data", type=pathlib.Path), a.add_argument("list", type=pathlib.Path), a.add_argument("--parts", default="out,raw")
    a = steps.add_parser("compare")
    for n in ("start", "here", "there"):
        a.add_argument(n, type=pathlib.Path)
    a.add_argument("--take", type=pathlib.Path)
    a = p.parse_args(argv)
    if a.step == "list":
        rows = listed(a.data, a.parts.split(","))
        safely.data(a.list, ("path,bytes,sha256\n" + "".join(f'"{n.replace(chr(34), chr(34) * 2)}",{b},{h}\n' for n, b, h in rows)).encode())
        return print(f"{a.list}: {len(rows):,} files, {sum(b for _, b, _ in rows) / 1e9:.2f} GB")
    found = compare(*(read(f) for f in (a.start, a.here, a.there)))
    count = collections.Counter(found.values())
    print(", ".join(f"{n:,} {k}" for k, n in sorted(count.items())) or "all files are the same on both sides")
    for path, what in found.items():
        if what != "take":
            print(f"{what}: {path}")
    if count["CONFLICT"] or count["changed here"]:
        sys.exit("nothing is to be copied before a person has looked at these")
    if a.take:
        safely.data(a.take, "".join(f"{p}\n" for p, what in found.items() if what == "take").encode())


if __name__ == "__main__":
    main()
