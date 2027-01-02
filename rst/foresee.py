"""What the check of an edition will say of its tables, before the edition is built. `rst.release ready` calls it.

It lays every table out as the build does (release.lay_out), writes none of them, and asks of the rows what the check asks, with the check's own functions:
- an odd jump against the edition before, a reason in release_known.yaml that fits nothing, a table that is gone without a reason (edition_jumps.py)
- row keys that are lost though the publisher's files are the same
- a table converted by code that was not committed
- lanes that cannot be shown to be right (opposite_lanes.py), and km that do not add up (release.odd_sums)
- an entry of release_known.yaml without a reason

For what a person may answer there, to_fill() has the line ready, with an empty reason. An empty reason fails, here and in the check. The check stays the last word: it reads the files that go out. What only it sees: texts in the rows and papers,
shapes outside their country, the size of a file, and whether what was written can be read.

What was found of a table is kept in <folder>/ahead/, one file for each area of a source, and holds until something changes that it depends on: the converted table, the edition before, a rule, the papers, or any program in rst/. A new reason in
release_known.yaml changes none of it, so the second run takes minutes where the first took long. The files can be deleted at any time."""
import hashlib, json, math, os, tempfile, pathlib

import duckdb, yaml

from . import edition_jumps, hpms_years, opposite_lanes, provenance, row_key, rules_file, side_by_side

KEPT = "ahead"
JUDGED = ("edition_jumps", "keys", "own_lanes", "apart", "thin", "places", "texts", "rows")  # lists of release_known.yaml that say what may stay: they change no table
HPMS = {i for theme in hpms_years.SOURCES for i in hpms_years.SOURCES[theme].values()} | set(hpms_years.FILLS)  # which rows of one of these count depends on the others


def reason(k):
    return str(k.get("reason") or "").strip()


def without_reason(known):
    """The entries of release_known.yaml that nobody has written a reason for: what `ready` proposes has an empty one, which must not pass."""
    needs = ("edition_jumps", "keys", "own_lanes")  # in the other lists an entry can do without
    return [f"release_known.yaml, {kind}, {' '.join(str(k[x]) for x in ('source', 'area', 'theme') if x in k)}: no reason"
            for kind, entries in known.items() if isinstance(entries, list) for k in entries if isinstance(k, dict) and (kind in needs or "reason" in k) and not reason(k)]


# ---- jobs

def look(w, p):
    """A job in the place of release.lay_out(): what the check will say of one area of a source. `wrong` says why it could not be laid out."""
    from . import release  # which imports this module
    found = {"source": p["source"], "area": p["area"], "index": [], "signs": [], "keys": [], "lanes": [], "uncommitted": [], "raw": {}, "ruled": [], "wrong": None}
    try:
        given = release.lay_out(w, p | {"ahead": lambda *x: look_at(found, *x)})
        found["ruled"] = [[*k, text] for k, text in given["ruled"].items()]
    except (Exception, SystemExit) as e:
        text = side_by_side.message(e)
        return found | {"wrong": text if p["source"] in text else f"{p['source']}, {p['area']}: {text}"}
    finally:
        w.con.execute("drop table if exists key_changes; drop table if exists ahead_")  # the next table begins anew
    if p["save"]:
        for old in p["save"].parent.glob(f"{p['source']}.{p['area']}.*.json"):
            old.unlink(missing_ok=True)
        part = p["save"].with_suffix(".part")
        part.write_text(json.dumps(found, ensure_ascii=False, default=str), encoding="utf-8")
        os.replace(part, p["save"])
    return found


def look_at(found, w, p, t, part, place, files, old, same, pulled):
    """Called by lay_out() for each part of a table, when its rows, keys and figures are known and nothing is written."""
    from . import release
    for f in files:
        o = old[f["theme"]]
        f["found"].setdefault("bytes", 0)  # known when it is written
        r = {k: v for k, v in release.index_row(w, p, part, place, f, o, same, pulled).items() if k != "extra"}
        found["index"].append(r)
        if same:
            continue
        found["raw"][r["path"]] = [f["meta"].get("raw_sha256", ""), release.provenance.raw_files_sha256(f["meta"])]
        if release.uncommitted(f["meta"].get("rst_commit")):
            found["uncommitted"].append([p["source"], edition_jumps.area_of(r), f["theme"]])
        w.con.execute(f"create or replace temp table ahead_ as {f['sql']}")
        if f["theme"] == "road_attributes":
            found["lanes"] += [[r["path"], text] for text in opposite_lanes.problems(w.con, None, src="ahead_")]
            if n := release.total_of_both(w, None, "ahead_"):
                found["lanes"].append([r["path"], f"{n} rows; {release.LACKS_TOTAL}"])
        if not o or o["fingerprint"] == r["fingerprint"] or o["path"] in {x["path"] for x in w.off}:
            continue
        if r["change"] == "same_rows":  # nothing can have jumped
            found["signs"].append([r["path"], []])
            continue
        release.at_hand(w.con, w.target, [o])
        name = (r["id"], edition_jumps.area_of(r), r["theme"])
        without = edition_jumps.left_home({"leave_out": release.known_of(w.repo, "leave_out")}).get(name)
        found["signs"].append([r["path"], edition_jumps.compared(w.con, w.target, o, r, without, edition_jumps.last_year(w.edition), "ahead_")])
        if release.with_keys([o]):
            try:
                found["keys"].append([r["path"], *release.keys_counted(w.con, edition_jumps.place(w.target, o), "ahead_", "none" not in (o["shape"], r["shape"]))])
            except duckdb.Error as e:
                raise SystemExit(f"{o['path']} cannot be read: {str(e).splitlines()[0]}")


def key_of(w, p):
    """A job: a hash of all that look() depends on for this piece, or None if the piece cannot be laid out."""
    from . import release
    try:
        t = release.told(w, p)
    except (Exception, SystemExit):
        return None
    tables = [p["out"] / x / f"{p['area']}.parquet" for x in p["cfg"]["tables"]]
    if p["source"] in HPMS:
        tables += sorted(f for i in HPMS for f in (p["out"].parent / i).glob("*/*.parquet") if not f.name.startswith("._"))
    lists = w.repo / "rst/kept_rows" / f"{p['source']}.csv"
    state = p["raw"] / p["area"] / "state.json"
    known = {k: v for k, v in all_known(w.repo).items() if k not in JUDGED}
    before = sorted((o["path"], o["fingerprint"]) for o in w.before.values() if row_key.family(o["id"]) == row_key.family(p["rec"]["id"]))
    says = [w.edition, code(), duckdb.__version__, p["cfg"], p["rec"], p["rules"], known, before, w.off, lists.read_text(encoding="utf-8") if lists.exists() else "", getattr(t, "papers", None), getattr(t, "split", None), t.stats.get(p["area"]), state.read_text(encoding="utf-8") if state.exists() else "",
            [(str(f), s.st_size, s.st_mtime_ns) for f in tables if f.exists() for s in [f.stat()]]]
    return hashlib.sha256(json.dumps(says, sort_keys=True, default=str).encode()).hexdigest()


def code(_kept={}):
    """A hash of the programs in rst/, and of the rule for the two years of HPMS."""
    if not _kept:
        here = pathlib.Path(__file__).parent
        _kept["now"] = hashlib.sha256(b"".join(f.read_bytes() for f in [*sorted(here.glob("*.py")), hpms_years.FILE] if not f.name.startswith("._"))).hexdigest()
    return _kept["now"]


def all_known(repo):
    path = repo / "rst/release_known.yaml"
    return (rules_file.read(path) or {}) if path.exists() else {}


# ---- the whole edition

def looked(work, shared, go, pieces):
    """What look() found of every piece, in their order. What was kept of an earlier run is taken from there."""
    from . import release
    folder = shared["target"] / KEPT
    folder.mkdir(parents=True, exist_ok=True)
    keys = work.values(work.each("what was looked at before", key_of, pieces, lambda p: p["bytes"], lambda p: f"{p['source']} {p['area']}"))
    out, todo = [None] * len(pieces), []
    for n, (p, key) in enumerate(zip(pieces, keys)):
        p["save"] = folder / f"{p['source']}.{p['area']}.{key[:16]}.json" if key else None
        if key and p["save"].exists():
            out[n] = json.loads(p["save"].read_text(encoding="utf-8"))
        else:
            todo.append(n)
    print(f"held against the edition before: {len(todo)} of {len(pieces)} areas; the others are as they were when they were looked at last", flush=True)
    if todo:
        asked = {pieces[n]["source"] for n in todo}
        asked |= HPMS if asked & HPMS else set()
        with tempfile.TemporaryDirectory() as aside:
            for n, found in zip(todo, release.lay_out_all(work, [s for s in go if s["cfg"]["id"] in asked], [pieces[n] for n in todo], pathlib.Path(aside), how=look)[2]):
                out[n] = found
    return out


def judged(shared, found, only):
    """([what the check would say], {list of release_known.yaml: [lines that a person may complete]}) from what looked() gave."""
    from . import release
    repo, edition, known = shared["repo"], shared["edition"], all_known(shared["repo"])
    dark = {f["source"] for f in found if f["wrong"]}  # nothing can be said of what could not be laid out, nor of the reasons for it
    lit_ = [f for f in found if f["source"] not in dark]
    index, before = [r for f in lit_ for r in f["index"]], {k: r for k, r in shared["before"].items() if r["id"] not in dark}
    signs, raw = {path: [tuple(s) for s in x] for f in lit_ for path, x in f["signs"]}, release.raw_files(shared["target"]) | {k: v for f in lit_ for k, v in f["raw"].items()}
    ruled = {tuple(x[:3]): x[3] for f in lit_ for x in f["ruled"]}
    gone = release.gone_since(repo, edition, before, index, ruled, shared["off"], only)
    mine = known | {"edition_jumps": [k for k in known.get("edition_jumps") or [] if k["source"] not in dark]}
    wrong, lines = [f"{f['wrong']}" for f in found if f["wrong"]], {}
    wrong += [f"{i} {area} {theme}: converted by code that was not committed; commit it and convert the source again" for f in lit_ for i, area, theme in f["uncommitted"]]
    waits = {(kind, k["source"], k.get("area"), k.get("theme"), s) for kind in ("edition_jumps", "keys", "own_lanes") for k in known.get(kind) or [] if not reason(k) and str(k.get("edition", edition)) == edition for s in k.get("signs", [None])}

    def line(kind, comment, **of):
        if kind not in ("edition_jumps", "keys", "own_lanes") or (kind, of["source"], of.get("area"), of.get("theme"), None) not in waits:
            if not any(x.startswith(entry(of) + "  # ") for x in lines.get(kind, [])):  # one line is enough for a source whose twelve provinces have the same
                lines.setdefault(kind, []).append(entry(of) + f"  # {comment}")
    if before:
        ask = None, shared["target"], index, list(before.values()), edition, release.with_gone(mine, gone)
        each = {"each": lambda pairs: [signs[r["path"]] for _, r, *_ in pairs]}
        bad, _ = edition_jumps.problems(*ask, **each)
        wrong += bad
        open_ = {}
        for i, area, theme, sign, text in edition_jumps.look(*ask, **each):
            if f"{i} {area} {theme}, {sign}: {text}" in bad and ("edition_jumps", i, area, theme, sign) not in waits:
                open_.setdefault((i, area, theme), []).append((sign, text))
        for (i, area, theme), x in open_.items():
            if [s for s, _ in x] != ["unread"]:
                line("edition_jumps", "; ".join(f"{s}: {text}" for s, text in x), edition=edition, source=i, area=area, theme=theme, signs=list(dict.fromkeys(s for s, _ in x)))
        rows, past, fine = {r["path"]: r for r in index}, {edition_jumps.key(o): o for o in before.values()}, release.keys_known(known, edition)
        for path, *counted in (k for f in lit_ for k in f["keys"]):
            r = rows[path]
            name, same = (r["id"], edition_jumps.area_of(r), r["theme"]), release.files_same(past[edition_jumps.key(r)], r, raw)
            wrong += release.keys_judged(path, counted, same, name in fine)
            if lost := release.keys_judged(path, [*counted[:3], 0], same, name in fine):  # keys that stand elsewhere now are a fault, whatever anybody writes
                line("keys", lost[0].removeprefix(f"{path}: "), edition=edition, **dict(zip(("source", "area", "theme"), name)))
        named = {(i, area, theme) for i, area, theme in open_}
        wrong += [f"{g['path']}: gone without a reason" for g in gone if not (g["reason"] or "").strip() and (g["id"], edition_jumps.area_of(g), g["theme"]) not in named]
    for path, text in (x for f in lit_ for x in f["lanes"]):
        i = path.split("/")[-2]
        if not opposite_lanes.answered(text, i, known):
            wrong.append(f"{path}: {text}")
            if opposite_lanes.TOO_FEW in text:
                line("own_lanes", text, source=i)
    wide, above, below = release.odd_sums(index, known)
    wrong += [*wide, *above, *below]
    for x in wide:
        times = x.partition(" times;")[0].rpartition(" ")[2] if " times;" in x else "1"
        line("apart", x.partition(": ")[2], source=x.split(": ")[0].split("/")[-2], times=math.ceil(float(times) * 20) / 20)
    for x in below:
        line("thin", x.partition(": ")[2], source=x.split(": ")[0].split("/")[-2], columns=[x.partition(": ")[2].partition(" has ")[0]])
    wrong += without_reason(known | {"edition_jumps": [k for k in known.get("edition_jumps") or [] if k.get("reason") or str(k["edition"]) != edition]})  # problems() has named the others
    return list(dict.fromkeys(wrong)), {k: list(dict.fromkeys(v)) for k, v in lines.items()}


def entry(of):
    """An entry of release_known.yaml on one line, with an empty reason."""
    def text(v):
        if isinstance(v, list):
            return f"[{', '.join(map(text, v))}]"
        return str(v) if not isinstance(v, str) or yaml.safe_load(v) == v and not set(v) & set(",[]{}:#&*!|>'\"%@`") else json.dumps(v, ensure_ascii=False)  # NO is Norway and would be read as `false`
    return "  - {" + ", ".join(f"{k}: {text(v)}" for k, v in of.items()) + ', reason: ""}'


def to_fill(lines):
    """For the log: the lines that go into release_known.yaml once somebody has looked, each under the name of its list."""
    return "" if not lines else ("\nFOR rst/release_known.yaml. Look at each one: a fault is mended, and only what is right gets a reason, in words for the public. As long as a reason is empty, `ready` and `check` stop. The words after # may stay or go.\n"
                                 + "\n".join(x for kind, v in lines.items() for x in (f"{kind}:", *v)))
