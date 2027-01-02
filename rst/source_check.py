"""The weekly look at every released source: is the data still there, has it changed since our copy, do the license pages still say the words we rest on?

uv run python -m rst.source_check --plan                    how many requests each host would get; asks nobody
uv run python -m rst.source_check [--only list.csv]         asks, and writes status/ (weekly_check.sh does this once a week)
uv run python -m rst.source_check --public file.csv         only writes the table that may be public, from status/; asks nobody

What is asked and how it is compared is in fresh.py: headers, a layer's day of the last edit and number of rows, the license pages; never the data itself. robots.txt, pauses and refusals are those of look.py and hosts.py. Hosts are asked
beside each other, each by one thread. After a 401, 403 or 429 a host is left alone, without a second try. Never asked: sources whose file a person downloads (by_hand), also not for their license pages, and the hosts of areas/blocked_here.csv.

status/sources.csv, one row per source. An empty `last_good` means the day of the last line of runs.csv, so that a week in which nothing happened changes no row.
  state   same | same rows (as many as we have, and no word on edits) | changed | cannot tell (it answers, and gives nothing to compare) | no answer (in a second week too) | by hand (a person has to look; copy_of says when we got the file)
          | needs a person (closed to scripts) | empty: not looked at yet
  words   same | WORDS GONE | no words (none are written in the config) | no answer | needs a person | in the data | by hand
  since, words_since   the first day of that.  failed_since, words_failed_since   the first week without an answer; until the second one the state stays as it was
  baseline   for `cannot tell`: a hash of the date the publisher gives. If it moves while our copy stays the same, the state is `changed`
status/history.csv grows by one line for each state or words that became another. status/runs.csv grows by one line per run.
Notes name hosts and never addresses, as some addresses hold a publisher's token. Only public_table() is for the public."""
import argparse, collections, concurrent.futures as cf, csv, datetime as dt, email.utils, hashlib, io, json, pathlib, re, sys, time

import yaml

from . import fresh, hosts, look, places, provenance, robots
from .fetch import fill, write_atomic

REPO = pathlib.Path(__file__).resolve().parent.parent
STATUS, RELEASED = REPO / "status", REPO / "rst/release_seventh_batch.csv"  # the list of the newest edition
COLUMNS = ("source", "state", "since", "words", "words_since", "last_good", "failed_since", "words_failed_since", "copy_of", "baseline", "note")
HISTORY = ("date", "source", "what", "before", "after", "note")
RUNS = ("date", "sources", "hosts", "requests", "minutes", "changed", "words_gone", "no_answer")
PUBLIC = ("source", "publisher", "place", "last_checked", "state")
SAYS = {"same": "Same as our copy", "same rows": "Same number of rows as our copy", "changed": "Newer data at the publisher"}
WEEK = 5  # days after which a second failure is one of another week


# ---- what is asked

def blocked():
    if not look.BLOCKED.exists():  # a list for one network; a computer elsewhere has none
        return set()
    with open(look.BLOCKED, newline="", encoding="utf-8") as fh:
        return {r["host"] for r in csv.DictReader(fh) if not r["who_blocks"].startswith("not blocked")}


def from_config(cfg, pulled):
    """Addresses of a source whose downloads are not on this computer: whether it is still there can be asked all the same."""
    f, out = cfg["fetch"], []
    row = lambda area, name, url: {"source": cfg["id"], "area": area, "name": name, "files": 1, "bytes": "", "sha256": "", "last_modified": "", "etag": "", "pulled_at": pulled, "url": url}
    for area in cfg["areas"]:
        out += [row(area, fill(n, cfg, area), fill(u, cfg, area)) for n, u in (f.get("files") or {}).items()]
        if f["method"] == "arcgis":
            out += [row(area, n, fill(x["url"], cfg, area) + "/query?where=1") for n, x in f["layers"].items()]
        elif f["method"] == "socrata":
            out.append(row(area, "pages", f["url"]))
    return out


def plan(cfgs, raw):
    """(what fresh.run asks, {source: the day of our copy})."""
    prints, copies, closed = {}, {}, blocked()
    pulled = {s: x.get("fetched_on") for s, x in json.loads((REPO / "website/snapshot.json").read_text())["sources"].items()}
    for c in cfgs:
        here = fresh.held(provenance.raw_folder(c, raw.parent), c["id"])
        copies[c["id"]] = max((r["pulled_at"][:10] for r in here), default="") or pulled.get(c["id"]) or ""
        prints[c["id"]] = here or from_config(c, f"{copies[c['id']]}T23:59:59Z" * bool(copies[c["id"]]))
    out = []
    for ask in fresh.plan(cfgs, prints, raw):
        source, about, url, how, known = ask
        if how and next(c for c in cfgs if c["id"] == source)["fetch"].get("by_hand"):
            continue
        out.append((source, about, url, None, f"{robots.split(url)[1]} is in areas/blocked_here.csv") if how and hosts.plain(robots.split(url)[1]) in closed else ask)
    return out, copies


def by_host(asks):
    out = collections.defaultdict(list)
    for a in asks:
        if a[3]:
            out[hosts.plain(robots.split(a[2])[1])].append(a)
    return dict(sorted(out.items(), key=lambda x: -len(x[1])))


def ask_all(asks, threads, minutes):
    """Rows of fresh.run, those of one host by one thread. A 429 is final here: the one more try that hosts.py allows is not taken. What is not asked in time is left out."""
    until, groups, rows = time.time() + 60 * minutes, by_host(asks), [r for r in fresh.run([a for a in asks if not a[3]])]

    def rules(host):
        for origin in dict.fromkeys(robots.split(a[2])[0] for a in groups[host]):
            try:
                fresh.learn(origin)
            except SystemExit:
                pass  # what is wrong is said again when the page is asked for

    def talk(host):
        for row in fresh.run(groups[host]):
            if found := re.search(r"'code': (401|403|429|49[89])\b", row["now"]):  # ArcGIS says it in a reply with status 200
                row |= {"verdict": "no answer", "now": "", "note": f"{host} answered {found[1]}"}
                rows.append(row)
                if found[1] == "429":
                    try:
                        with hosts.turn(host) as t:
                            t.heard(row["address"], 429, None)
                    except hosts.Closed:
                        pass
                return
            rows.append(row)
            if time.time() > until:
                return
    before, hosts.SHORT = hosts.SHORT, -1
    try:
        with cf.ThreadPoolExecutor(threads) as pool:
            list(pool.map(rules, groups))
            time.sleep(fresh.STEP)
            list(pool.map(talk, groups))
    finally:
        hosts.SHORT = before
    return rows


# ---- what it means

def kind(row):
    """One answer in one word: same, same rows, changed, silent (nothing to compare), gone (words), failed, refused, or skipped (not asked this time, which says nothing)."""
    verdict, note = row["verdict"], row["note"]
    if replaced(row):
        return "changed"
    if verdict in ("no answer", "not asked"):
        if "timed out" in note or re.search(r"could not be read|gave no answer|did not answer", note):
            return "failed"
        if note.startswith("left alone") or "leave it alone until" in note or "RST_NO_REQUESTS" in note:
            return "skipped"
        if re.search(r"closes the address|closed, do not|answered (202|401|403|429|49[89])\b|blocked_here|email address", note):
            return "refused"
        return "failed" if verdict == "no answer" and not re.search(r"signed addresses|sends us on|answered (400|405|501)\b", note) else "silent"
    if verdict == "changed" and generated(row):
        return "silent"
    return {"unchanged": "same", "same words": "same", "same count": "same rows", "changed": "changed", "WORDS GONE": "gone", "gone": "failed"}.get(verdict, "silent")


def replaced(row):
    """The file with the day of our copy in its name (file_dates.yaml) is gone: this publisher puts a newer one in its place."""
    return bool(re.search(r"answered (404|410)\b", row["note"])) and any(str(day) in row["address"] for day in yaml.safe_load(provenance.FILE_DATES.read_text()).values())


def http_date(row):
    found = re.search(r"\w{3}, \d\d \w{3} \d{4} [\d:]{8} GMT", row["now"])
    return found and email.utils.parsedate_to_datetime(found[0]).timestamp()


def generated(row):
    """A file that the server makes when it is asked: its date is that of our question."""
    return bool(http_date(row)) and abs(http_date(row) - fresh.day(row["checked_at"])) < 600


def baseline(rows):
    """A hash of the dates and counts of what gives nothing to compare with our copy, so that next week there is something."""
    said = sorted(f"{r['address']} {http_date(r) or r['now'] if r['about'] == 'rows' or http_date(r) else ''}" for r in rows if kind(r) == "silent" and not generated(r) and (r["about"] == "rows" and r["now"] or http_date(r)))
    return hashlib.sha256("\n".join(said).encode()).hexdigest()[:12] if said else ""


def without_addresses(text):
    return re.sub(r"\S+://([^/\s?#]*@)?([^/\s?#:]+)\S*", r"\2", re.sub(r": \w+://\S+", "", text))


def step(old, today, answer, prefix=""):
    """{state, since, failed_since} after one more answer; `answer` is a state, "failed" or None for not asked."""
    names = (("words", "words_since", "words_failed_since") if prefix else ("state", "since", "failed_since"))
    state, since, failed = (old.get(n, "") for n in names)
    if answer == "failed":
        failed = failed or today
        if (dt.date.fromisoformat(today) - dt.date.fromisoformat(failed)).days >= WEEK and state != "no answer":
            state, since = "no answer", failed
    elif answer is not None:
        state, since, failed = answer, since if answer == state else today, ""
    return dict(zip(names, (state, since, failed)))


def judged(cfg, old, rows, copy, today, planned):
    """The new row of one source, from the old one and this run's answers."""
    data, pages = [r for r in rows if r["about"] in ("data", "rows")], [r for r in rows if r["about"] == "licence"]
    kinds, said = collections.Counter(kind(r) for r in data), collections.Counter(kind(r) for r in pages)
    whole = len(rows) == planned
    old = old if old.get("copy_of", copy) == copy else old | {"baseline": ""}
    mark, notes = baseline(data) if whole and not kinds["failed"] + kinds["refused"] + kinds["skipped"] else old.get("baseline", ""), []
    if cfg["fetch"].get("by_hand"):
        state = "by hand"
    elif kinds["changed"] or old.get("baseline") and mark and mark != old["baseline"]:
        state, mark = "changed", old.get("baseline") or mark
        notes.append("the file with the day of our copy in its name is gone, a newer one takes its place" if any(map(replaced, data)) else f"{kinds['changed']} of {len(data)} answers changed" if kinds["changed"] else "the publisher's date moved since an earlier check")
    elif kinds["failed"]:
        state = "failed"
    elif kinds["refused"]:
        state = "needs a person"
    elif kinds["skipped"] or not whole or not data:
        state = None
    else:
        state = "cannot tell" if kinds["silent"] and not kinds["same rows"] else "same" if kinds["same"] and not (kinds["silent"] and kinds["same rows"]) else "same rows"
    evidence = [e for _, e, _ in provenance.evidence_of(cfg)]
    if cfg["fetch"].get("by_hand") or evidence and all(e.get("by_hand") for e in evidence):
        words = "by hand"
    elif not any(e.get("url") for e in evidence):
        words = "in the data"
    else:
        words = "WORDS GONE" if said["gone"] else "failed" if said["failed"] else "needs a person" if said["refused"] else None if said["skipped"] or not whole or not pages else "same" if said["same"] else "no words"
    new = {"source": cfg["id"], **step(old, today, state), **step(old, today, words, "words"), "copy_of": copy, "baseline": mark}
    reached = state in ("same", "same rows", "changed", "cannot tell") and not kinds["failed"]
    new["last_good"] = today if reached else copy if state == "by hand" else old.get("last_good") or "never"
    if state in ("cannot tell", "same rows") and copy < (day := max((r["now"] for r in pages if kind(r) in ("same", "silent")), default="")):
        notes.append(f"its catalog names a change on {day}")
    for r in rows:
        if kind(r) in ("gone", "failed", "refused"):
            notes.append(f"license page {r['note']}: {r['now']}" if kind(r) == "gone" else ("license page: " if r["about"] == "licence" else "") + r["note"])
        elif kind(r) == "skipped":
            notes.append(f"{hosts.plain(robots.split(r['address'])[1])} was left alone, as it turned us away earlier")
        elif r["about"] == "page" and r["verdict"] == "new files":
            notes.append("its page links to files that it did not have")
    if not rows or None in (state, words):
        notes = [old.get("note", ""), *notes]
    new["note"] = "; ".join(dict.fromkeys(without_addresses(n) for n in notes if n))[:400]
    return new


def changes(old, new, today):
    """Lines for history.csv. Of a source seen for the first time only what needs attention."""
    for what in ("state", "words"):
        a, b = old.get(what, ""), new[what]
        if a != b and (a or b in ("changed", "WORDS GONE", "no answer")):
            yield {"date": today, "source": new["source"], "what": "license" if what == "words" else "data", "before": a, "after": b, "note": new["note"]}


# ---- the files

def read(path):
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def write(path, columns, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    csv.writer(out := io.StringIO(), lineterminator="\n").writerows([columns, *([r[c] for c in columns] for r in rows)])
    write_atomic(path, out.getvalue().encode())


def load(folder):
    """The rows as they were left, with the day of the last run where last_good is empty."""
    runs = read(folder / "runs.csv")
    return [r | {"last_good": r["last_good"] or runs[-1]["date"]} for r in read(folder / "sources.csv")], runs


def save(folder, rows, history, runs):
    write(folder / "runs.csv", RUNS, runs)
    write(folder / "history.csv", HISTORY, read(folder / "history.csv") + history)
    write(folder / "sources.csv", COLUMNS, [r | {"last_good": "" if r["last_good"] == runs[-1]["date"] else r["last_good"]} for r in sorted(rows, key=lambda r: r["source"])])


def public_table(rows, records):
    """The table that everybody may see, from the rows of load() and {source: its record}: PUBLIC and nothing else. Doubts about a license, refusals, hosts and notes stay with us: a source that we may not ask
    reads like one whose publisher gives no date."""
    out = []
    for r in rows:
        if r["state"] == "by hand":
            state = f"Checked by hand on {r['copy_of']}" if r["copy_of"] else "Checked by hand"
        else:
            state = f"No answer since {r['since']}" if r["state"] == "no answer" else SAYS.get(r["state"], "Could not be compared")
        record = records[r["source"]]
        out.append({"source": r["source"], "publisher": record["publisher"], "place": record["region"], "last_checked": r["copy_of"] if r["last_good"] == "never" else r["last_good"], "state": state})
    return out


def records(sources):
    catalogue = provenance.catalogue(REPO)
    return {s: provenance.records_of(config(s), catalogue)[0] for s in sources}


def config(source):
    return provenance.config(REPO / "pipelines" / f"{source}.yaml")


def report(rows, today):
    """What a person should read, the license words first."""
    group = lambda title, some: [f"\n{title}: {len(some)}", *(f"  {r['source']}: {r['note']}" for r in some)] if some else []
    age = lambda r: f"  {r['source']}: got on {r['copy_of']}, {(dt.date.fromisoformat(today) - dt.date.fromisoformat(r['copy_of'])).days} days ago" if r["copy_of"] else f"  {r['source']}: the day is not known here"
    hand = sorted((r for r in rows if r["state"] == "by hand"), key=lambda r: r["copy_of"])
    return "\n".join([*group("THE WORDS OF THE LICENSE ARE GONE, read the page before anything else", [r for r in rows if r["words"] == "WORDS GONE"]), *group("Changed since our copy", [r for r in rows if r["state"] == "changed"]),
                      *group("No answer in two weeks or more", [r for r in rows if "no answer" in (r["state"], r["words"])]), *group("No answer this time, asked again next week", [r for r in rows if (r["failed_since"] or r["words_failed_since"]) and "no answer" not in (r["state"], r["words"])]),
                      *group("Closed to scripts, so a person has to look", [r for r in rows if "needs a person" in (r["state"], r["words"])]), f"\nFiles that a person downloads, the oldest first: {len(hand)}", *map(age, hand)])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--plan", action="store_true")
    p.add_argument("--only", type=pathlib.Path, help="a CSV with a column `source`: only these of the released ones")
    p.add_argument("--threads", type=int, default=4, help="hosts asked beside each other")
    p.add_argument("--minutes", type=float, default=50, help="after that nothing new is asked")
    p.add_argument("--status", type=pathlib.Path, default=STATUS)
    p.add_argument("--public", type=pathlib.Path)
    a = p.parse_args()
    released = [r["source"] for r in read(RELEASED) if r["take"] == "yes"]
    if a.public:
        rows = [r for r in load(a.status)[0] if r["source"] in released]
        write(a.public, PUBLIC, public_table(rows, records(r["source"] for r in rows)))
        sys.exit()
    chosen = {r["source"] for r in read(a.only)} & set(released) if a.only else released
    cfgs = {s: config(s) for s in released if s in chosen}
    asks, copies = plan(list(cfgs.values()), places.folder("RST_DATA") / "raw")
    if a.plan:
        count = {h: len({(x[2], x[3] == "head") for x in g}) for h, g in by_host(asks).items()}
        origins = {robots.split(x[2])[0] for x in asks if x[3]}
        print("\n".join(f"{n:4} {h}" for h, n in sorted(count.items(), key=lambda x: -x[1])))
        print(f"{sum(count.values())} requests and {len(origins)} for robots.txt, to {len(count)} hosts about {len({x[0] for x in asks if x[3]})} sources; {len(cfgs) - len({x[0] for x in asks if x[3]})} sources are not asked about")
        sys.exit()
    made, start, today = collections.Counter(), time.time(), dt.date.today().isoformat()
    sys.addaudithook(lambda event, args: made.update([robots.split(args[0])[1]]) if event == "urllib.Request" else None)  # every request, also for robots.txt and after a redirect
    answers, planned = collections.defaultdict(list), collections.Counter(x[0] for x in asks)
    for r in ask_all(asks, a.threads, a.minutes):
        answers[r["source"]].append(r)
    old, runs = load(a.status)
    rows, history = {r["source"]: r for r in old if r["source"] in released}, []
    for s, cfg in cfgs.items():
        new = judged(cfg, rows.get(s, {}), answers[s], copies[s], today, planned[s])
        history += changes(rows.get(s, {}), new, today)
        rows[s] = new
    mine = [rows[s] for s in cfgs]
    runs.append({"date": today, "sources": len(cfgs), "hosts": len(made), "requests": made.total(), "minutes": round((time.time() - start) / 60), "changed": sum(r["state"] == "changed" for r in mine),
                 "words_gone": sum(r["words"] == "WORDS GONE" for r in mine), "no_answer": sum("no answer" in (r["state"], r["words"]) for r in mine)})
    save(a.status, rows.values(), history, runs)
    print("\n".join(f"{n:4} {h}" for h, n in made.most_common(10)), f"\n{made.total()} requests to {len(made)} hosts in {(time.time() - start) / 60:.0f} minutes", report(mine, today), sep="\n")
