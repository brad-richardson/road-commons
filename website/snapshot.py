"""Reads what only the data disk knows and keeps it in website/snapshot.json, so that build.py runs without the disk. Beside it go website/coverage.csv and website/attributes.csv: areas/coverage.csv and areas/attributes.csv of that moment.
So the page keeps the figures of its edition while the tables, the rules and areas/ go on.

uv run python website/snapshot.py                 needs $RST_DATA; reads only there, takes a few minutes
uv run python website/snapshot.py --look          the same, but writes nothing
uv run python website/snapshot.py --out <folder>  writes snapshot.json into that folder, and losses.txt with what would have stopped it; here all stays as it is. For the computer that has the data, if the site is made on another one
uv run python website/snapshot.py --accept <id>   lets this source go or shrink; one --accept for each source
uv run python website/snapshot.py --handed-out    only takes out the sources that the edition's list does not hand out (take=no). Needs no disk; all else stays as it was for the edition
uv run python website/snapshot.py --licenses      only takes out the sources that licenses.csv says no to, or that got a license.hold in sources/, since then. --hold <id> also takes one whose hold is older. Says which others do not pass any more, and leaves them. Needs no disk; all else, also the ledgers beside it, stays as it was for the edition

It writes nothing and stops with exit code 1 when a source that was listed is gone or has lost a place, a table or a tenth of its length, or when the US states do not add up to the country.
Mostly that means that somebody is converting on the same disk: wait and run it again. If it is meant to be so, name the source with --accept.

The page lists a source if two things hold: the edition hands out its tables (take=yes in LIST), and it passes now. So whatever the page lists or counts can be downloaded (DECISIONS.md, 6). One that has not been handed out stands only in datasets.json of the public repo: registry.py.
For each source: does it pass publish-check, and if not, which kind of reason (never the reason itself), how much it holds, what kind of values, and when it was fetched.
For each US state: km of HPMS with a limit and with a volume, and how much of it looks filled in or given to a group of roads."""
import collections, csv, datetime, email.utils, json, os, pathlib, shutil, subprocess, sys, tempfile, zoneinfo

import yaml

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent
sys.path[:0] = [str(REPO), str(HERE)]
os.environ.setdefault("RST_MEMORY", "3GB")
from rst import editions, general_limits, overture_form, places, provenance, release  # noqa: E402
from rst.convert import connect, lit  # noqa: E402
import figures, licenses  # noqa: E402

DATA = places.folder("RST_DATA")
HPMS = "us_fhwa_hpms_2025"
LIST = REPO / "rst/release_seventh_batch.csv"  # of the edition that the page is for; a new edition has its own. check.py reads it here
TODAY = REPO / "areas/coverage.csv"  # goes on between editions; the page needs it as it was when the snapshot was made, so that comes along as figures.LEDGER
# HPMS 2025 is wrong in Missouri and Puerto Rico; areas/coverage.csv counts Missouri from the 2024 release and leaves Puerto Rico out
NOT_2025 = ("US-MO", "US-PR")


def kind(problem):
    """A public word for a publish-check finding."""
    if " is on hold: " in problem: return "hold"
    if "share-alike licence" in problem: return "share_alike"
    if problem.startswith("where the data came from: "): return "closed_to_scripts"
    if "first reading only" in problem or "redistribute is" in problem or "is 'unclear'" in problem: return "terms"
    if problem.startswith("prepared, not run") or problem.endswith("is missing"): return "not_converted"
    return "technical"


def taken(path=None):
    """The ids whose tables the edition hands out: those that the page may list."""
    with open(path or LIST, newline="", encoding="utf-8-sig") as f:
        return {r["source"] for r in csv.DictReader(f) if r["group"] in ("open", "") and r["take"] == "yes"}  # no group: added by hand after the plan; the index of the edition has the group, and our_files.py looks at that


def went_on(commit, on, repo=REPO):
    """The sources on the page whose pipeline or records in the catalogue are no longer those of the commit of the snapshot. What the page does not list may go on, for the next edition. on: {source: its entry in the snapshot}"""
    git = lambda *a: subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True)
    done = git("diff", "--name-only", commit, "--", "sources", "pipelines")
    if done.returncode: raise SystemExit(f"cannot compare with the commit of the snapshot: {done.stderr.strip()}")
    files, new, old = done.stdout.split(), {}, {}
    for f in (f for f in files if f.startswith("sources/") and f.endswith(".yaml")):
        new |= {r["id"]: r for r in yaml.safe_load((repo / f).read_text(encoding="utf-8")) or []} if (repo / f).exists() else {}
        old |= {r["id"]: r for r in yaml.safe_load(git("show", f"{commit}:{f}").stdout) or []}
    changed = {i for i in new.keys() | old.keys() if new.get(i) != old.get(i)} | {pathlib.Path(f).stem for f in files if f.startswith("pipelines/")}
    return sorted(i for i, e in on.items() if changed & {i, *e["records"]})


RULES = {}  # {(source, area, table): [rules of rst/editions.py that hold, because the other source is released too]}; taken_over() fills it
MADE = {}  # {(source, area, table): the table as a release would write it}, where a rule names rows or columns, so that no condition says it


def taken_over(con, cfg, record_of, out, go, temp):
    """What rst/editions.py does with the tables of a source while the sources in `go` are released, by the code of the release itself."""
    for a in cfg["areas"]:
        for t in cfg["tables"]:
            if not (rules := [r for r in editions.rules(record_of(a), a, t) if go.get(r["id"])]): continue
            RULES[cfg["id"], a, t] = rules
            if any(map(editions.whole, rules)) or all(map(editions.simple, rules)): continue
            if old := next(filter(None, (editions.stale(con, REPO, DATA, cfg["id"], out, a, t, r) for r in rules)), None): sys.exit(f"STOPPED, snapshot.json is as it was: {old}")
            MADE[cfg["id"], a, t] = pathlib.Path(temp) / f"{cfg['id']}.{a}.{t}.parquet"
            editions.apply(con, REPO, cfg["id"], a, t, out / t / f"{a}.parquet", rules, MADE[cfg["id"], a, t])


def table_of(source, out, table, area):
    """The file to read for a table: the converted one, or what the rules leave of it."""
    return MADE.get((source, area, table), out / table / f"{area}.parquet")


def replaced(cfg):
    """("whole", "part" or "", [what the page says about it]). Whole: every table gives way in every area. A table of which something stays never makes the source "whole"."""
    here = {(a, t): RULES.get((cfg["id"], a, t), []) for a in cfg["areas"] for t in cfg["tables"]}
    how = "whole" if all(any(map(editions.whole, rs)) for rs in here.values()) else "part" if any(here.values()) else ""
    kept = {}
    for (a, t), rules in here.items():
        for r in rules:
            k = kept.setdefault(json.dumps(r, sort_keys=True), {"else": r["id"], "rows": r.get("kept", ""), "columns": r.get("columns", []), "tables": [], "areas": []})
            for name, x in (("tables", t), ("areas", a)):
                if x not in k[name]: k[name].append(x)
    for k in kept.values():  # only where it is not all of the source
        if len(k["tables"]) == len(cfg["tables"]): k["tables"] = []
        if len(k["areas"]) == len(cfg["areas"]): k["areas"] = []
    return how, [{x: v for x, v in k.items() if v} for k in kept.values()] if how == "part" else []


def left_out(source, table):
    """[(area, SQL for its rows)] that a release leaves out of a table, by `leave_out` in rst/release_known.yaml or because a newer source has them. What MADE has is gone from the file already."""
    out = [(k["area"], k.get("rows") or "true") for k in release.known_of(REPO, "leave_out") if (k["source"], k["theme"]) == (source, table)]
    for (s, a, t), rules in RULES.items():
        if (s, t) == (source, table) and (s, a, t) not in MADE:
            out += [(a, "true")] if any(map(editions.whole, rules)) else [(a, f"not coalesce(({r['keep']}), false)") for r in rules]
    return out


def stays(source, table):
    """SQL for the rows of a table that are released."""
    return " and ".join(["true", *(f"not coalesce(area = {lit(a)} and ({rows}), false)" for a, rows in left_out(source, table))])


def totals(con, out, cfg):
    """Rows and km per table, each line once where that was worked out, without the rows that a release leaves out. A table of which nothing stays is not named."""
    stats, found = json.loads((out / "stats.json").read_text())["by_area"], {}
    for t in cfg["tables"]:
        areas = [a for a in cfg["areas"] if t in stats.get(a, {})]
        once, rows, km = all("ok_km_once" in stats[a][t] for a in areas), 0, 0
        for a in areas:
            s, rules, path = stats[a][t], RULES.get((cfg["id"], a, t), []), table_of(cfg["id"], out, t, a)
            if any(map(editions.whole, rules)): continue
            if rules:  # measured on the rows that stay, as rst.release does: each line once
                part = release.rows_of(path, stays(cfg["id"], t))
                n, whole = con.execute(f"select count(*), {'0' if once or not s['ok_km'] else 'coalesce(sum(length_source_m), 0) / 1000'} from {part} where {release.value_in(con, part, t)} is not null").fetchone()
                rows, km = rows + n, km + release.drawn_part(con, part, t, once).get("ok_km_once", whole)
                continue
            half = release.road_per_line(REPO, cfg["id"]) if t == "road_attributes" else "1"
            if half != "1":  # both carriageways are drawn: km of road, as in the release's index
                rows, km = rows + s["ok_rows"], km + release.road_of(con, release.rows_of(path, stays(cfg["id"], t)), once, half)
                continue
            less = [con.execute(f"select count(*), coalesce(sum({'length_m' if once else 'length_source_m'}), 0) / 1000 from read_parquet({lit(path)}) where {x}").fetchone() for b, x in left_out(cfg["id"], t) if a == b]
            emptied = 0
            if t == "road_attributes" and set(overture_form.NO_LANE_COUNT) & set(s.get("flags", {})):  # rows whose only value is a number of lanes that a release leaves out; they are the other side of a road, so no km go
                part = release.rows_of(path, stays(cfg["id"], t))
                emptied = con.execute(f"select count(*) from {part} where {release.value_in(con, part, t, as_converted=True)} is not null and {release.value_in(con, part, t)} is null").fetchone()[0]
            rows, km = rows + s["ok_rows"] - emptied - sum(n for n, _ in less), km + s["ok_km_once" if once and s.get("ok_geom_km", 1) else "ok_km"] - sum(k for _, k in less)  # without lines, as points with a length from the agency, there is nothing to count once
        if rows or not any(RULES.get((cfg["id"], a, t)) for a in cfg["areas"]):
            found[t] = {"rows": rows, "km": max(round(km), int(km > 0)) if any(RULES.get((cfg["id"], a, t)) for a in areas) else round(km)}
    return found


def years(con, out, cfg):
    """First and last year of the traffic values, as the publisher gives them; None where no row has one."""
    if "traffic" not in cfg["tables"]: return None
    first, last = con.execute(f"select min(year), max(year) from read_parquet({[str(table_of(cfg['id'], out, 'traffic', a)) for a in cfg['areas']]}, union_by_name=true) where aadt is not null and {stays(cfg['id'], 'traffic')}").fetchone()
    return [first, last] if first else None


SAYS = {"statutory_default": "general rule", "unknown": "not stated"}


def kinds(con, out, cfg):
    """(what the agency says about its values, what our tests found), for each table: km by kind, or rows where no row has a length. The two stay apart: a value can be called posted and look wrong to us.
    That a volume of HPMS was given to a group of roads is inferred (rst/grouped.py); the agency says nothing."""
    says, found = {}, {}
    for t, value in (("speed_limits", "speed_limit_kmh"), ("speed_limit_areas", "speed_limit_kmh"), ("traffic", "aadt"), ("observed_speeds", "mean_speed_kmh")):
        files = [str(f) for a in cfg["areas"] if (f := table_of(cfg["id"], out, t, a)).exists()] if t in cfg["tables"] else []
        flag = lambda name: f"coalesce(list_contains(flags, '{name}'), false)"
        rows = files and con.execute(f"""select basis, {flag('suspected_class_default')}, {flag('given_to_group')}, count(*), coalesce(sum(length_m), 0) / 1000
            from read_parquet({files}, union_by_name=true) where {value} is not null and {stays(cfg["id"], t)} group by 1, 2, 3""").fetchall()
        if rows:
            by, said, ours = 4 if sum(r[4] for r in rows) else 3, collections.Counter(), collections.Counter()
            for r in rows:
                said["not stated" if r[2] else SAYS.get(r[0], r[0])] += r[by]
                if r[2]: ours["grouped"] += r[by]
                elif r[1] and r[0] in ("posted", "unknown"): ours["filled"] += r[by]
            says[t], found[t] = ({k: round(v, 1) for k, v in sorted(c.items())} for c in (said, ours))
    return says, {t: c for t, c in found.items() if c}


HOME = zoneinfo.ZoneInfo("America/Chicago")


def here(utc):
    """The day in US Central time, so that no visitor in the US reads a date that has not come yet."""
    return datetime.datetime.fromisoformat(utc).astimezone(HOME).date().isoformat()


def day(text):
    """The day in a server's date, in either of the two ways servers write it."""
    if not text: return ""
    return text[:10] if text[:4].isdigit() else email.utils.parsedate_to_datetime(text).date().isoformat()


def sources(temp):
    """temp: a folder for tables of which the rules leave only a part."""
    cat, found, go, con, now = provenance.catalogue(REPO), {}, {}, connect(), taken()
    cfgs = [provenance.config(p) for p in sorted(REPO.glob("pipelines/*.yaml")) if not p.name.startswith(".")]
    names, said = {c["id"]: licenses.of(provenance.records_of(c, cat)[1]) for c in cfgs}, licenses.decisions()
    ours, given = licenses.handed_out(names, taken(), said), taken()
    theirs = {r["id"] for c in cfgs if c["id"] in given for r in provenance.records_of(c, cat)[1]}  # a file of the edition has given way only to what the edition hands out too, not to all that the page lists
    for cfg in cfgs:
        _, records = provenance.records_of(cfg, cat)
        record_of = (lambda a, cfg=cfg: cat[provenance.area_id(cfg, a)]) if cfg.get("collection") else (lambda a, r=records[0]: r)
        raw, out = provenance.raw_folder(cfg, DATA), DATA / "out" / cfg["id"]
        bad = provenance.publish_problems(cfg, record_of, records, raw, out)[0]
        entry = {"passes": not bad, "why": sorted({kind(b) for b in bad})}
        if not bad:
            barred = licenses.out_for(names[cfg["id"]], said, ours) if cfg["id"] in now else ""
            if cfg["id"] in now and not barred: go |= {r["id"]: release.OPEN for r in records}  # a later source replaces nothing yet
            else: entry |= {"later": True} | ({"license": barred} if barred else {})
        found[cfg["id"]] = entry
        print(cfg["id"], "passes" if not bad else entry["why"], *(b[:160] for b in bad if kind(b) == "technical"), sep="  ", flush=True)
    for cfg in cfgs:  # as rst.release does: a table that a newer edition replaces is not released, or only a part of it
        e, raw, out = found[cfg["id"]], provenance.raw_folder(cfg, DATA), DATA / "out" / cfg["id"]
        if e["passes"]:
            taken_over(con, cfg, lambda a: cat[provenance.area_id(cfg, a)], out, go if cfg["id"] not in given else {r: g for r, g in go.items() if r in theirs}, temp)
            states = [json.loads((raw / a / "state.json").read_text()) for a in cfg["areas"]]
            says, found_out = kinds(con, out, cfg)
            how, kept = replaced(cfg)
            e |= {"areas": list(cfg["areas"]), "tables": totals(con, out, cfg), "years": years(con, out, cfg), "kinds": says, "tests": found_out, "modified": max(day(s.get("source_modified")) for s in states), "fetched_on": here(max(s["retrieved_at"] for s in states)),
                  "records": [r["id"] for r in provenance.records_of(cfg, cat)[1]], "replaced": how} | ({"kept": kept} if kept else {})
    return found


def us_states():
    """Km by state, without the other side of divided roads and unbuilt roads, as in areas/coverage.csv, which has the totals of the country.
    Limits that look filled in by road class, and volumes given to a group of roads, stand apart.
    Limits that a release leaves out are counted all the same: where 2024 replaces them (Maine, Wisconsin), the country's total has these km under 2025, and NOT_2025 names the states where it does not."""
    con, folder = connect(), DATA / "out" / HPMS
    q = lambda table, value, where, keep="true": dict(con.execute(
        f"select area, sum(length_source_m) / 1000 from read_parquet({lit(folder / table / 'US-*.parquet')}, union_by_name=true) where {value} is not null and {where} and {keep} group by 1").fetchall())
    side = "not list_has_any(flags, ['non_inventory_direction', 'unbuilt'])"
    real = q("speed_limits", "speed_limit_kmh", f"{side} and not list_contains(flags, 'suspected_class_default')")
    every, volumes = q("speed_limits", "speed_limit_kmh", side), q("traffic", "aadt", side, stays(HPMS, "traffic"))
    grouped = q("traffic", "aadt", f"{side} and list_contains(flags, 'given_to_group')", stays(HPMS, "traffic"))  # rst/grouped.py
    out = {a: {"limits_real": 0 if a in NOT_2025 else round(real.get(a, 0)), "limits_default": 0 if a in NOT_2025 else round(every[a] - real.get(a, 0)),
               "volumes": round(volumes.get(a, 0) - grouped.get(a, 0)), "volumes_grouped": round(grouped.get(a, 0))} for a in sorted(every)}
    if general_limits.live():
        may = q("speed_limits", "speed_limit_kmh", f"{side} and not list_contains(flags, 'suspected_class_default') and list_contains(flags, 'may_be_general_limit')")
        with_general(out, {a: 0 if a in NOT_2025 else general_limits.effect()[HPMS, a][0] if a in general_limits.REPLACED else round(may.get(a, 0)) for a in out})
    return out


def with_general(states, may):
    """Writes into `states` the km of real limits that may be only the state's general rule. How they count is up to LIVE in rst/general_limits.py: beside, or left out but for those that another open source has too."""
    known = {a: elsewhere for (source, a), (_, elsewhere) in general_limits.effect().items() if source == HPMS}
    for a, km in may.items():
        states[a]["limits_may_be_general"] = km
        if general_limits.LIVE == "left_out":
            less = max(km - known.get(a, 0), 0)
            states[a] |= {"limits_real": states[a]["limits_real"] - less, "limits_default": states[a]["limits_default"] + less}


def general_rule(states):
    """What the snapshot says about the switch: nothing while it is off, else how it stands and the km of all states: HPMS 2025 from `states`, what HPMS 2024 adds from areas/general_limits_effect.csv."""
    if not general_limits.live(): return {}
    return {"general_rule": {"switch": general_limits.LIVE, "km": sum(h["limits_may_be_general"] for h in states.values()) + sum(km for (source, _), (km, _) in general_limits.effect().items() if source != HPMS)}}


def barred(doc, names, said, ours):
    """{id of a listed source whose license licenses.csv keeps out: what changes in its entry, in the words of sources()}."""
    return {i: {"later": True, "license": why} for i in figures.included(doc)[0] if (why := licenses.out_for(names[i], said, ours))}


def on_hold(records, before, named=()):
    """The listed sources with a hold that was not there `before`, or that are `named`, and {id: reason} of all others that do not pass by their license now. records, before: {id: its records in the catalogue}, now and when the snapshot was made."""
    held = lambda found, i: any(r["license"].get("hold") for r in found.get(i, ()))
    if wrong := [i for i in named if not held(records, i)]: sys.exit(f"STOPPED, snapshot.json is as it was: not on the page, or without a hold: {', '.join(wrong)}")
    goes = sorted(i for i in records if held(records, i) and (i in named or not held(before, i)))
    return goes, {i: "; ".join(bad) for i, rs in sorted(records.items()) if i not in goes and (bad := [b for r in rs for b in provenance.licence_problems(r)])}


def kept_back(doc, given):
    """{id of a listed source that the edition does not hand out: what changes in its entry, in the words of sources()}. given: the ids that it does."""
    return {i: {"later": True} for i in figures.included(doc)[0] if i not in given}


def by_list():
    path = HERE / "snapshot.json"; doc = json.loads(path.read_text(encoding="utf-8")); gone = kept_back(doc, taken())
    leave(doc, gone)
    if gone: path.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(gone)} sources leave the page, {len(figures.included(doc)[0])} stay: {', '.join(sorted(gone)) or 'none'}")


def leave(doc, gone):
    """Takes the sources out of doc. gone: {id: what changes in its entry, or None: it does not pass, for a hold}. Stops where such a source has taken the place of another one, for then the tables have to be read again."""
    records = {r for i in gone for r in doc["sources"][i]["records"]}
    if behind := sorted({f"{i} behind {k['else']}" for i, e in doc["sources"].items() if i not in gone for k in e.get("kept") or () if k["else"] in records}):
        sys.exit(f"STOPPED, snapshot.json is as it was: {', '.join(behind)}. Run it without --licenses")
    for i, new in gone.items(): doc["sources"][i] = doc["sources"][i] | new if new else {"passes": False, "why": ["hold"]}


def losses(old, new):
    """{id of a listed source: what it had in the old snapshot and has no more}."""
    before, after, out = figures.included(old)[0], figures.included(new)[0], {}
    for i, e in before.items():
        now, said = after.get(i), []
        if not now:
            e = new["sources"].get(i, {})
            said = ["gone from the list: " + ("no pipeline any more" if not e else "its license is decided: no" if e.get("license") == "no" else "nobody has decided on its license" if e.get("license") else "not open in the edition's list" if e.get("later") else "replaced by a newer edition" if e.get("replaced") == "whole" else "no rows" if e["passes"] else "publish-check says " + ", ".join(e["why"]))]
        else:
            if lost := sorted(set(e["areas"]) - set(now["areas"])): said.append("lost " + ", ".join(lost))
            for t, had in e["tables"].items():
                for unit in ("rows", "km"):
                    if (has := now["tables"].get(t, {}).get(unit, 0)) < 0.9 * had[unit]: said.append(f"{t}: {has:,} {unit}, had {had[unit]:,}")
        if said: out[i] = "; ".join(said)
    return out


def sums(doc, ledger=None):
    """What does not add up: the US states, from HPMS on the disk, against the country in areas/coverage.csv. The same bounds as in check.py."""
    led, rows = figures.places(doc, figures.included(doc)[1], ledger or figures.LEDGER)
    states, out = figures.states(doc, led), []
    for th in figures.THEMES:
        for part, name, bound in (("km", "", 0.002), ("other", ", not counted", 0.02)):
            parts, whole = sum(s[th][part] for s in states.values()), rows["US"][th][part]
            if abs(parts - whole) > bound * whole: out.append(f"US {th}{name}: the states add up to {parts:,} km, the country has {whole:,}")
    if general_limits.live():  # the flag as it stands in the tables, against what was measured before it was there
        parts, whole = sum(h["limits_may_be_general"] for h in doc["us_states"].values()), sum(km for (source, _), (km, _) in general_limits.effect().items() if source == HPMS)
        if abs(parts - whole) > 0.002 * whole: out.append(f"US limits that may be the general rule: the tables have {parts:,} km with the flag, areas/general_limits_effect.csv {whole:,}; are {HPMS} and 2024 converted since the switch?")
    return out


def catalogue_at(commit):
    """The catalogue as it was in a commit."""
    with tempfile.TemporaryDirectory(prefix="catalogue-") as temp:
        files = subprocess.run(["git", "archive", commit, "sources"], cwd=REPO, check=True, capture_output=True).stdout
        subprocess.run(["tar", "-x", "-C", temp], input=files, check=True)
        return provenance.catalogue(pathlib.Path(temp))


def by_license(named):
    path, cat, said = HERE / "snapshot.json", provenance.catalogue(REPO), licenses.decisions()
    doc = json.loads(path.read_text(encoding="utf-8"))
    then, configs = catalogue_at(doc["commit"]), {i: provenance.config(REPO / "pipelines" / f"{i}.yaml") for i in figures.included(doc)[0]}
    names = {i: licenses.of(provenance.records_of(cfg, cat)[1]) for i, cfg in configs.items()}
    records = {i: provenance.records_of(cfg, cat)[1] for i, cfg in configs.items()}
    held, others = on_hold(records, {i: [then[r["id"]] for r in rs if r["id"] in then] for i, rs in records.items()}, named)
    gone = dict.fromkeys(held) | barred(doc, names, said, licenses.handed_out(names, taken() & set(names), said))
    leave(doc, gone)
    if gone: path.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(gone)} sources leave the page: {', '.join(sorted(gone)) or 'none'}")
    for i, why in others.items():
        if i not in gone: print(f"stays, though it does not pass any more: {i}: {why[:200]}")


if __name__ == "__main__":
    if "--handed-out" in sys.argv: sys.exit(by_list())
    if "--licenses" in sys.argv:
        sys.exit(by_license([b for a, b in zip(sys.argv, sys.argv[1:]) if a == "--hold"]))
    if not DATA.is_dir():
        sys.exit(f"{DATA} does not exist; is the disk mounted?")
    accepted = {b for a, b in zip(sys.argv, sys.argv[1:]) if a == "--accept"}
    with tempfile.TemporaryDirectory(prefix="snapshot-") as temp:
        states, found = us_states(), sources(temp)
    doc = {"made_on": datetime.datetime.now(HOME).date().isoformat(), "commit": provenance.commit(REPO), "license_rule": licenses.RULE, "us_states": states, "sources": found}
    path = HERE / "snapshot.json"
    doc |= general_rule(states)
    lost = losses(json.loads(path.read_text(encoding="utf-8")), doc) if path.exists() else {}
    accepted |= {i for i in lost if found.get(i, {}).get("license")}  # licenses.csv has the decision, with a name and a day, or RULE was put on
    wrong = [f"{i}: {what}" for i, what in lost.items() if i not in accepted] + sums(doc, TODAY)
    print("\n".join(f"accepted: {i}: {what}" for i, what in lost.items() if i in accepted))
    if "--out" in sys.argv:
        folder = pathlib.Path(sys.argv[sys.argv.index("--out") + 1])
        (folder / "losses.txt").write_text("".join(f"{x}\n" for x in wrong), encoding="utf-8")
        (folder / "snapshot.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        sys.exit(print(f"{len(figures.included(doc)[0])} sources on the page; {len(wrong)} lines to look at in {folder}/losses.txt"))
    if wrong:
        sys.exit("\n".join(["STOPPED, snapshot.json is as it was:", *wrong, "Is somebody converting on this disk? Then wait. If a source is meant to go or shrink: --accept <id>."]))
    if "--look" not in sys.argv:
        new = path.with_suffix(".new")
        new.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        new.replace(path)
        shutil.copyfile(TODAY, figures.LEDGER)
        shutil.copyfile(REPO / "areas/attributes.csv", figures.ATTRIBUTE_LEDGER)
    print("fine, " + ("nothing written" if "--look" in sys.argv else "written"))
    print(collections.Counter("passes" if e["passes"] else "+".join(e["why"]) for e in found.values()))
