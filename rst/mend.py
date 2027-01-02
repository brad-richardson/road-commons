"""What a machine can put right before an edition is built, because no judgment is in it. `rst.release ready` calls it, says what was done, and names what is left for a person.

- **Lists of rows** (rst/kept_rows/) that were made from another table than the one there now: areas/kept_rows.py measures them again, in a folder of its own. The new list takes the place of the old one if it is nearly the same.
- **Evidence of a license that a person saved by hand** and that nobody filed: filed if the config names the file (`by_hand`, `file`) and its `sha256`, and the file has it. All other pages of the source have to be filed already.

Never a license, a rule or a decision: what does not fit is named and stays as it was."""
import concurrent.futures as cf, csv, io, json, os, pathlib, shutil, subprocess, tempfile

from . import editions, fetch, provenance, safely

# How much a list may change without a person: 1% of its rows, those that came and those that went together, and 1% of its km. When tables were made anew or a newer file came in, all 15 lists changed by 0 to 0.04% of the rows
# (2026-12-24); a change of our own rule, which a person has to look at, made 0.43%. More than 1% means that a road office changed its table, or we did, and then the rule itself may no longer hold.
# In a list of 50 rows a single one is 2%, so 2 rows and 5 km pass always: about one row and its neighbor.
SHARE, ROWS, KM = 0.01, 2, 5
TOOL = "uv run --frozen --with numpy --with numba --with shapely --with pyarrow python areas/kept_rows.py"


def measured(repo, data, source, to):
    """Has areas/kept_rows.py write the lists of a source into the folder `to`. Gives what went wrong, or None. It needs packages that the build does not have, so it is a program of its own."""
    if not shutil.which("uv"):
        return "uv is not here to start it"
    out = subprocess.run([*TOOL.split(), "--to", str(to), source], cwd=repo, capture_output=True, text=True, env={k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"} | {"RST_DATA": str(data)})
    return None if out.returncode == 0 else (out.stderr.strip() or out.stdout.strip() or f"exit code {out.returncode}").splitlines()[-1][:300]


def lists(folder, source):
    """{(instead, area, table): (the ids of the rows that stay, its line in keys.csv)}"""
    keys = {(k["instead"], k["area"], k["table"]): k for k in rows(folder / "keys.csv") if k["source"] == source}
    ids = {k: set() for k in keys}
    for r in rows(folder / f"{source}.csv"):
        ids.setdefault((r["instead"], r["area"], r["table"]), set()).add(r["source_record_id"])
    return {k: (x, keys.get(k)) for k, x in ids.items()}


def rows(path):
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def changed(source, old, new):
    """([what became of each list, in words], [why a person has to look])"""
    said, look = [], []
    for k, (ids, line) in new.items():
        name = f"{source}, the rows that stay beside {k[0]} in {k[1]}, {k[2]}"
        if k not in old or not old[k][1]:
            look.append(f"{name}: there was no list before, so nothing says whether this one is right ({len(ids):,} rows, {line['km_kept']} km)")
            continue
        before, km, km_now = old[k][0], float(old[k][1]["km_kept"]), float(line["km_kept"])
        came, went = len(ids - before), len(before - ids)
        text = f"{name}: {came:,} rows came and {went:,} went, of {len(before):,} ({(came + went) / max(len(before), 1):.2%}); {km_now:,.1f} km, {km:,.1f} before"
        said.append(text)
        if came + went > max(ROWS, SHARE * len(before)) or abs(km_now - km) > max(KM, SHARE * km):
            look.append(f"{text}. That is more than {SHARE:.0%} of the rows or of the km")
    said += [f"{source}: no rule asks any more for the rows that stay beside {k[0]} in {k[1]}, {k[2]}" for k in old if k not in new]
    return said, look


def kept_rows(repo, data, sources, at_once=1, measure=measured):
    """([what was done], {source: [what a person has to look at]}) for sources whose lists are older than their tables. A source whose lists all pass gets the new ones; of any other nothing is changed.
    at_once: how many are measured side by side, each with 2 threads and 2 GB."""
    here, done, left = pathlib.Path(repo) / editions.KEPT, [], {}
    with tempfile.TemporaryDirectory() as tmp:
        with cf.ThreadPoolExecutor(at_once) as pool:
            wrong = dict(zip(sources, pool.map(lambda s: measure(repo, data, s, pathlib.Path(tmp) / s), sources)))
        for s in sources:
            if wrong[s]:
                left[s] = [f"{s}: its lists of rows could not be measured again: {wrong[s]}"]
                continue
            new = lists(pathlib.Path(tmp) / s, s)
            said, look = changed(s, lists(here, s), new)
            if look:
                left[s] = [f"{x}. Nothing was replaced. Look at the tables and the rule, then run `{TOOL} {s}` and commit" for x in look]
                done += [f"NOT TAKEN {x}" for x in said]
                continue
            safely.data(here / f"{s}.csv", (pathlib.Path(tmp) / s / f"{s}.csv").read_bytes())
            lines = [k for k in rows(here / "keys.csv") if k["source"] != s] + [line for _, line in new.values()]
            text = io.StringIO()
            w = csv.DictWriter(text, list(lines[0]), lineterminator="\n")
            w.writeheader()
            w.writerows(sorted(lines, key=lambda k: [k[x] for x in ("source", "instead", "area", "table")]))
            safely.data(here / "keys.csv", text.getvalue().encode())
            done += [f"measured again: {x}" for x in said]
    return done, left


def evidence(cfg, raw):
    """([what was filed], [what a person has to do]) for one source."""
    at = raw / "licence/evidence.json"
    saved, named = json.loads(at.read_text()) if at.exists() else [], [(n, e) for n, e, _ in provenance.evidence_of(cfg)]
    filed = lambda name, e: any(provenance.name_of(x) == name and e.get("sha256") in (None, x["sha256"]) for x in saved)
    todo = {n: e for n, e in named if e.get("by_hand") and not filed(n, e)}
    if not todo:
        return [], []
    left = []
    for n, e in todo.items():
        try:
            f = fetch.placed_by_hand(e["by_hand"], e["file"])
        except SystemExit as x:
            left.append(f"{cfg['id']}: the license page {n} was to be saved by hand: {x}")
            continue
        if not e.get("sha256"):
            left.append(f"{cfg['id']}: {f.name} was saved by hand and is not filed, and the config has no sha256 of it: read it, then run `rst evidence {cfg['id']}`")
        elif provenance.sha256(f) != e["sha256"]:
            left.append(f"{cfg['id']}: {f.name} was saved by hand and is not the file whose sha256 the config has: read it")
    if missing := [n for n, e in named if n not in todo and not any(provenance.name_of(x) == n for x in saved)]:
        left.append(f"{cfg['id']}: no copy of {', '.join(missing)}: run `rst evidence {cfg['id']}`, which asks the publisher")
    if left:
        return [], left
    try:
        provenance.save_evidence(cfg, raw, set(todo))
    except (SystemExit, OSError) as x:  # its words are not there, or nothing may be written in this folder
        return [], [f"{cfg['id']}: {x}"]
    return [f"filed: {cfg['id']}, {n}, read by a person on {e['read_on']}, sha256 {e['sha256']}" for n, e in todo.items()], []
