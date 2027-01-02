"""python3 rst/publish_r2.py <folder> --edition 2026-12             looks everything over and lists it; sends nothing
python3 rst/publish_r2.py <folder> --edition 2026-12 --upload    puts it in the bucket, and then does --verify
python3 rst/publish_r2.py <folder> --edition 2026-12 --verify    compares what the public address gives with the files here

Stands alone with bucket.py beside it: Python 3.12, `aws` and the storage key (see there), no packages. <folder> is what `rst.release build` made, copied whole: <edition>/, latest/,
<edition>.files.csv (every file with size and SHA-256, and for each table the day on which every column of it was decoded, written by `rst.release check` only when nothing failed), <edition>.approved.csv (source, take: what may go out)
and the <edition>.uploaded.csv of all editions. --limit 5 sends only the first five files, as a trial, and leaves the index and latest/ for the real run.

- An edition never changes. Nothing is ever deleted here, not even the files on the list withdrawn.csv (a person does that, see README.md). It stops if the bucket has a file under a name of this edition that this tool did not send, or if the file here is no
  longer the one that was sent. A change needs a new edition.
- What was sent stands in <folder>/<edition>.uploaded.csv; keep it. After a stop the same command goes on from there. Files whose sending was cut short are sent again.
- A file that an older edition in the bucket has byte for byte is copied from there, inside the bucket, and not sent. The lists of what was sent say which ones; without them all is sent.
- The tables go first, then the index of the edition, and latest/ last, each only after size and checksum of all before were compared, so that no index ever names a file that is not there.
- It stops if the bucket would hold more than bucket.FULL."""
import argparse, json, pathlib, re, sys, urllib.parse

if __package__:
    from . import bucket
else:  # started as a file, on a computer without the packages of the project
    import bucket


def plan(folder, edition, approved):
    """[tables and papers, the index of the edition, latest/], each a list of {key, path, bytes, sha256, type, cache}, in the order of sending; SystemExit if anything is not as it has to be."""
    home, latest, checked = folder / edition, folder / "latest", folder / f"{edition}.files.csv"
    def stop(why):
        raise SystemExit(f"not ready: {why}")
    if not (home / "index.csv").exists():
        stop(f"{home} is no release")
    if not checked.exists():
        stop(f"{checked.name} is missing: `rst.release check` writes it when nothing failed")
    index = bucket.read(home / "index.csv")
    yes = {r["source"] for r in bucket.read(approved) if r["take"] == "yes"}
    if extra := {r["dataset"] for r in index} - yes:
        stop(f"not approved: {', '.join(sorted(extra))}")
    if missing := yes - {r["dataset"] for r in index}:
        print(f"approved, but not in this edition: {', '.join(sorted(missing))}")
    if json.loads((latest / "latest.json").read_text())["release"] != edition:
        stop("latest/ belongs to another edition")
    known = {r["path"]: r["sha256"] for r in index}
    off = {r["path"] for d in (home, latest) if (d / "withdrawn.csv").exists() for r in bucket.read(d / "withdrawn.csv")}
    if back := sorted(off & (known.keys() | {p.relative_to(folder).as_posix() for p in home.rglob("*.parquet")})):
        stop(f"withdrawn, and here again: {', '.join(back)}")
    files = [{"key": p.relative_to(folder).as_posix(), "path": p} for d in (home, latest) for p in d.rglob("*") if p.is_file() and not p.name.startswith("._")]
    for f in files:
        name = f["path"].name
        f |= {"bytes": f["path"].stat().st_size, "sha256": bucket.sha256(f["path"]), "type": bucket.TYPES.get(name.rpartition(".")[2].lower(), "application/octet-stream"),
              "cache": bucket.SHORT if f["key"].startswith("latest/") else bucket.FOREVER}
        if not re.fullmatch(r"[A-Za-z0-9._/-]+", f["key"]):
            stop(f"a name that needs care in an address: {f['key']}")
        if f["bytes"] > bucket.LARGEST:
            stop(f"{f['key']} has {f['bytes'] / 1e6:.0f} MB, more than {bucket.LARGEST // 10**6}")
        if known.get(f["key"], f["sha256"]) != f["sha256"]:
            stop(f"{f['key']} is not the file of the index")
    seen, here = {r["key"]: r["sha256"] for r in bucket.read(checked)}, {f["key"]: f["sha256"] for f in files}
    if differ := sorted(k for k in seen.keys() | here.keys() if seen.get(k) != here.get(k)):
        stop(f"{len(differ)} files are not as they were checked, such as {', '.join(differ[:3])}")
    if edition > bucket.LAST_PARTIAL and (away := sorted(p for p in known if not p.startswith(f"{edition}/"))):
        stop(f"{len(away)} tables of the index stand in the folder of another edition, such as {away[0]}")
    if lost := {p for p in known if p.startswith(f"{edition}/")} - {f["key"] for f in files}:
        stop(f"missing: {', '.join(sorted(lost))}")
    decoded = {r["key"]: r.get("decoded_in_full") or "" for r in bucket.read(checked)}
    if undecoded := sorted(k for k in here if k.endswith(".parquet") and not re.fullmatch(r"\d{4}-\d\d-\d\d", decoded[k])):
        stop(f"{checked.name} does not say of {len(undecoded)} tables that they were decoded in full, such as {', '.join(undecoded[:3])}: run `rst.release check` of today's code on this folder")
    turn = lambda f: 2 if f["key"].startswith("latest/") else f["key"] in (f"{edition}/index.csv", f"{edition}/index.parquet")
    return [sorted((f for f in files if turn(f) == n), key=lambda f: (not f["key"].endswith(".parquet"), f["key"])) for n in range(3)]


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("folder", type=pathlib.Path)
    a.add_argument("--edition", required=True)
    a.add_argument("--approved", type=pathlib.Path, help="another list than <edition>.approved.csv")
    a.add_argument("--limit", type=int, help="send only so many files, and compare only what was sent")
    a.add_argument("--keys", type=pathlib.Path, default=bucket.KEYS)
    what = a.add_mutually_exclusive_group()
    what.add_argument("--upload", action="store_true", help="put the files in the bucket and compare them afterwards")
    what.add_argument("--verify", action="store_true", help="only compare")
    a = a.parse_args(argv)
    turns = plan(a.folder, a.edition, a.approved or a.folder / f"{a.edition}.approved.csv")
    files, index = [f for t in turns for f in t], bucket.read(a.folder / a.edition / "index.csv")
    base = index[0]["url"].removesuffix("/" + urllib.parse.quote(index[0]["path"]))
    if not (a.upload or a.verify):
        there = {r["sha256"] for k, r in bucket.all_sent(a.folder).items() if r["state"] == "sent" and not k.startswith((f"{a.edition}/", "latest/"))}
        for f in files:
            print(f"{f['bytes']:>12,}  {'copy' if f['sha256'] in there else 'send'}  {f['type'].partition(';')[0]:32} {f['key']}")
        print(f"{len(files)} files, {sum(f['bytes'] for f in files):,} bytes ({len(index)} tables of {len({r['dataset'] for r in index})} sources), the largest {max(f['bytes'] for f in files) / 1e6:.0f} MB; "
              f"{sum(f['bytes'] for f in files if f['sha256'] not in there) / 1e9:.2f} GB to send, the rest by a copy inside the bucket; {bucket.total(a.folder, files) / 1e9:.2f} GB in the bucket afterwards by the lists here, which still count what was deleted. "
              f"Bucket {bucket.BUCKET}, public address {base}\nNOTHING WAS SENT. To send: the same with --upload")
        return
    if a.upload:
        bucket.upload(turns, a.folder, a.edition, base, a.keys, a.limit)
    if a.limit is not None:
        there = {k for k, r in bucket.sent(a.folder, a.edition).items() if r["state"] == "sent"}
        files = [f for f in files if f["key"] in there]
    if not bucket.verify(files, a.folder, a.edition, base):
        sys.exit(1)


if __name__ == "__main__":
    main()
