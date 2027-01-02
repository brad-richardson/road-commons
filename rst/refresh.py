"""Downloads again what is due, on a computer that starts empty, such as a runner: which sources, in how many parts, and each of them from the publisher to the table.

python -m rst.refresh plan [--only a,b] [--limit 20] [--parts 4] [--out plan.json]   says what is due and why, and cuts it into parts; asks nobody
python -m rst.refresh run <source> ... --results <folder> [--minutes 300]           one source after the other: `python -m rst all`, then what the download looked like
python -m rst.refresh record <folder> ...                                           takes the results into rst/fingerprints.csv and rst/refresh_log.csv; a person or a workflow commits

**What is due.** A source of the newest edition's list that a program can fetch: not one whose file a person downloads, not one that is read from another project.
It is due when the weekly check (checks/status.csv of the public repo) saw something newer or changed, or when the check cannot compare it and our copy is older than --older days.
**Run again without harm:** what was tried in the last --recent days is left out, so a run that was cut off goes on where it stopped, and one that is started twice does nothing twice.
**Parts** never split a host: a publisher gets one request at a time, as hosts.py wants, whatever the number of runners. Sources that read the same download (`raw_of`) go with it.
**Storing.** With RAW_REMOTE set (an rclone remote, as handback/on-linux/raw_copy.sh sets it) a changed download becomes a new version in the private bucket; with STAGING_REMOTE its tables go to
<STAGING_REMOTE>/out/<source>/<time>/. Without them nothing leaves the computer, the result says so, and the download does not count as our copy. Nothing here touches an edition."""
import argparse, collections, csv, datetime as dt, json, math, os, pathlib, re, shutil, subprocess, sys, time, urllib.parse

from . import fingerprints, places, provenance, source_check

REPO = pathlib.Path(__file__).resolve().parent.parent
STATUS, LOG = REPO / "checks/status.csv", pathlib.Path(__file__).with_name("refresh_log.csv")
LOG_COLUMNS = ("source", "at", "result", "seconds", "note")
NEWER, SAME = ("Newer than our copy", "Changed since our copy"), ("Nothing newer", "No change seen")  # `data` of the weekly check; everything else means that it could not compare
PER_PART = 20e9  # bytes of downloads for one part, when the number of parts is left open


def read(path):
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def day(text):
    """The day of a time as fetch or the log wrote it, or None."""
    m = re.match(r"\d{4}-\d\d-\d\d", text or "")
    return dt.date.fromisoformat(m[0]) if m else None


def fetched_by_program(cfg):
    fetch = cfg.get("fetch") or {}
    return bool(fetch) and not fetch.get("by_hand") and fetch.get("method") != "held" and "RST_HELD" not in json.dumps(cfg, default=str)


def due(sources, cfgs, prints, status, log, today, older=30, recent=6, only=None):
    """[(source, why)] in the order of the ids, and {why not: number}. A source that reads another's download stands for that one."""
    last = collections.defaultdict(lambda: None)
    for r in prints:
        if (d := day(r["pulled_at"])) and (last[r["source"]] is None or d > last[r["source"]]):
            last[r["source"]] = d
    tried = {r["source"]: day(r["at"]) for r in log}
    said = {r["source"]: r["data"] for r in status}
    out, left = {}, collections.Counter()
    for s in sorted(sources):
        cfg = cfgs.get(s)
        owner = (cfg or {}).get("raw_of") or s
        if cfg is None or owner not in cfgs:
            left["no pipeline"] += 1
        elif not fetched_by_program(cfgs[owner]):
            left["a person downloads it, or it comes from another project"] += 1
        elif only is not None:
            if s in only or owner in only:
                out.setdefault(owner, "asked for")
        elif any(d and (today - d).days < recent for d in (last[owner], tried.get(owner))):
            left[f"fetched or tried in the last {recent} days"] += 1
        elif any(said.get(x, "").startswith(NEWER) for x in (s, owner)):
            out[owner] = "the weekly check saw something newer"
        elif said.get(owner, "").startswith(SAME) or said.get(s, "").startswith(SAME):
            left["the weekly check saw nothing newer"] += 1
        elif last[owner] is None or (today - last[owner]).days >= older:
            out.setdefault(owner, f"the check cannot compare it, and our copy is {'not dated' if last[owner] is None else f'{(today - last[owner]).days} days old'}")
        else:
            left[f"not compared, copy younger than {older} days"] += 1
    return sorted(out.items()), dict(left)


def parts(owners, cfgs, prints, most=1):
    """[[source, ...]]: the owners with those that read their download behind them, hosts kept together, the parts about equal in bytes; as many as PER_PART asks for, at most `most`."""
    size, host = collections.Counter(), {}
    for r in prints:
        size[r["source"]] += int(r["bytes"] or 0)
        host.setdefault(r["source"], urllib.parse.urlsplit(r["url"]).hostname or r["source"])
    readers = collections.defaultdict(list)
    for s, cfg in sorted(cfgs.items()):
        if cfg.get("raw_of"):
            readers[cfg["raw_of"]].append(s)
    by_host = collections.defaultdict(list)
    for s in owners:
        by_host[host.get(s, s)].append(s)
    n = max(1, min(most, math.ceil(sum(size[s] for s in owners) / PER_PART), len(by_host)))
    bins = [[0, []] for _ in range(n)]
    for h, group in sorted(by_host.items(), key=lambda x: (-sum(size[s] for s in x[1]), x[0])):
        b = min(bins, key=lambda b: b[0])
        b[0] += sum(size[s] for s in group)
        b[1] += [x for s in group for x in (s, *readers[s])]
    return [b[1] for b in bins if b[1]]


def configs():
    return {p.stem: provenance.config(p) for p in sorted((REPO / "pipelines").glob("*.yaml"))}


def plan(a):
    cfgs, prints = configs(), read(fingerprints.FILE)
    released = {r["source"] for r in read(source_check.RELEASED) if r["take"] == "yes"}
    only = None if a.only is None else set(a.only.split(","))
    owners, left = due(released | (only or set()) if only else released, cfgs, prints, read(STATUS), read(LOG), a.today or dt.datetime.now(dt.UTC).date(), a.older, a.recent, only)
    if a.limit:
        owners, left["over the limit of this run"] = owners[:a.limit], max(0, len(owners) - a.limit)
    cut = parts([s for s, _ in owners], cfgs, prints, a.parts)
    for s, why in owners:
        print(f"{s}: {why}")
    for why, n in sorted(left.items()):
        print(f"left out, {n}: {why}")
    print(f"{len(owners)} downloads in {len(cut)} part(s)")
    if a.out:
        a.out.write_text(json.dumps({"parts": [{"part": i + 1, "sources": " ".join(p)} for i, p in enumerate(cut)], "why": dict(owners)}, indent=1), encoding="utf-8")
    return 0


def rclone(*args):
    done = subprocess.run(["rclone", *args], capture_output=True, text=True)
    if done.returncode:
        raise RuntimeError(f"rclone {args[0]}: {done.stderr.strip()[-300:]}")


def store(source, stamp):
    """Where the download and the tables went, as words for the result."""
    said = []
    if os.environ.get("RAW_REMOTE"):
        done = subprocess.run([sys.executable, "-m", "rst.raw_versions", "copy", source], cwd=REPO, capture_output=True, text=True)
        if done.returncode:
            raise RuntimeError(f"raw version: {(done.stdout + done.stderr).strip()[-300:]}")
        said.append("download stored as a version")
    if os.environ.get("STAGING_REMOTE"):
        rclone("copy", str(places.folder("RST_DATA") / "out" / source), f"{os.environ['STAGING_REMOTE']}/out/{source}/{stamp}")
        said.append("tables stored for the next edition")
    return "; ".join(said) or "no storage set: nothing left this computer"


def one(source, cfgs, old, minutes=60):
    """(result, note, rows of fingerprints) of one source, from the publisher to the table. result: `new files`, `same files`, `converted` (it reads another's download) or `failed`."""
    try:
        done = subprocess.run([sys.executable, "-m", "rst", "all", source], cwd=REPO, capture_output=True, text=True, timeout=minutes * 60)
    except subprocess.TimeoutExpired:
        return "failed", f"not done after {minutes} minutes", []
    if done.returncode:
        lines = [l for l in (done.stdout + done.stderr).strip().splitlines() if l.strip()]
        return "failed", (lines[-1] if lines else f"exit code {done.returncode}")[:400], []
    if cfgs[source].get("raw_of"):
        return "converted", f"reads the download of {cfgs[source]['raw_of']}", []
    rows = [r for r in fingerprints.collect(places.folder("RST_DATA") / "raw") if r["source"] == source]
    states = set(fingerprints.compare([r for r in old if r["source"] == source], rows).values())
    return ("same files" if states <= {"unchanged"} else "new files"), ", ".join(f"{n} {s}" for s, n in sorted(collections.Counter(fingerprints.compare([r for r in old if r["source"] == source], rows).values()).items())), rows


def run(a):
    cfgs, old, start, data = configs(), read(fingerprints.FILE), time.monotonic(), places.folder("RST_DATA")
    a.results.mkdir(parents=True, exist_ok=True)
    (data / "raw").mkdir(parents=True, exist_ok=True), (data / "out").mkdir(parents=True, exist_ok=True)
    log, prints, changed = [], [], set()
    for source in a.source:
        if time.monotonic() - start > a.minutes * 60:
            print(f"{source}: not started, the {a.minutes} minutes of this run are over; the next run takes it")
            continue
        began, stamp = time.monotonic(), dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H%M%SZ")
        result, note, rows = one(source, cfgs, old)
        owner = cfgs[source].get("raw_of") or source
        if result == "new files":
            changed.add(source)
        if result == "new files" or (result == "converted" and owner in changed):
            try:
                note += "; " + store(source, stamp)
            except RuntimeError as e:
                result, note = "failed", f"{note}; {e}"[:400]
        prints += rows if result == "same files" or (result == "new files" and os.environ.get("RAW_REMOTE")) else []  # a download that was stored nowhere is not our copy: the next run fetches it again
        log.append({"source": source, "at": stamp, "result": result, "seconds": round(time.monotonic() - began), "note": note})
        print(f"{source}: {result}, {log[-1]['seconds']} s, {note}", flush=True)
        if not any((c.get("raw_of") == owner or s == owner) and s in a.source[a.source.index(source) + 1:] for s, c in cfgs.items()):  # nobody later in this run reads the download
            shutil.rmtree(data / "raw" / owner, ignore_errors=True)
        shutil.rmtree(data / "out" / source, ignore_errors=True)
    for name, columns, rows in (("log.csv", LOG_COLUMNS, log), ("fingerprints.csv", fingerprints.COLUMNS, prints)):
        with open(a.results / name, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, columns, lineterminator="\n")
            w.writeheader(), w.writerows(rows)
    return 0  # a source that failed is a line of the result, not a failed run: the others went through


def record(a):
    """The newest line of every source in the log, and the fingerprints of what was fetched in place of the older ones."""
    log, prints = {r["source"]: r for r in read(LOG)}, read(fingerprints.FILE)
    new_log = [r for f in a.folder for r in read(f / "log.csv")]
    new_prints = [r for f in a.folder for r in read(f / "fingerprints.csv")]
    fetched = {r["source"] for r in new_prints}
    prints = sorted([r for r in prints if r["source"] not in fetched] + new_prints, key=lambda r: (r["source"], r["area"]))  # as collect() orders them; names keep the order they came in
    log.update({r["source"]: r for r in new_log})
    for path, columns, rows in ((fingerprints.FILE, fingerprints.COLUMNS, prints), (LOG, LOG_COLUMNS, [log[s] for s in sorted(log)])):
        with open(path, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, columns, lineterminator="\n")
            w.writeheader(), w.writerows(rows)
    counts = collections.Counter(r["result"] for r in new_log)
    print(f"{len(new_log)} sources: " + ", ".join(f"{n} {r}" for r, n in sorted(counts.items())))
    for r in new_log:
        if r["result"] == "failed":
            print(f"failed  {r['source']}: {r['note']}")
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    steps = p.add_subparsers(dest="step", required=True)
    a = steps.add_parser("plan")
    a.add_argument("--only"), a.add_argument("--limit", type=int), a.add_argument("--parts", type=int, default=1), a.add_argument("--out", type=pathlib.Path)
    a.add_argument("--older", type=int, default=30), a.add_argument("--recent", type=int, default=6), a.add_argument("--today", type=dt.date.fromisoformat)
    a = steps.add_parser("run")
    a.add_argument("source", nargs="+"), a.add_argument("--results", type=pathlib.Path, required=True), a.add_argument("--minutes", type=int, default=300)
    steps.add_parser("record").add_argument("folder", type=pathlib.Path, nargs="+")
    a = p.parse_args(argv)
    return {"plan": plan, "run": run, "record": record}[a.step](a)


if __name__ == "__main__":
    sys.exit(main())
