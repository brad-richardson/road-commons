"""What the rules of DECISIONS.md, 4, would delete from the public bucket, and why each edition stays or goes. Only a list: there is no code that deletes.

python3 rst/bucket.py > listing.csv                                                       what is in the bucket (reads with the storage key)
python3 rst/old_editions.py listing.csv --editions <release> --site <docs> --lists <folder> [--today 2027-02-01] [--out would-go.csv]

<release>: the folder of the editions, with <edition>/index.csv of every edition that stays. <docs>: the folder docs/ of the public repo, as it is online. <folder>: every map/streets-*.json of the bucket, as it is there. --out: every file that would go, with its reason. Stands alone: Python 3.12, no packages.

**An edition** is online since the day on which its index.csv came into the bucket, which goes there last. It stays
- whole, for 30 days, and as long as it is one of the newest two;
- after that, if it is the last one of its month, for a year, without its combined tables: with the tables of each source and row_changes.parquet;
- after that with its small records only, for good: every file but the tables. index.parquet is a record too.
**Files of older editions that an edition which stays names** (all up to 2026-12-25.0 point to older folders) stay as long as that one does, with the papers beside them. So does what the site online links to.
**Map tiles** stay as long as the site online draws them, for 30 days, and as long as they are among the newest two: then the site of the edition before can be brought back.
The squares are one file. Single roads and the ground are many files that a list names (map/streets-*.json); the site names the list only. The rule holds for the list, and its files stay as long as it does.
A list of the bucket that was not given stops the program: nobody could say which files it names.
**A withdrawn file** goes at once, whatever else holds, and so does every copy of it in another edition.
What this program does not know, such as a folder without an index.csv (an upload that was cut off), is named and stays."""
import argparse, collections, csv, datetime, pathlib, re, sys

NEWEST, DAYS = 2, 30
TEXTS = (".html", ".js", ".csv", ".json", ".md", ".css", ".txt")


def read(path):
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def a_year_after(day):
    return day.replace(year=day.year + 1) if (day.month, day.day) != (2, 29) else datetime.date(day.year + 1, 3, 1)


def judged(since, today):
    """{edition: ("whole", "tables" or "records", why)}. since: {edition: the day since when it is online}"""
    names, last, out = sorted(since), {n[:7]: n for n in sorted(since)}, {}
    for n in names:
        age, until = (today - since[n]).days, a_year_after(since[n])
        month = [f"the last one of {n[:7]}, for a year, until {until}"] * (last[n[:7]] == n and today <= until)
        whole = ["one of the newest two"] * (n in names[-NEWEST:]) + [f"{age} days online, up to {DAYS}"] * (age <= DAYS)
        out[n] = ("whole", "; ".join(whole + month)) if whole else ("tables", month[0]) if month else ("records", f"{age} days online, two newer ones, " + (f"its year as the last one of {n[:7]} is over" if last[n[:7]] == n else f"and {last[n[:7]]} is the last one of its month"))
    return out


def on_the_site(docs):
    """Every key of the bucket that the site names, as text: the part of an address after the host."""
    texts = [p.read_text(encoding="utf-8", errors="replace") for p in sorted(docs.rglob("*")) if p.is_file() and p.suffix in TEXTS]
    found = {k for t in texts for k in re.findall(r"(?<![\w.-])((?:map|\d{4}-\d\d[\w.-]*)/[\w./=-]*\w)", t)}
    if not any(k.startswith("map/") for k in found):
        raise SystemExit(f"{docs} names no map tiles, so it is not the site. No list")
    return found


def folder(key):
    return key.rpartition("/")[0]


def lists_in(folder):
    """{key of a list of road tiles: the keys of the files it names}, of every streets-*.json in the folder."""
    import json
    out = {}
    for p in sorted(folder.glob("streets-*.json")):
        told = json.loads(p.read_text(encoding="utf-8"))
        out[f"map/{p.name}"] = {f"map/{f['name']}" for f in (*told["files"], *told.get("ground", {}).get("files", []))}
    return out


def would_go(there, indexes, off, site, today, lists=None):
    """({edition: (state, why)}, {key: why it would go}, {edition: {editions, or "the site online", that need files of it}}, [keys that nobody knows]).
    there: {key: (bytes, day)} of the bucket; indexes: {edition: rows of its index.csv}, of every edition that stays; off: paths that are withdrawn; site: what on_the_site() gives;
    lists: what lists_in() gives."""
    lists = lists or {}
    since = {k.partition("/")[0]: day for k, (_, day) in there.items() if re.fullmatch(r"\d{4}-\d\d[\w.-]*/index\.csv", k)}
    states = judged(since, today)
    if lost := [n for n, (state, _) in states.items() if state != "records" and n not in indexes]:
        raise SystemExit(f"the index of {', '.join(lost)} is not here, so nobody can say which files it names. No list")
    needed = collections.defaultdict(set)  # {folder of a table: who names it}
    for n, (state, _) in states.items():
        for r in indexes[n] if state != "records" else ():
            needed[folder(r["path"])].add(n)
    for k in site:
        needed[folder(k) if k.endswith(".parquet") else k].add("the site online")
    bytes_off = {r["sha256"] for rows in indexes.values() for r in rows if r["path"] in off}
    off = off | {r["path"] for rows in indexes.values() for r in rows if r["sha256"] in bytes_off}
    tiles = sorted((k for k in there if re.fullmatch(r"map/coverage-[^/]+\.pmtiles", k)), key=lambda k: (there[k][1], k))
    named = sorted((k for k in there if re.fullmatch(r"map/streets-[^/]+\.json", k)), key=lambda k: (there[k][1], k))
    if lost := [k for k in named if k not in lists]:
        raise SystemExit(f"{', '.join(lost)} is in the bucket and not here, so nobody can say which road tiles it names. No list")
    old = {k for k in named if k not in site and k not in named[-NEWEST:] and (today - there[k][1]).days > DAYS}
    held = {f for k in named if k not in old for f in lists[k]}  # the files of the lists that stay
    go, others, unknown = {}, collections.defaultdict(set), []
    for k, (_, day) in there.items():
        top = k.partition("/")[0]
        if k in off:
            go[k] = "withdrawn: at once"
        elif k in tiles:
            if k not in site and k not in tiles[-NEWEST:] and (today - day).days > DAYS:
                go[k] = f"map tiles, {(today - day).days} days old, two newer ones, not on the site"
        elif k in old:
            go[k] = f"a list of road tiles, {(today - day).days} days old, two newer ones, not on the site"
        elif k in named:
            continue
        elif re.fullmatch(r"map/[^/]+\.pmtiles", k):
            if k not in held and k not in site and (today - day).days > DAYS:
                go[k] = f"road tiles, {(today - day).days} days old, in no list that stays"
        elif top in states:
            state, why = states[top]
            if state == "whole" or not k.endswith(".parquet") or k == f"{top}/index.parquet" or state == "tables" and "/type=" not in k:
                continue
            if who := (needed[folder(k)] | needed[k]) - {top}:
                others[top] |= who
            else:
                go[k] = why if state == "records" else f"a combined table, {(today - since[top]).days} days online"
        elif top != "latest":
            unknown.append(k)
    return states, go, others, unknown


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("listing", type=pathlib.Path)
    a.add_argument("--editions", type=pathlib.Path, required=True), a.add_argument("--site", type=pathlib.Path, required=True), a.add_argument("--lists", type=pathlib.Path)
    a.add_argument("--today", type=datetime.date.fromisoformat, default=datetime.datetime.now(datetime.UTC).date())
    a.add_argument("--out", type=pathlib.Path)
    a = a.parse_args(argv)
    there = {r["key"]: (int(r["bytes"]), datetime.date.fromisoformat(r["modified"][:10])) for r in read(a.listing)}
    files = {p.parent.name: p for p in a.editions.glob("*/index.csv") if f"{p.parent.name}/index.csv" in there and p.parent.name != "latest"}
    if other := [n for n, p in files.items() if p.stat().st_size != there[f"{n}/index.csv"][0]]:
        raise SystemExit(f"the index of {', '.join(other)} here is not the one in the bucket. No list")
    off = {r["path"] for n in files for p in [a.editions / n / "withdrawn.csv"] if p.exists() for r in read(p)}
    states, go, others, unknown = would_go(there, {n: read(p) for n, p in files.items()}, off, on_the_site(a.site), a.today, lists_in(a.lists) if a.lists else {})
    gb = lambda keys: f"{sum(there[k][0] for k in keys) / 1e9:.2f} GB"
    print(f"{a.today}: {len(there):,} files, {gb(there)} in the bucket")
    for n, (state, why) in states.items():
        mine = [k for k in go if k.startswith(n + "/")]
        print(f"{ {'whole': 'STAYS', 'tables': 'STAYS WITHOUT COMBINED TABLES', 'records': 'GOES, but its records'}[state]:30}{n:14}{why}")
        if state != "whole" or mine:
            print(f"{'':44}{len(mine):,} files would go, {gb(mine)}" + (f"; tables of it stay for {', '.join(sorted(others[n]))}" if others[n] else ""))
    for k in sorted(k for k in go if k.startswith("map/")):
        print(f"{'GOES':30}{k}: {go[k]}, {gb([k])}")
    for k in sorted(k for k, why in go.items() if why.startswith("withdrawn")):
        print(f"{'GOES AT ONCE':30}{k}: withdrawn")
    if unknown:
        print(f"NOT KNOWN, so it stays; look at it: {len(unknown):,} files, {gb(unknown)}, in {', '.join(sorted({k.partition('/')[0] for k in unknown}))}")
    print(f"{len(go):,} files, {gb(go)} would go; {gb(there.keys() - go.keys())} would stay. Nothing was deleted, and no program here can")
    if a.out:
        with open(a.out, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(("key", "bytes", "why")), w.writerows((k, there[k][0], go[k]) for k in sorted(go))


if __name__ == "__main__":
    sys.exit(main())
