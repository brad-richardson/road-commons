"""python3 rst/publish_combined.py <folder> --edition 2026-12-25.0 --lists <release>             looks the combined tables over and lists them; sends nothing
python3 rst/publish_combined.py <folder> --edition 2026-12-25.0 --lists <release> --upload    puts them in the bucket beside the edition, and then does --verify
python3 rst/publish_combined.py <folder> --edition 2026-12-25.0 --lists <release> --verify    reads every file whole from the public address and compares it with the list

<folder> is what `handback/combined-run.sh` made: combined.json and type=<...>/00.parquet and so on. It is written there only after every row was compared with the edition. <release> is the folder of the editions with their <edition>.uploaded.csv.
Stands alone with bucket.py beside it, which sends: `aws` and the storage key.

- A file that is there already is never sent over: a change needs a new edition. After a stop the same command goes on from there, by the list <release>/<edition>.combined.uploaded.csv.
- The tables go first and combined.json last, when size and checksum of the others were compared, so that the list never names a file that is not there."""
import argparse, json, pathlib, re, sys

if __package__:
    from . import bucket
else:  # started as a file, on a computer without the packages of the project
    import bucket

LARGEST = 1_000_000_000  # more than bucket.LARGEST: the network in front keeps no copy of a file above 512 MB, and readers ask for parts of these


def plan(folder, edition):
    """(public address, [the tables, combined.json], each a list of {key, path, bytes, sha256, type, cache}); SystemExit if the folder is not what its list says."""
    def stop(why):
        raise SystemExit(f"not ready: {why}")
    list_ = folder / "combined.json"
    if not list_.exists():
        stop(f"{list_} is missing: combined-run.sh writes it when every row was compared")
    told = json.loads(list_.read_text(encoding="utf-8"))
    if told["release"] != edition:
        stop(f"these are the tables of {told['release']}")
    if any(t.get("share_alike") for t in told["tables"]):  # combined.py takes none; its lists up to 2026-12-25.0 say it for each
        stop("there are share-alike sources in it, and Road Commons does not republish those (DECISIONS.md, 3)")
    files, base = [], told["columns"].removesuffix(f"/{edition}/FIELDS.md")
    for f in (f for t in told["tables"] for f in t["files"]):
        path = folder / f["path"]
        if not re.fullmatch(r"type=[a-z_]+/\d\d\.parquet", f["path"]) or f["url"] != f"{base}/{edition}/{f['path']}":
            stop(f"an address that is not expected: {f['url']}")
        if not path.is_file() or path.stat().st_size != f["bytes"] or bucket.sha256(path) != f["sha256"]:
            stop(f"{f['path']} is not the file of the list")
        if f["bytes"] > LARGEST:
            stop(f"{f['path']} has more than {LARGEST // 10**6} MB")
        files.append({"key": f"{edition}/{f['path']}", "path": path, "bytes": f["bytes"], "sha256": f["sha256"], "type": bucket.TYPES["parquet"], "cache": bucket.FOREVER})
    if extra := {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()} - {f["key"].removeprefix(f"{edition}/") for f in files} - {"combined.json"}:
        stop(f"not on the list: {', '.join(sorted(extra))}")
    return base, [files, [{"key": f"{edition}/combined.json", "path": list_, "bytes": list_.stat().st_size, "sha256": bucket.sha256(list_), "type": bucket.TYPES["json"], "cache": bucket.SHORT}]]


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("folder", type=pathlib.Path); a.add_argument("--edition", required=True)
    a.add_argument("--lists", type=pathlib.Path, required=True, help="the folder with <edition>.uploaded.csv")
    a.add_argument("--keys", type=pathlib.Path, default=bucket.KEYS)
    a.add_argument("--upload", action="store_true"); a.add_argument("--verify", action="store_true")
    a = a.parse_args(argv); (base, turns), name = plan(a.folder, a.edition), f"{a.edition}.combined"
    if not bucket.sent(a.lists, a.edition):
        raise SystemExit(f"{a.lists} has no list of what was sent of the edition {a.edition}")
    files = [f for t in turns for f in t]
    for f in files: print(f"{f['bytes'] / 1e6:8.1f} MB  {f['key']}")
    print(f"{sum(f['bytes'] for f in files) / 1e9:.1f} GB, for {base}")
    if not (a.upload or a.verify): print("NOTHING WAS SENT")
    if a.upload: bucket.upload(turns, a.lists, name, base, a.keys)
    if (a.upload or a.verify) and not bucket.verify(files, a.lists, name, base, sample=len(files)): sys.exit(1)


if __name__ == "__main__":
    main()
