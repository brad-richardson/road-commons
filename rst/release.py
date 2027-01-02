"""uv run python -m rst.release build <folder> --edition 2026-12   lay out everything that may be published
uv run python -m rst.release build <folder> --edition 2026-12 --only rst/release_first_batch.csv   lay out a chosen part
uv run python -m rst.release build <folder> --edition 2027-01 --previous 2026-12   the next edition: what did not change is taken over as it is
uv run python -m rst.release plan next.csv --earlier rst/release_second_batch.csv   which sources go into the next edition and why the others do not; next.csv is the list for --only
uv run python -m rst.release ready <folder> --edition 2027-01 --previous 2026-12 --only next.csv --earlier next.csv   before a build: mends what needs no judgment (mend.py) and names, in one go, everything that would stop it or its check (foresee.py; --quick leaves that out); exit code 1 if something is left
uv run python -m rst.release check <folder> --edition 2026-12   look the result over; exit code 1 if something fails

RST_WORKERS says how many processes work side by side in all of these (side_by_side.py); the result is the same for any number.

build makes <folder>/<edition>/, which never changes once it is public, and <folder>/latest/, which points to it. The tables are written anew from $RST_DATA/out: the same rows in the
same order, but in the form of overture_form.py (schema version 2.0) and with the public name of the project; where another source has the same roads only a part goes in (`superseded_by` with `keep`, see
editions.py), and a very large table is split by state. --only names a CSV (source, take, reason): what does not say take = yes stays out. Beside the folder stand <edition>.not_released.csv,
what stays out and why, <edition>.commits.csv, the commit of our program behind each table, <edition>.checks.csv, and for publish_r2.py <edition>.approved.csv and, when no check failed, <edition>.files.csv. None of these is for the public. Findings that were looked into and may stay are in release_known.yaml. Nothing here uploads; publish_r2.py does.

Editions. A table has a `fingerprint` in the index: of its rows and columns as released, and the license, credit, rules and known faults in its papers, not of the dates.
A change of the form therefore sends every table that it touches out again, once. Where nothing else is new in a table, changes.csv says `same_rows` for it and not `changed` (forms_of()).
Every edition is complete: each table stands in its own folder, also one that did not change (up to 2026-12-25.0 the index pointed to the older folder for those).
If all fingerprints of a folder are those of the previous edition, its files are taken over byte for byte, tables and papers, as a hard link where the disk can do that. The index says in `last_changed_in` which edition wrote them, and
a table and its metadata.json say it themselves; in files up to 2026-12-25.0 that key is called `edition`. If one fingerprint differs, the whole folder is written, so that the papers beside a table are always its own.
Before that the rows take over the keys of the edition before (row_key.py), so --previous has to name an edition whose tables can be read, beside this one or at their public address; those that did not change have to lie beside it. row_changes.parquet has the keys that came, went, or
were carried to a row that says something else.
What is gone is no longer in the index and stays where it was, in the old edition; changes.csv names it with the reason, and the check fails without one.
The papers beside a table say what the catalogue says, unless release_papers.yaml has something else for the public; working notes do not pass the check.
What must not stay even there is on the list `withdrawn` in release_known.yaml: the index never has such a file again, and withdrawn.csv names it and its copies in other editions, in the edition and in latest/. Nothing here deletes it.
latest/ holds the newest index and SOURCES.csv and the name of the edition, and is the only thing that is ever overwritten."""
import argparse, collections, csv, datetime, hashlib, io, json, os, pathlib, re, shutil, sys, tempfile, time, types, urllib.parse, zipfile, zoneinfo

import duckdb, yaml

from . import attributes, borders, common_columns, disclaimers, edition_jumps, editions, general_limits, geoparquet, hosting, hpms_years, public_names, offline, opposite_lanes, overture_form, provenance, row_key, safely, validate
from . import foresee, mend
from . import places as on_disk, rules_file, side_by_side
from . import license_use
from .bucket import LARGEST, LAST_PARTIAL
from .convert import connect, has_join, lit

REPO = pathlib.Path(__file__).resolve().parent.parent
OPEN = "open"  # the folder of all tables, and what the column `group` says
ALIKE, LAST_ALIKE = "share-alike", "2026-12-25.0"  # the second folder of the editions up to this one, which stay as they are. Later ones have no share-alike data (DECISIONS.md, 3)
THEMES = {"speed_limits": "speed_limit", "speed_limit_areas": "speed_limit", "traffic": "aadt", "observed_speeds": "mean_speed",  # table in out/: SQL of its value
          "road_attributes": f"coalesce({', '.join(f'{a}::varchar' for a in attributes.ATTRIBUTES)})"}  # any of them
SCHEMA_VERSION = "3.0"  # of the released tables; those in out/ keep provenance's. 2.1: heavy_share_pct and count_year in the volumes. 2.2: row_key. 2.3: bbox, in tables with lines or points. 3.0: other names, for columns, flags and in the lists (public_names.py, overture_form.RENAMED)
WITHOUT_BOXES = ("1.0", "2.0", "2.1", "2.2")
ROW_KEYS = True  # the column row_key, ROW-KEY.md; on since 2026-12-23 (the owner), so the next edition sends every table out again, as any new column does
CHANGES = (f"Changed from the original: converted by Road Commons ({provenance.SITE}) to a common set of columns, many of them in the form of Overture Maps' road segments, though nothing was matched to "
           "that map; coordinates given in EPSG:4326 (reprojected where the source uses another system), and quality flags added. The publisher's own values are kept in the columns ending in _original. "
           "The publisher does not endorse this version.")
NO_WARRANTY = ("The data comes as is, without warranty of any kind. It can be wrong, incomplete or out of date. Do not rely on it for driving, navigation or safety decisions: the signs on the road apply. "
               "As far as the law allows, Road Commons and the people who work on it are not liable for any loss or damage from using the data. Each source keeps its own license, and its own disclaimer.")
NO_CONDITION = "This is a notice on our own behalf. It adds no condition to the license of any source and takes away no right that a license gives you."
OPTIONAL = {"applies_when", "geometry", "bbox", "road_width_m", "road_width_original", "road_width_unit", "width_unspecified_m", "width_unspecified_original", "width_unspecified_unit",
            "road_reserve_width_m", "road_reserve_width_original", "road_reserve_width_unit"}  # columns that a table may lack: no condition, no line, or converted before 2026-12-23, when the road width came in, or 2026-12-24, when that of the land and the one of an unnamed kind did
DOUBTFUL = "source_error_likely"  # rows with this flag stay in the tables and out of the README's summary, as do the tables under not_sound in release_known.yaml
ELSEWHERE = {"RE": ("Africa", "Réunion")}  # areas with a code of their own that road_totals.csv has no row for
NOTES = "metadata.json"
NEWS = "RELEASE-NOTES.md"  # in every edition but the first
KEYS = "row_changes.parquet"  # in every edition after one with row_key
KEYS_KEPT = 0.99  # of the rows that a table can have kept, when the publisher's files are the same as before; 1 in every table that was tried, on two computers
KEYS_FAR = 0.005  # degrees, some 500 m: a row with the key of a row further away than this is not the same stretch. Points may move 100 m, a line's ends 10 m
REPO_URL = "https://github.com/brad-richardson/road-commons"
REPORT = REPO_URL + "/issues"  # where users report a fault. No email address, decided for the project
NOT_SET = hosting.NOT_SET
FACTS = ("info_page", "download_page", "last_pulled", "source_updated", "update_frequency", "terms_checked", "format", "schema_version")  # as in the website's sources.csv
INDEX = ("path", "country_name", "country", "state", "state_name", "continent", "id", "theme", "title", "publisher", "license", "license_name", "license_url", "attribution", "osm_import", *FACTS, "edition", "last_changed_in", "rows",
         "rows_with_value", "km", "km_once", "km_doubtful", "km_left_out", "shape", "columns", "basis", "attributes", "flags", "bytes", "sha256", "fingerprint", "url")
BRITISH = r"(?i)\b(?:" + "|".join(provenance.SPELLING) + r")\b"
PRIVATE = {  # what must not stand in any published text, by name of the fault
    "local path": r"/Users/|/Volumes/|/private/|(?:^|[^\w./-])/mnt/\w|(?:^|[^\w.])/home/\w|file:/|\b[A-Z]:\\",
    "email address": r"[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,}\b",
    "key or token": r"(?i:[?&$](?:app_?)?(?:token|api_?key|key|secret|password|sig|signature)=)|\b(?:ghp_|github_pat_|AKIA|sk-|xox[bp]-|MLY\|)\w{8}|(?i:bearer )[\w-]{16}"}
GROUPED = "given_to_group"  # rst/grouped.py
OTHER_SIDE = ["non_inventory_direction", "unbuilt"]
NO_ROAD = "coalesce(road_type = 'unbuilt' or list_has_any(flags, ['unbuilt', 'ferry']), false)"  # not built yet, or a ferry line: rows of the table, in no sum of road
ONCE = "coalesce(list_contains(flags, 'second_side'), false)"  # the same line a second time, for the other direction: not even in `km`. `km_once` knows by itself
MADE_UP = r"(?i)\bexample\.(?:org|com|net)\b"  # an address that somebody forgot to replace
WORKING = (r"(?i)search (?:result|summary|excerpt)|could not be (?:opened|read)|\b(?:the|our) pipeline\b|another project|\bwas(?: not)? read\b|\bread twice\b|\b(?:not|never|to be) (?:yet )?(?:to be )?converted\b"
           r"|\bwe have not\b|\b(?:was|were) not (?:looked|checked|compared|tested)|\bnot (?:looked (?:at|into|up)|compared)\b|\bour (?:own )?(?:first copy|scripts?|programs?|tools?|check)\b|\bscripts?\b(?! *=)|\brst/|_by_state\b"
           r"|state table|robots\.txt|left out of releases|\bby a person\b|\ba person downloaded\b|\bnot used:|\bnot in this batch\b|\btodo\b")  # how we worked, which no reader of a release needs: say what is not known instead
INTERNAL = r"\b(?:AGENCIES|ASKS|EMAILS|COVERAGE|SCHEMA)\.md\b|\bpublish-check\b|\bhand-?back\b|\borchestrator\b|\bcoordinator\b|\bscratchpad\b|\.yaml\b|\broad-data-build\b"


def is_alike(r):
    """Whether a row of an index is a table under a share-alike license, as editions up to LAST_ALIKE have them."""
    return r.get("group") == ALIKE or license_use.share_alike(r.get("license"), r.get("license_name"))


GONE_ALIKE = ("its license is share-alike, which means that what you build from the data and publish has to carry the same license; from this release on we do not republish such data. "
              "The older releases still have the table, and it can come back if the publisher also offers a license without share-alike")


def places(repo):
    with open(repo / "areas/road_totals.csv", newline="", encoding="utf-8") as fh:
        found = {("GB" if r["country"] == "UK" else r["country"]): (r["continent"], r["name"]) for r in csv.DictReader(fh)}
    return ELSEWHERE | found


def place_of(area, where):
    """(continent, country, state), as OpenAddresses has them; `countrywide` when the area is a whole country."""
    country, _, state = area.partition("-")
    return where[country][0].lower().replace(" ", "-"), country.lower(), state.lower() or "countrywide"


def folder_of(area, source, where):
    """<continent>/<country>/<state>/<source>"""
    return "/".join((*place_of(area, where), source))


def base_of(repo):
    """The address in front of <edition>/, one setting for index, README and links."""
    return hosting.read(repo / "rst/hosting.yaml")["base"]


def state_names(repo):
    """{code of a state or province: its name}, from the list that the website uses too."""
    path = repo / "website/regions.csv"
    return {r["code"]: r["name"] for r in csv.DictReader(path.read_text(encoding="utf-8").splitlines())} if path.exists() else {}


def mark(rec):
    """A short mark of the catalogue's notes about a source."""
    return hashlib.sha256(f"{rec.get('quality_notes')}|{rec.get('coverage_notes')}".encode()).hexdigest()[:12]


def papers_of(repo):
    path = repo / "rst/release_papers.yaml"
    return {"sentences": {}, "whole": {}, "left_out": []} | (rules_file.read(path) or {} if path.exists() else {})


def stale_papers(repo, cat):
    """What in release_papers.yaml no longer fits the catalogue."""
    papers = papers_of(repo)
    out = [f"{i}: no longer in its notes: {old}" for i, pieces in papers["sentences"].items() if i in cat for old in pieces if not any(old in provenance.american(cat[i].get(k) or "") for k in ("quality_notes", "coverage_notes"))]
    return out + [f"{i}: the notes of {rec} changed (now {mark(cat[rec])}); read them, mend `whole` and write the new mark" for i, w in papers["whole"].items() for rec, old in w["of"].items() if rec in cat and mark(cat[rec]) != old]


def said_of(repo, rec, area):
    """(known faults, coverage) of a table for the public: the catalogue's notes, or what release_papers.yaml has in their place."""
    papers = papers_of(repo)
    if whole := papers["whole"].get(rec["id"]):
        return " ".join(filter(None, (whole["known_faults"], whole["areas"].get(area)))), whole["coverage"]
    out = []
    for text in (rec.get("quality_notes"), rec.get("coverage_notes")):
        text = provenance.american(text) if text else text
        for old, new in papers["sentences"].get(rec["id"], {}).items():
            text = re.sub(r"  +", " ", text.replace(old, new)).strip() if text else text
        out.append(notes(text))
    return tuple(out)


def known_of(repo, kind):
    path = repo / "rst/release_known.yaml"
    return (rules_file.read(path) or {}).get(kind) or [] if path.exists() else []


def withdrawn(repo, target, edition, previous=None):
    """[{path, withdrawn_on, reason}] of files that were public and must not be used any more, also of the copies of the same bytes in other editions, which nobody has to name. Each path has to be in an index of an older edition, or it is a typing error.
    The day is that of the first edition that names the file: the one in withdrawn.csv of the edition before, or else the day in the name of this one. `withdrawn_on` in release_known.yaml goes before both."""
    listed, before, day_ = known_of(repo, "withdrawn"), pathlib.Path(previous).with_name("withdrawn.csv") if previous else None, re.match(r"\d{4}-\d\d-\d\d(?!\d)", edition)
    first = {r["path"]: r["withdrawn_on"] for r in csv.DictReader(before.read_text(encoding="utf-8").splitlines())} if before and before.exists() else {}
    listed = [{"path": w["path"], "withdrawn_on": str(w.get("withdrawn_on") or first.get(w["path"]) or (day_[0] if day_ else "")), "reason": w["reason"]} for w in listed]
    if undated := [w["path"] for w in listed if not w["withdrawn_on"]]:
        raise SystemExit(f"withdrawn without a day, and the name {edition} has none: name the edition by its day, or give withdrawn_on: {', '.join(undated)}")
    papers = {*target.glob("*/index.csv"), *target.glob("*/withdrawn.csv")} | ({pathlib.Path(previous), pathlib.Path(previous).with_name("withdrawn.csv")} if previous else set())
    known = {}  # {path: SHA-256, if an index has it}
    for r in (r for p in papers if p.exists() for r in csv.DictReader(p.read_text(encoding="utf-8").splitlines())):
        known[r["path"]] = r.get("sha256") or known.get(r["path"])
    if not known:  # a build that knows of no older edition cannot tell
        return listed
    if strange := [w["path"] for w in listed if w["path"] not in known]:
        raise SystemExit(f"withdrawn in release_known.yaml, but in no index of an older edition here: {', '.join(strange)}")
    named = {w["path"] for w in listed}
    return listed + [{**w, "path": p} for w in listed for p, sha in sorted(known.items()) if sha and sha == known[w["path"]] and p not in named and not p.startswith(f"{edition}/")]


def unsound_tables(repo):
    return known_of(repo, "not_sound")


class Held(str):
    """The name of a temp table with the rows of a converted table."""


def rows_of(path, where="true"):
    src = path if isinstance(path, Held) else f"read_parquet({lit(path)})"
    return src if where == "true" else f"(select * from {src} where {where})"


def hold(con, name, path, where="true"):
    """The rows of a table in memory, in their order: a part is asked some 40 questions, and each would read the whole file again, a good many of them with one thread."""
    con.execute("set preserve_insertion_order=true")
    sql = f"select * from {rows_of(path, where)}"
    if has_join(con, sql):  # then the order is not kept: New South Wales, whose filter is a list of rows, came out with two halves mixed
        numbered = f"(select *, rowid as n_ from {path})" if isinstance(path, Held) else f"read_parquet({lit(path)}, file_row_number=true)"
        n = "n_" if isinstance(path, Held) else "file_row_number"
        sql = f"select * exclude ({n}) from {numbered} where {where} order by {n}"
    con.execute(f"create or replace temp table {name} as {sql}")
    return Held(name)


def rules_of(rec, area, tables, goes):
    """{table: the rules of editions.py that hold}: those whose other source goes out too. goes: the ids of the records that go."""
    return {t: found for t in tables if (found := [r for r in editions.rules(rec, area, t) if r["id"] in goes])}


def value_in(con, src, theme, as_converted=False):
    """THEMES[theme] with the columns that the table has: one that was converted before an attribute came in has none for it, and need not be converted again for that.
    A number of lanes that the release leaves out of `lane_count` is no value, unless as_converted: the keys of the rows are numbered by the table in out/, and stay as they are."""
    if theme != "road_attributes":
        return THEMES[theme]
    have = {c for c, *_ in con.execute(f"describe select * from {src}").fetchall()}
    goes_out = lambda a: a if as_converted or a != "lanes" or "flags" not in have else f"({overture_form.LANES_KEPT})"
    return f"coalesce({', '.join([f'{goes_out(a)}::varchar' for a in attributes.ATTRIBUTES if a in have] + [attributes.in_extra('width_class')] * ('extra' in have))})"  # a width only known as a class is a value too


def facts(con, path, theme, by_line, sound=True, years=None, aside=None, where="true", twice="1"):
    """Rows, km, basis and flags of one table, worked out from the file itself. by_line: km by the drawn line, as in every table that has one; else the publisher's section length.
    sound: False for a table whose values are all doubtful. years: the table that says which rows are doubtful or left to the other HPMS release, if there is one.
    aside: SQL for rows that are the other side of a divided road. They count with km_left_out, as roads not built yet and ferry lines do in every table, and in no other sum of km that are fine.
    twice: SQL for the km of road in a km of line, see road_per_line()."""
    km, src = f"if({ONCE}, 0, {'length_m' if by_line else 'length_source_m'})", rows_of(path, where)
    value = value_in(con, src, theme)
    aside = f"({NO_ROAD} or coalesce({aside}, false))" if aside else NO_ROAD
    based = "basis" if theme != "road_attributes" else "null::varchar"  # nobody says how an attribute was made
    if years:
        src = f"(select t.*, u.part from {src} t left join {years} u using (source_id, area, source_record_id))"
    def split(by, where="true"):
        return {k or "none": {"rows": n, "km": round(m or 0, 1)} for k, n, m in con.execute(
            f"select {by} k, count(*), sum({km}) / 1000 from {src} where {where} group by 1 order by 3 desc nulls last, 1").fetchall()}
    flags = common_columns.flags(con.execute(f"select any_value(source_id) from {src}").fetchone()[0]) if theme == "traffic" else "flags"  # with those of the share of heavy vehicles, as select() writes them
    rows, with_value, m = con.execute(f"select count(*), count({value}), coalesce(sum({km}) filter ({value} is not null), 0) / 1000 from {src}").fetchone()
    fine = f"{sound} and not list_contains(flags, {lit(DOUBTFUL)})" + (" and part is distinct from 'doubtful'" if years else "")
    here = "coalesce(part, 'used') not in ('other_year', 'renumbered')" if years else "true"
    here += f" and not {aside}"
    bad, other = con.execute(f"select coalesce(sum({km}) filter (not ({fine})), 0) / 1000, coalesce(sum({km}) filter ({fine} and not ({here})), 0) / 1000 from {src} where {value} is not null").fetchone()
    no_road = con.execute(f"select coalesce(sum({km}), 0) / 1000 from {src} where {value} is not null and {NO_ROAD}").fetchone()[0]
    general = con.execute(f"select coalesce(sum({km}), 0) / 1000 from {src} where {value} is not null and {fine} and {here} and list_contains(flags, 'may_be_general_limit') and not list_contains(flags, 'suspected_class_default')").fetchone()[0]
    has, once = attribute_km(con, src, km, by_line, twice) if theme == "road_attributes" else (None, None)
    return {"rows": rows, "rows_with_value": with_value, "km_general_rule": round(general, 1), "km": round(m, 1), "km_doubtful": round(bad, 1), "km_left_out": round(other, 1), "km_no_road": round(no_road, 1),
            "basis": split(based, f"{value} is not null") if based == "basis" else {}, "basis_sound": split(based, f"{value} is not null and {fine} and {here}"), "flags": split(f"unnest({overture_form.flags_out(flags)})"),
            "flags_sound": split(f"unnest({overture_form.flags_out(flags)})", f"{value} is not null and {fine} and {here}"),
            "inferred": split(based, f"{value} is not null and {fine} and {here} and list_contains(flags, 'differs_from_general_limit')"),
            "attributes": has, **({"km_once": round(once, 1)} if has is not None else {})}


def road_per_line(repo, source):
    """SQL for the km of road in a km of line of a table of attributes or volumes: less than 1 where the publisher draws both carriageways (`drawn_twice` in release_known.yaml)."""
    return " * ".join(f"if(coalesce({k.get('rows', 'true')}, false), {float(k['share'])}, 1)" for k in known_of(repo, "drawn_twice") if k["source"] == source) or "1"


def volume_km(con, src, twice):
    """Km of road with a volume, each stretch once, for a publisher who draws both carriageways of some sections (`drawn_twice`)."""
    return attributes.once(con, src, {"": f"{value_in(con, src, 'traffic')} is not null"}, twice)[""]


def attribute_km(con, src, km, by_line=False, twice="1"):
    """({attribute, by its released name: rows and km with a value, km of one side of the road, and of these km without the values that look filled in}, km of road with any attribute).
    Without drawn lines the last two of each and the whole are sums of the rows. With them each stretch counts once, in the whole and in the parts alike, so that no part is more than the whole."""
    out, rows, one_side = {}, {None: f"{value_in(con, src, 'road_attributes')} is not null"}, f"{attributes.ONE_SIDE} and not {NO_ROAD}"
    have = {c for c, *_ in con.execute(f"describe select * from {src}").fetchall()}
    for a in (a for a in attributes.ATTRIBUTES if a in have):
        b = attributes.base(a)
        there, filled_in = f"{a} is not null", f"list_has_any(flags, ['{b}_one_value', '{b}_suspected_default'])"
        if a == "lanes":  # as lane_count has it: not the total of both sides on one, but the lanes of a one-way line, with the warnings of the column they come from
            there, sides = f"({overture_form.LANES}) is not null", [f"lanes_{d}_{x}" for d in ("forward", "backward") for x in ("one_value", "suspected_default")]
            filled_in = f"({filled_in} or lanes is null and list_has_any(flags, {sides}))"
        n, m = con.execute(f"select count(*), coalesce(sum({km}), 0) / 1000 from {src} where {there}").fetchone()
        if n:
            name = overture_form.RENAMED.get(a, a)
            out[name] = {"rows": n, "km": round(m, 1)}
            rows |= {(name, "km_one_side"): there, (name, "km_not_suspected"): f"{there} and not {filled_in}"}
    if by_line:
        found = attributes.once(con, f"(select * from {src} where {one_side} and not {ONCE})", rows, twice)
    else:
        found = dict(zip(rows, con.execute(f"select {', '.join(f'coalesce(sum({km} * {twice}) filter ({one_side} and {x}), 0) / 1000' for x in rows.values())} from {src}").fetchone()))
    for (name, k), m in list(found.items())[1:]:
        out[name][k] = round(m, 1)
    return out, found[None]


def road_of(con, src, by_line, twice="1"):
    """Km of road in a table of attributes: one side of divided roads, each stretch once."""
    return attribute_km(con, src, f"if({ONCE}, 0, {'length_m' if by_line else 'length_source_m'})", by_line, twice)[1]


def columns_of(con, path):
    return [(c, t) for c, t, *_ in con.execute(f"describe select * from read_parquet({lit(path)})").fetchall()]


def shape_of(meta):
    kinds = {k.split()[0].removeprefix("Multi") for k in json.loads(meta.get("geo", "{}")).get("columns", {}).get("geometry", {}).get("geometry_types", [])}
    return " and ".join(sorted({"Point": "points", "LineString": "lines", "Polygon": "areas"}.get(k, k.lower()) for k in kinds)) or ("unknown" if "geo" in meta else "none")


def chosen(path):
    """{source: reason to leave it out, or None}, from the CSV of a batch. With `yes`, `reason` may say who decided it."""
    with open(path, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    if wrong := [r["source"] for r in rows if r["take"] not in ("yes", "no") or r["take"] == "no" and not r["reason"]]:
        raise SystemExit(f"{path}: a source is taken, or left out with a reason: {', '.join(wrong)}")
    return {r["source"]: r["reason"] if r["take"] == "no" else None for r in rows}


def read_again(path):
    """{source: the day its terms were read once more for this batch}."""
    with open(path, newline="", encoding="utf-8") as fh:
        return {r["source"]: r.get("terms_read_again_on") or "" for r in csv.DictReader(fh)}


def read_index(path):
    """Its rows, in our own names whatever the release (public_names.py). Up to LAST_PARTIAL `edition` said in which one a table last changed."""
    return [r | {"source": r["id"], "last_changed_in": r.get("last_changed_in") or r["edition"]} for r in public_names.read(path)]


def names_of(r):
    """The paths under which the bytes of a table stand for sure: its own, and that in the edition that wrote it. r: a row of read_index()."""
    return {r["path"], r["last_changed_in"] + "/" + r["path"].partition("/")[2]}


def parts_of(con, split, tables, area, region=None):
    """[(area, SQL for its rows)]: a table that release_known.yaml splits goes out in a part for each state. region: the one state or province that a source is about, though its config has the whole country."""
    if region:
        return [(region, "true")]
    if not split:
        return [(area, "true")]
    by, src = split["by"], " union all ".join(f"select {split['by']} as state from read_parquet({lit(t)})" for t in tables)
    counts = dict(con.execute(f"select state, count(*) from ({src}) group by 1 order by 1 nulls last").fetchall())
    if (lost := counts.pop(None, 0)) != split.get("left_out", 0):
        raise SystemExit(f"{tables[0]}: {lost} rows belong to no state, and release_known.yaml says {split.get('left_out', 0)}")
    return [(f"{area}-{state}", f"{by} = {lit(state)}") for state in counts]


def fingerprint(con, sql, papers):
    """Of the released rows in any order, their columns, and what the papers say. Not of the day, the code or the edition: of `sources` only what names the record. md5 and not DuckDB's own hash,
    and JSON for what is nested, because DuckDB may write or hash these otherwise in its next version."""
    return fingerprint_and_sums(con, sql, papers)[0]


def fingerprint_and_sums(con, sql, papers):
    """(the fingerprint, (columns, safely.summed() of them)), from one reading of the rows. With the second safely.table() sees whether the file that it wrote has these rows."""
    rows, cols, sums = rows_read(con, sql)
    return fingerprint_of(rows, cols, papers), (cols, sums)


def fingerprint_of(rows, cols, papers):
    return hashlib.sha256(json.dumps([rows, cols, papers], sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def forms_of(rows, cols, papers):
    """The fingerprints that the same rows and papers have in the forms that a table can go out in: [this one, *all others]. If the edition before has one of these, only the form is new.
    A table without lines or points has no other. With schema 3.0 the names changed, so the forms before it are not among them."""
    if "bbox" not in dict(cols):
        return [fingerprint_of(rows, cols, papers)]
    return [fingerprint_of(rows, cols, papers | {"geoparquet": f}) for f in sorted(geoparquet.FORMS, key=lambda f: f != geoparquet.FORM)]


def rows_read(con, sql):
    """((number of rows, a number of all that they say), columns, safely.summed() of them). What a box says stands in its line already, so it is not in the second; the columns name it."""
    cols = safely.columns(con, sql)
    text = lambda c, t: "sources[1].dataset || ' ' || sources[1].record_id" if c == "sources" else f"hex(ST_AsWKB({c}))" if t.startswith("GEOMETRY") else f"to_json({c})::varchar" if "(" in t or t.endswith("[]") else f"{c}::varchar"
    row = ", ".join(f"{lit(c + '=')} || coalesce({text(c, t)}, '~')" for c, t in cols if c != "bbox")
    *sums, of_rows = safely.summed(con, sql, cols, more=f"md5_number_lower(concat_ws(chr(31), {row}))")
    return (sums[0], of_rows), cols, sums


def left_out(repo, source, rule):
    """Whether the rows that a rule of hpms_years.csv calls wrong are not in the release at all, by release_known.yaml: then the README names them there, and not among the values not to be used."""
    return any((k["source"], k["area"], k["theme"]) == (source, rule["state"], rule["type"]) and (not k.get("rows") or f"'{rule['road_class']}'" in k["rows"]) for k in known_of(repo, "leave_out"))


def doubtful(source, area, theme, not_sound):
    """SQL for the limits that are probably wrong by release_known.yaml or hpms_years.csv, whatever their flags say. They are in the table and no rule in `speed_limits`."""
    if any((k["source"], k["area"], k["theme"]) == (source, area, theme) for k in not_sound):
        return "true"
    if theme != "speed_limits":
        return "false"
    named = [r["road_class"] for r in hpms_years.rules(theme) if r["state"] == area and r["road_class"] != hpms_years.OTHERS]
    others = f"not coalesce(list_contains({named}, functional_class), false)" if named else "true"
    return " or ".join(others if r["road_class"] == hpms_years.OTHERS else f"coalesce(functional_class = {lit(r['road_class'])}, false)" for r in hpms_years.wrong(source, area, theme)) or "false"


def released(con, table, theme, sel, area, source, wrong="false"):
    """SQL of a table as it goes out. area: the area of the part, where a table is split. wrong: what doubtful() says."""
    src = f"(select * replace ({lit(area)} as area) from {rows_of(table, sel)})"
    if ROW_KEYS:
        src = row_key.keyed(con, src, f"keyed_{theme}", source, value_in(con, src, theme, as_converted=True))
    return overture_form.select(con, src, source, wrong)


def with_keys(rows):
    """Whether an edition has row_key, by the rows of its index."""
    return ROW_KEYS and any(r["schema_version"] not in ("1.0", "2.0", "2.1") for r in rows)


def table_before(before, source, country, state, theme):
    """The row of the edition before whose keys a table takes over: its own, or that of the year before in the same family, such as HPMS 2025 for HPMS 2026."""
    if own := before.get((source, country, state, theme)):
        return own
    return max((r for (i, *place), r in before.items() if place == [country, state, theme] and row_key.family(i) == row_key.family(source)), key=lambda r: r["id"], default=None)


def at_hand(con, folder, rows):
    """Lets DuckDB read the tables of an older edition at their public address if they are not in the folder."""
    offline.editions(con, [r["url"] for r in rows if not (pathlib.Path(folder) / r["path"]).exists()])


def keys_from(con, target, o, theme, source, off=()):
    """Gives the rows of keyed_<theme> the keys of the table `o` of the edition before, and puts what changed into the temp table key_changes. True if a key is another now than the row alone would give."""
    if not with_keys([o]):
        return False
    try:
        at_hand(con, target, [o])
        released_ = edition_jumps.place(target, o)
        if "row_key" not in {c for c, *_ in con.execute(f"describe select * from {released_}").fetchall()}:
            return False
        changed = row_key.take_over(con, released_, f"keyed_{theme}", source)
    except duckdb.Error as e:
        if o["path"] in off:  # taken away from there too, so that nobody can say what it held
            return False
        raise SystemExit(f"{o['path']}: the table of the edition before cannot be read, and without it its keys would be lost: {str(e).splitlines()[0]}")
    own = o["id"] == source
    con.execute(f"""{KEY_CHANGES};
        insert into key_changes select {lit(source)}, {lit(o['country'])}, {lit(o['state'])}, {lit(theme)}, * from ({changed}) where {own} or change <> 'gone'""")  # what the year after lacks may still stand in that year's own table
    con.execute("drop table before_keys; drop table _a; drop table _b")
    return bool(con.execute(f"select count(*) from keyed_{theme} where row_key <> minted").fetchone()[0])


COMMITS = ("path", "converter_commit", "raw_sha256", "raw_files_sha256")  # of <edition>.commits.csv, a line for every table. raw_sha256: of the first raw file, or of all pages; raw_files_sha256: one hash over all raw files, since the edition after LAST_PARTIAL


def files_same(o, r, raw):
    """Whether the publisher's files behind a table are those of the edition before: by their SHA-256 in the lists <edition>.commits.csv, or, for an edition from before these had it, by the day of the download and the publisher's own date.
    raw: what raw_files() gives."""
    for old, new in reversed(list(zip(raw.get(o["path"]) or (), raw.get(r["path"]) or ()))):  # of all files if both editions have it, else of the first
        if old and new:
            return old == new
    return (o["last_pulled"], o["source_updated"]) == (r["last_pulled"], r["source_updated"])


def raw_files(folder):
    """{path of a table: (SHA-256 of the publisher's first file behind it, one hash over all of them), either empty where the list does not have it}, from the lists beside the editions."""
    return {x["path"]: (x.get("raw_sha256") or "", x.get("raw_files_sha256") or "") for p in pathlib.Path(folder).glob("*.commits.csv") for x in csv.DictReader(p.read_text(encoding="utf-8").splitlines())}


def keys_counted(con, old, new, drawn):
    """(keys before, now, kept, and how many of these now stand further than KEYS_FAR from where they were) of two editions of a table, given as SQL that can stand after `from`."""
    shape = "geometry" if drawn else "null::geometry"
    return con.execute(f"""select count(a.row_key), count(b.row_key), count(*) filter (a.row_key = b.row_key), count(*) filter (ST_AsWKB(a.g) <> ST_AsWKB(b.g) and ST_Distance(a.g, b.g) > {KEYS_FAR})
        from (select row_key, {shape} as g from {old}) a full join (select row_key, {shape} as g from {new}) b using (row_key)""").fetchone()


def keys_judged(path, counted, same, fine):
    """What is wrong with the keys of a table by what keys_counted() found. same: whether the publisher's files are those of before; fine: whether release_known.yaml has a reason."""
    n, m, kept, far = counted
    bad, share = [], kept / (min(n, m) or 1)
    if same and share < KEYS_KEPT and min(n, m) and not fine:
        bad.append(f"{path}: {kept:,} of {min(n, m):,} keys kept ({share:.1%}), though the publisher's files are the same")
    if far:
        bad.append(f"{path}: {far} keys now stand more than {KEYS_FAR} degrees from where they were")
    return bad


def keys_known(known, edition):
    """{(source, area, theme)} whose lost keys have a reason in this edition."""
    return {(k["source"], k["area"], k["theme"]) for k in known.get("keys") or [] if str(k["edition"]) == edition and foresee.reason(k)}


def keys_of(w, x):
    """A job of the check: (the row of <edition>.keys.csv for one table, or None; what is wrong), read from the two files of the table and compared with row_changes.parquet, not taken from what the build counted."""
    o, r, same, off, fine = x
    folder, told, con = w.home.parent, w.home / KEYS, w.con
    try:
        at_hand(con, folder, [o])
        n, m, kept, far = counted = keys_counted(con, edition_jumps.place(folder, o), edition_jumps.place(folder, r), "none" not in (o["shape"], r["shape"]))
    except duckdb.Error as e:
        return None, [f"{r['path']}: {o['path']} cannot be read: {str(e).splitlines()[0]}"] * (not off)
    bad, share = keys_judged(r["path"], counted, same, fine), kept / (min(n, m) or 1)
    listed = dict(con.execute(f"select change, count(*) from read_parquet({lit(told)}) where (dataset, country, state, type) = ({lit(r['id'])}, {lit(r['country'])}, {lit(r['state'])}, {lit(r['theme'])}) group by 1").fetchall()) if told.exists() else {}
    if (listed.get("added", 0), listed.get("gone", 0)) != (m - kept, n - kept):
        bad.append(f"{r['path']}: {m - kept} keys are new and {n - kept} gone, and {KEYS} has {listed.get('added', 0)} and {listed.get('gone', 0)}")
    return {"path": r["path"], "before": o["path"], "rows_before": n, "rows": m, "kept": kept, "share": round(share, 4), "same_files": same}, bad


def keys_kept(work, folder, index, previous, known, edition):
    """(rows of <edition>.keys.csv, what is wrong). A table made from the same files as before has to keep KEYS_KEPT of its keys; rows that a new rule takes away, or lets in, count for nothing here.
    From other files it may keep few: a publisher can cut its sections anew."""
    before, fine = {edition_jumps.key(o): o for o in previous}, keys_known(known, edition)
    off, raw = {x["path"] for x in known.get("withdrawn") or []}, raw_files(folder)
    both = [(o, r, files_same(o, r, raw), o["path"] in off, (r["id"], edition_jumps.area_of(r), r["theme"]) in fine) for r in index if (o := before.get(edition_jumps.key(r))) and with_keys([o])]
    found = work.values(work.each("keys", keys_of, both, lambda x: int(x[1]["bytes"]), lambda x: x[1]["path"]))
    return [row for row, _ in found if row], [x for _, bad in found for x in bad]


def configs(repo, cat):
    """(config, the record of an area, all its records) of every source that has a pipeline."""
    for path in sorted(p for p in repo.glob("pipelines/*.yaml") if not p.name.startswith(".")):
        cfg = provenance.config(path)
        record, records = provenance.records_of(cfg, cat)
        yield cfg, (lambda area, cfg=cfg: cat[provenance.area_id(cfg, area)]) if cfg.get("collection") else lambda area, record=record: record, records


def at_work(shared):
    """What every job of a build, a plan or a check gets first: the settings, and a DuckDB connection. Called once in each process."""
    return types.SimpleNamespace(con=connect(), **shared)


def tables_of(cfg, out):
    return [out / t / f"{a}.parquet" for t in cfg["tables"] for a in cfg["areas"]]


def bytes_of(files):
    return sum(f.stat().st_size for f in files if f.exists())


def sources_of(repo, cat, data):
    """[{cfg, recs: {area: its record}, records, raw, out}] of every source that has a pipeline: plain values, which can go to another process."""
    return [{"cfg": cfg, "recs": {a: record_of(a) for a in cfg["areas"]}, "records": records, "raw": provenance.raw_folder(cfg, data), "out": data / "out" / cfg["id"]} for cfg, record_of, records in configs(repo, cat)]


def not_ready(w, s):
    """A job: why publish-check holds a source back."""
    return provenance.publish_problems(s["cfg"], s["recs"].__getitem__, s["records"], s["raw"], s["out"])[0]


def held_back(work, found):
    """{source: the problems that publish-check has with it}"""
    return dict(zip([s["cfg"]["id"] for s in found], work.values(work.each("publish-check", not_ready, found, lambda s: bytes_of(tables_of(s["cfg"], s["out"])), lambda s: s["cfg"]["id"]))))


def stale_lists(w, s, going):
    """A job: what is wrong with the lists of rows of a source, rst/kept_rows/."""
    i = s["cfg"]["id"]
    return [x for a in s["cfg"]["areas"] for t, rs in rules_of(s["recs"][a], a, s["cfg"]["tables"], going).items() for r in rs if (x := editions.stale(w.con, w.repo, w.data, i, s["out"], a, t, r))]


PLAN = ("source", "take", "reason", "terms_read_again_on", "left_out_by", "group", "tables", "license", "bytes")


def plan(repo, data, earlier=None, work=None, problems=None, mended=None):
    """Rows of PLAN, one for each source with a pipeline: what goes into the next edition by the state of the catalogue and of the files, and the reason for all else. It is a list for --only.
    earlier: the list of the last edition. What somebody left out there stays out with that reason, also if publish-check has nothing against it, until its line there says yes; `left_out_by` tells the two apart.
    A licence that is not a standard one, or has no version, needs a person's yes once: the README of a batch promises named open licences. Those that an earlier list took count as seen.
    So does a new source of a publisher's page that another source was left out from: the reason may hold for both, such as roads whose supplier is not known.
    problems: what held_back() gave, if it is known. mended: called with {source: what is wrong with its lists of rows} and gives those that are still wrong."""
    if work is None:
        with side_by_side.Workers(at_work, ({"repo": repo, "data": data},)) as work:
            return plan(repo, data, earlier, work, problems, mended)
    said = {}
    if earlier:
        chosen(earlier)
        with open(earlier, newline="", encoding="utf-8") as fh:
            said = {r["source"]: r for r in csv.DictReader(fh)}
    rows, found = {}, {s["cfg"]["id"]: s for s in sources_of(repo, provenance.catalogue(repo), data)}
    problems = problems or held_back(work, list(found.values()))
    refused = {rec["landing_url"]: (i, said[i]["reason"]) for i, s in found.items() if said.get(i, {}).get("take") == "no" for rec in s["records"] if rec.get("landing_url") and not rec.get("superseded_by")}
    seen = {rec["license"]["spdx"] for i, s in found.items() if said.get(i, {}).get("take") == "yes" for rec in s["records"]}
    for i, s in found.items():
        cfg, records, old = s["cfg"], s["records"], said.get(i, {})
        names = sorted({rec["license"].get("spdx") or "" for rec in records})
        own = [n for n in names if n.startswith("LicenseRef-") and n not in seen]
        by, reason = ("catalog", " | ".join(problems[i])) if problems[i] else ("earlier list", old["reason"]) if old.get("take") == "no" else \
            ("new license", f"nobody has decided on this license yet, which is no standard one or has no version: {', '.join(own)}") if own and not old else \
            ("same page", f"from the same page as `{twin[0]}`, which was left out: {twin[1]}") if not old and (twin := next((refused[rec["landing_url"]] for rec in records if rec.get("landing_url") in refused), None)) else ("", "")
        rows[i] = {"source": i, "take": "no" if by else "yes", "reason": reason, "terms_read_again_on": old.get("terms_read_again_on") or "", "left_out_by": by, "group": "" if problems[i] else OPEN, "tables": " ".join(cfg["tables"]), "license": " ".join(names),
                   "bytes": sum(p.stat().st_size for p in s["out"].glob("*/*.parquet") if not p.name.startswith("._"))}
    going = {rec["id"] for i, s in found.items() for rec in s["records"] if rows[i]["take"] == "yes"}
    for i, s in found.items():  # as build() does: a rule rests while the other source stays out
        rules = [next((r for r in editions.rules(s["recs"][a], a, t) if editions.whole(r) and r["id"] in going), None) for a in s["cfg"]["areas"] for t in s["cfg"]["tables"]]
        if rows[i]["group"] and rows[i]["left_out_by"] not in ("new license", "same page") and all(rules):
            rows[i] |= {"take": "no", "reason": "; ".join(dict.fromkeys(map(editions.sentence, rules))), "left_out_by": "catalog"}
    listed = [i for i in found if rows[i]["take"] == "yes"]  # build() stops at a list of rows that was made from another table
    old = dict(zip(listed, work.values([work.add(f"{i}, its lists of rows", stale_lists, found[i], going) for i in listed])))
    old = {i: x for i, x in old.items() if x}
    for i, x in (mended(old) if mended and old else old).items():
        rows[i] |= {"take": "no", "reason": " | ".join(x), "left_out_by": "catalog"}
    return list(rows.values())


def show_plan(rows, earlier=None):
    """The list for people."""
    before = chosen(earlier) if earlier else {}
    for title, part in (("GOES", [r for r in rows if r["take"] == "yes"]), ("STAYS OUT, by the catalog and publish-check", [r for r in rows if r["left_out_by"] == "catalog"]),
                        ("STAYS OUT only because the earlier list says so; publish-check has nothing against it", [r for r in rows if r["left_out_by"] == "earlier list"]),
                        ("STAYS OUT until a person has said yes to its license", [r for r in rows if r["left_out_by"] == "new license"]),
                        ("STAYS OUT until a person has said yes, because the earlier list left out another source from the same page", [r for r in rows if r["left_out_by"] == "same page"])):
        print(f"\n{title}: {len(part)} sources, {sum(r['bytes'] for r in part) / 1e9:.1f} GB in out/")
        for r in part:
            new = " (not in the earlier list)" if before and r["source"] not in before else ""
            print(f"  {r['source']}{new}: " + (r["reason"] or f"{r['tables']}, {r['license']}"))


def setting(target, edition, repo, data, checked=None, previous=None):
    """(what every job of a build has to know, as plain values; what is wrong before a table was looked at)"""
    home, wrong, off, before = target / edition, [], [], {}
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\.[0-9]", edition) and not re.fullmatch(r"(?![0-9]{4}-[0-9]{2}-[0-9]{2}$)[0-9]{4}[a-z0-9-]*", edition):
        wrong.append(f"{edition} is no name for an edition: the day and a number, 2026-12-25.0, and 2026-12-25.1 for a second one on the same day")
    if stale := stale_papers(repo, cat := provenance.catalogue(repo)):
        wrong.append("release_papers.yaml: " + "; ".join(stale))
    if home.exists() and not (home / "index.csv").exists():
        wrong.append(f"{home} exists and is not a release")
    if previous:
        before = {(r["id"], r["country"], r["state"], r["theme"]): r for r in read_index(previous)}
        if late := {r["edition"] for r in before.values() if r["edition"] >= edition}:
            wrong.append(f"{previous} is already of {max(late)}; the name of a new edition has to come after it in the alphabet, so take the day and a number: 2026-12-28.0")
    try:
        off = withdrawn(repo, target, edition, previous)
    except SystemExit as e:
        wrong.append(str(e))
    other_side = {k["source"]: k["rows"] for k in known_of(repo, "other_side")} | {i: f"list_has_any(flags, {OTHER_SIDE})" for both in hpms_years.SOURCES.values() for i in both.values()}
    return {"target": target, "home": home, "edition": edition, "repo": repo, "data": data, "cat": cat, "where": places(repo), "base": base_of(repo), "before": before, "off": off, "checked": checked or {}, "not_sound": unsound_tables(repo),
            "other_side": other_side, "splits": {(k["source"], k["area"]): k for k in known_of(repo, "split")}, "regions": {(k["source"], k["area"]): k["region"] for k in known_of(repo, "regions")}, "named": state_names(repo)}, wrong


def going(work, found, only=None, problems=None):
    """(the sources of sources_of() that go; the ids of their records; rows of <edition>.not_released.csv for the others). problems: what held_back() gave, if it is known."""
    go, goes, kept_out = [], set(), []
    asked = [s for s in found if not (only and only.get(s["cfg"]["id"]))]
    problems = problems or held_back(work, asked)
    for s in found:
        i = s["cfg"]["id"]
        if only and only.get(i):
            kept_out.append({"source": i, "converted": True, "reasons": f"not in this batch: {only[i]}"})
            continue
        why = problems[i]
        if only is not None and i not in only:
            why = ["not in this batch: its list does not name it", *why]
        if why:
            kept_out.append({"source": i, "converted": any(p for p in s["out"].glob("*/*.parquet") if not p.name.startswith("._")), "reasons": " | ".join(why)})
            continue
        go.append(s)
        goes |= {r["id"] for r in s["records"]}
    return go, goes, kept_out


def alike_among(found, only):
    """What stops a build: a source under a share-alike license that the list takes. Without a list such a source stays out like any other that publish-check holds back."""
    return [f"{s['cfg']['id']} is on the list, but its license is share-alike ({', '.join(names)}), and no edition takes such data any more (DECISIONS.md, 3): say `no` there" for s in found
            if only is not None and s["cfg"]["id"] in only and not only[s["cfg"]["id"]] and (names := sorted({r["license"].get("name") or "" for r in s["records"] if license_use.share_alike(r["license"].get("spdx"), r["license"].get("name"))}))]


def pieces_of(go, goes):
    """What is laid out by itself, one area of a source: [{source, cfg, rec, raw, out, area, rules, bytes}], in the order in which their rows stand in the papers."""
    return [{"source": s["cfg"]["id"], "cfg": s["cfg"], "rec": s["recs"][a], "raw": s["raw"], "out": s["out"], "area": a, "rules": rules_of(s["recs"][a], a, s["cfg"]["tables"], goes),
             "bytes": bytes_of([s["out"] / t / f"{a}.parquet" for t in s["cfg"]["tables"]])} for s in go for a in s["cfg"]["areas"]]


def told(w, p):
    """What the rules and the papers say about a piece before its rows are read: {themes, said, some, kept_out, replaced, ruled, ...}. Stops where a rule does not fit."""
    cfg, area, rec, rules, out, i = p["cfg"], p["area"], p["rec"], p["rules"], p["out"], p["source"]
    lic, by_line = rec["license"], cfg.get("geometry") != "none"
    t = types.SimpleNamespace(themes=[], stats=json.loads((out / "stats.json").read_text())["by_area"], by_line=by_line)
    left_out = {k["theme"]: k for k in known_of(w.repo, "leave_out") if (k["source"], k["area"]) == (i, area)}
    dropped = {x: k for x, k in left_out.items() if not k.get("rows")}
    t.some = {x: k | {"said": f"no {k['name']}: {k['reason']}" + stay_home(w.con, out / x / f"{area}.parquet", k["rows"], by_line)} for x, k in left_out.items() if k.get("rows") and x in cfg["tables"]}
    t.replaced = [(rec["id"], editions.sentence(r)) for rs in rules.values() for r in rs] + [(rec["id"], t.some.get(x, {}).get("said") or f"no {k['name']}: {k['reason']}") for x, k in left_out.items()]
    t.ruled = {(rec["id"], area, x): "; ".join(map(editions.sentence, rs)) for x, rs in rules.items()}
    t.kept_out = [{"source": i, "converted": True, "reasons": f"{area} {x}: {t.some.get(x, {}).get('said') or k['reason']}"} for x, k in left_out.items()]
    t.themes = [x for x in cfg["tables"] if x not in dropped and not any(map(editions.whole, rules.get(x, [])))]
    t.kept_out += [{"source": i, "converted": True, "reasons": f"{area} {x}: {editions.sentence(r)}"} for x, rs in rules.items() for r in rs]
    if not t.themes:
        return t
    said = {x: [*map(editions.sentence, rules.get(x, []))] + ([t.some[x]["said"]] if x in t.some else []) for x in cfg["tables"]}
    if i in hpms_years.FILLS:
        if strange := [x for x in t.themes if area not in hpms_years.states(x)]:
            raise SystemExit(f"{i}: {hpms_years.FILE.name} has no rule for {area}, {', '.join(strange)}")
        said = {x: [*v, hpms_years.ONLY_NEW[x]] for x, v in said.items()}
    t.parts = {x: "; ".join(v) for x, v in said.items() if v}
    faults, coverage = said_of(w.repo, rec, area)
    t.passed, t.conditions, t.page, reading = provenance.passed_on(cfg, p["raw"], area), provenance.american(lic.get("other_conditions") or ""), disclaimers.page_of(w.repo, rec["id"]), source_fields(cfg, w.repo)
    t.says = {"title": rec["name"], "publisher": rec["publisher"], "license": lic["spdx"], "license_name": lic["name"], "license_url": lic["url"], "terms_url": lic["dataset_terms_url"],
              "attribution": lic["attribution"], "conditions": t.conditions, "origin_of_values": origin(rec), "changes": CHANGES, "crs": "EPSG:4326", "coverage": overture_form.in_new_names(coverage),
              "known_faults": overture_form.in_new_names(faults), "source_fields": {x: new_names({k: v for k, v in reading[x].items() if k not in editions.gone(rules.get(x, []))}) for x in t.themes} | {k: v for k, v in reading.items() if k not in cfg["tables"]},
              "schema_version": SCHEMA_VERSION, **({"publisher_on_warranty": t.page} if t.page else {}), **({"part_of_the_source": t.parts} if t.parts else {}), **({"heavy_vehicles": heavy} if "traffic" in t.themes and (heavy := common_columns.paper(i)) else {}), "passed_on_from_publisher": list(t.passed)}
    if split := w.splits.get((i, area)):
        t.says["coverage"] = " ".join(filter(None, (t.says["coverage"], overture_form.in_new_names(split["note"]))))
    # for the fingerprint our own address stays the one of the first editions: a move is no change of a table, and must not send all of them out again
    t.papers = t.says | {"changes": t.says["changes"].replace(hosting.SITE, hosting.BEFORE["site"])} | {"passed_on": {n: provenance.sha256(f) for n, f in t.passed.items()}}
    t.split = parts_of(w.con, split, [out / x / f"{area}.parquet" for x in t.themes], area, w.regions.get((i, area)))
    return t


def rows_that_go(p, t, theme, of_part):
    """SQL: which rows of a converted table go into a part of it, by the rules that a condition on the row can say; "true" for all."""
    rules = p["rules"].get(theme, [])
    return " and ".join(f"({x})" for x in (of_part, *(r["keep"] for r in rules if all(map(editions.simple, rules))), f"not coalesce(({t.some[theme]['rows']}), false)" if theme in t.some else None) if x and x != "true") or "true"


def look_ahead(w, p):
    """A job: [what would stop the build at this piece], as far as that can be seen without laying it out."""
    wrong = [("list", x) for theme, rs in p["rules"].items() for r in rs if (x := editions.stale(w.con, w.repo, w.data, p["source"], p["out"], p["area"], theme, r))]
    try:
        t = told(w, p)
        for part, of_part in t.split if t.themes else ():
            place_of(part, w.where)
            for theme in t.themes:
                table = p["out"] / theme / f"{p['area']}.parquet"
                if (sel := rows_that_go(p, t, theme, of_part)) != "true":
                    if not w.con.execute(f"select 1 from {rows_of(table, sel)} limit 1").fetchone():
                        wrong.append(("rule", none_fits(table, sel)))
                elif p["source"] not in hpms_years.FILLS and all(map(editions.simple, p["rules"].get(theme, []))):
                    t.stats[p["area"]][theme]
        if t.themes:
            pulled_from(p["cfg"], p["raw"] / p["area"], p["rec"], p["rec"]["license"], provenance.read_metadata(w.con, p["out"] / t.themes[0] / f"{p['area']}.parquet"))
            license_use.facts(p["rec"]["id"], p["rec"]["license"]["spdx"])
    except (Exception, SystemExit) as e:
        text = side_by_side.message(e)
        wrong.append(("rule", text if p["source"] in text else f"{p['source']}, {p['area']}: {text}"))
    return wrong


def none_fits(table, sel):
    return f"{table}: no row fits {sel}; mend the rule or leave `keep` out"


def readable(w, o):
    """A job: why a table of the edition before that lies here cannot be read, or None. Its keys would be lost. One that does not lie here is read at its public address, if the build needs it."""
    try:
        if (f := w.target / o["path"]).exists():
            columns_of(w.con, f)
    except duckdb.Error as e:
        return f"{o['path']}: the table of the edition before cannot be read: {str(e).splitlines()[0]}"


def hindrances(work, shared, pieces):
    """[(kind, what)] of everything in the tables, rules and papers that would stop the build; the kind is `list` for a list in rst/kept_rows/ that was made from another table."""
    ahead = work.each("a look ahead", look_ahead, pieces, lambda p: p["bytes"], lambda p: f"{p['source']} {p['area']}")
    past = work.each("the edition before", readable, [o for o in shared["before"].values() if with_keys([o]) and o["path"] not in {x["path"] for x in shared["off"]}], name=lambda o: o["path"])
    return list(dict.fromkeys([x for found in work.values(ahead) for x in found] + [("before", x) for x in work.values(past) if x]))


def years_to_use(w, theme, tables, to):
    """A job: hpms_years.rows_to_use(), and what it made as a file for the other processes."""
    hpms_years.rows_to_use(w.con, tables, theme)
    if to:
        safely.table(w.con, f"select * from hpms_use_{theme} order by area, source_id, source_record_id", to, "format parquet")
        w.con.execute(f"drop table hpms_use_{theme}")


def index_row(w, p, part, place, f, o, same, pulled):
    """The row of the index for one table of lay_out(). o: its row in the edition before, or None; same: whether its file is taken over."""
    rec, lic, source, (continent, country, state) = p["rec"], p["rec"]["license"], p["rec"]["id"], place_of(part, w.where)
    where_ = f"{w.edition}/{place}/{f['theme']}.parquet"
    return {"group": OPEN, "continent": continent, "country": country, "country_name": w.where[p["area"].partition("-")[0]][1], "state": state, "state_name": w.named.get(part, "") if "-" in part else "", "source": source, "id": source, **pulled,
            "path": where_, "url": f"{w.base}/{urllib.parse.quote(where_)}", "title": rec["name"], "publisher": rec["publisher"], "license": lic["spdx"], "license_name": lic["name"],
            "license_url": lic["url"], "attribution": lic["attribution"], **license_use.facts(source, lic["spdx"]), "edition": w.edition, "last_changed_in": o["last_changed_in"] if same else w.edition, "change": "unchanged" if same else "new" if not o else "same_rows" if o["fingerprint"] in f["forms"] else "changed",
            **({"schema_version": o["schema_version"]} if same else {}),  # that of the file, which can be older than the form of today
            **{k: json.dumps(v, ensure_ascii=False) if isinstance(v, dict) else v for k, v in f["found"].items()}, "extra": f["extra"],
            "box": [f["drawn"][k] for k in ("xmin", "ymin", "xmax", "ymax")] if f["drawn"].get("xmin") is not None else None}


def folder_before(w, olds):
    """Where the tables of a folder that did not change lie. olds: their rows in the edition before."""
    if lost := [o["path"] for o in olds if not (w.target / o["path"]).is_file()]:
        raise SystemExit(f"{', '.join(lost)}: did not change, so the new edition takes the file over, and it is not in {w.target}. Bring the folder of that edition back")
    return (w.target / olds[0]["path"]).parent


def take_over(folder, themes, to):
    """The tables and papers of an unchanged folder in the new edition, byte for byte. A hard link where the disk can do that: no file of an edition is ever written again."""
    to.mkdir(parents=True)
    for p in folder.rglob("*"):
        if p.is_file() and not p.name.startswith("._") and (p.suffix != ".parquet" or p.stem in themes):
            new = to / p.relative_to(folder)
            new.parent.mkdir(parents=True, exist_ok=True)
            try:
                os.link(p, new)
            except OSError:
                safely.copy(p, new)


def lay_out(w, p):
    """A job: writes the tables and papers of a piece. Gives {index, kept_out, replaced, ruled, commits, keys}: its share of what build() writes in the end. What is in the connection from other pieces must not matter here."""
    cfg, area, rec, out, i = p["cfg"], p["area"], p["rec"], p["out"], p["source"]
    t, lic, source = told(w, p), rec["license"], rec["id"]
    given = {"index": [], "kept_out": t.kept_out, "replaced": t.replaced, "ruled": t.ruled, "commits": [], "keys": None}
    for theme, file in p["years"].items():
        if file:
            w.con.execute(f"create or replace temp table hpms_use_{theme} as select * from read_parquet({lit(file)}) where area = {lit(area)}")
    twice, tables = road_per_line(w.repo, i), {}
    for theme in t.themes:
        table, made = out / theme / f"{area}.parquet", not all(map(editions.simple, p["rules"].get(theme, [])))
        meta = provenance.read_metadata(w.con, table)
        if i in hpms_years.FILLS:
            hpms_years.only_new(w.con, table, theme, table := p["aside"] / f"{i}.{area}.{theme}.parquet")
        if made:
            editions.apply(w.con, w.repo, i, area, theme, table, p["rules"][theme], table := p["aside"] / f"{i}.{area}.{theme}.rules.parquet")
        tables[theme] = hold(w.con, f"whole_{theme}", table) if len(t.split) > 1 else table, meta, made
    for part, of_part in t.split if t.themes else ():
        (continent, country, state), files = place_of(part, w.where), []
        old = {x: w.before.get((source, country, state, x)) for x in cfg["tables"]}
        for theme in t.themes:
            (whole, meta, made), sel = tables[theme], rows_that_go(p, t, theme, of_part)
            src = hold(w.con, f"part_{theme}", whole, sel)
            sql = released(w.con, src, theme, "true", part, source, doubtful(i, area, theme, w.not_sound))
            drawn = t.stats[area][theme] if sel == "true" and i not in hpms_years.FILLS and not made else drawn_part(w.con, src, theme, t.by_line, theme != "road_attributes")
            if theme == "traffic" and "ok_km_once" in drawn and twice != "1":
                drawn = drawn | {"ok_km_once": volume_km(w.con, src, twice)}
            found = facts(w.con, src, theme, t.by_line, not any((k["source"], k["area"], k["theme"]) == (i, area, theme) for k in w.not_sound), f"hpms_use_{theme}" if theme in p["years"] and theme in hpms_years.SOURCES else None,
                          f"not ({attributes.ONE_SIDE})" if theme == "road_attributes" else w.other_side.get(i), twice=twice)
            if not found["rows"] and (sel != "true" or made):
                raise SystemExit(none_fits(out / theme / f"{area}.parquet", sel))
            read = rows_read(w.con, sql)
            if (o := table_before(w.before, source, country, state, theme)) and o["fingerprint"] not in forms_of(*read[:2], t.papers) and keys_from(w.con, w.target, o, theme, source, {x["path"] for x in w.off}):
                read = rows_read(w.con, sql)
            forms = forms_of(*read[:2], t.papers)
            files.append({"theme": theme, "sql": sql, "sums": read[1:], "forms": forms, "drawn": drawn, "extra": extra_fields(w.con, cfg, theme, src), "meta": meta, "found": {
                "theme": theme, **found, "km_once": found["km_once"] if "km_once" in found else round(drawn["ok_km_once"], 1) if "ok_km_once" in drawn else None, "shape": shape_of(meta), "columns": len(w.con.execute(f"describe {sql}").fetchall()),
                "years": w.con.execute(f"select [min(year), max(year)] from {src}").fetchone()[0], "fingerprint": forms[0]}})
        pulled = pulled_from(cfg, p["raw"] / area, rec, lic, files[0]["meta"], w.checked.get(i))
        place = f"{OPEN}/{folder_of(part, source, w.where)}"
        same = all((old[f["theme"]] or {}).get("fingerprint") == f["found"]["fingerprint"] and old[f["theme"]]["group"] == OPEN and old[f["theme"]]["path"] not in {x["path"] for x in w.off} for f in files) and not any(old[x] for x in cfg["tables"] if x not in t.themes)
        before = folder_before(w, [old[f["theme"]] for f in files]) if same else None
        if p.get("ahead"):  # foresee.py, before a build: it looks at this part, and nothing is written
            p["ahead"](w, p, t, part, place, files, old, same, pulled)
            continue
        if same:
            take_over(before, t.themes, w.home / place)
        else:
            (w.home / place).mkdir(parents=True)
            for n, saved in t.passed.items():
                safely.copy(saved, w.home / place / n)
        for f in files:
            path, o = w.home / place / f"{f['theme']}.parquet", old[f["theme"]]
            if same:
                f["found"] |= {"bytes": int(o["bytes"]), "sha256": o["sha256"]}
            else:
                written = overture_form.write(w.con, f["sql"], path, public_metadata(f["meta"], w.edition, t.conditions, t.parts.get(f["theme"]), pulled, origin(rec), t.says.get("heavy_vehicles") if f["theme"] == "traffic" else None, t.page), LARGEST,
                                              meant=f["sums"])  # of the rows as they were read for the index and for the fingerprint
                if written["rows"] != f["found"]["rows"]:
                    raise SystemExit(f"{path}: {written['rows']} rows, not {f['found']['rows']}")
                f["found"] |= {"bytes": written["bytes"], "sha256": written["sha256"]}
            # also for a table that is taken over: it was converted again since, or not, and gave these rows
            given["commits"].append({"path": f"{w.edition}/{place}/{f['theme']}.parquet", "converter_commit": f["meta"]["rst_commit"], "raw_sha256": f["meta"].get("raw_sha256", ""), "raw_files_sha256": provenance.raw_files_sha256(f["meta"])})
            given["index"].append(index_row(w, p, part, place, f, o, same, pulled))
        if not same:
            write(w.home / place / "LICENSE.txt", provenance.licence_text(rec, t.passed, CHANGES) + (f"\nThe publisher's own words on warranty or liability: {t.page}\n" if t.page else "") + f"\nFrom Road Commons:\n{NO_WARRANTY}\n{NO_CONDITION}\n")
            write(w.home / place / "ATTRIBUTION.txt", credit(rec, pulled["last_pulled"]))
            write(w.home / place / NOTES, json.dumps({"dataset": source, "area": part, "last_changed_in": w.edition, **t.says, **pulled, "no_warranty": f"{NO_WARRANTY} {NO_CONDITION}", "files": [
                {"file": f"{f['theme']}.parquet"} | {k: v for k, v in public_names.going_out(f["found"]).items() if k not in ("basis_sound", "flags_sound", "inferred", "km_no_road", "km_general_rule")} for f in files]}, indent=1, ensure_ascii=False))
    if p["keys_to"] and w.con.execute("select count(*) from duckdb_tables() where table_name = 'key_changes'").fetchone()[0]:
        w.con.execute(f"copy key_changes to {lit(p['keys_to'])} (format parquet); drop table key_changes")
        given["keys"] = p["keys_to"]
    for x in p["aside"].glob(f"{i}.{area}.*"):
        x.unlink()
    for x in t.themes:
        w.con.execute(f"drop table if exists whole_{x}; drop table if exists part_{x}")
    return given


KEY_CHANGES = "create temp table if not exists key_changes (id varchar, country varchar, state varchar, theme varchar, row_key varchar, change varchar, how varchar, record_before varchar, record_now varchar)"


def lay_out_all(work, go, pieces, aside, how=lay_out):
    """({theme: tables of HPMS that rows_to_use() was asked about}, what lay_out() gave for each piece, in their order). Prints a line for each source when its last area is done."""
    ids, alone = {s["cfg"]["id"] for s in go}, work.n == 1
    years = {(theme, s["cfg"]["id"]): [s["out"] / theme / f"{a}.parquet" for a in s["cfg"]["areas"] if a in hpms_years.states(theme)]
             for theme in (*hpms_years.SOURCES, *["road_attributes"] * bool(ids & set(hpms_years.FILLS))) for s in go if s["cfg"]["id"] in hpms_years.sources(theme).values()}
    years = {k: tables for k, tables in years.items() if tables}
    themes = {theme: None if alone else aside / f"{theme}.years.parquet" for theme in dict.fromkeys(theme for theme, _ in years)}
    first = {work.add(f"HPMS, which year holds, {theme}", years_to_use, theme, sum((tables for (x, _), tables in years.items() if x == theme), []), file, size=float("inf")): theme for theme, file in themes.items()}
    waits, left, jobs = {}, collections.Counter(p["source"] for p in pieces), []
    for n, p in enumerate(pieces):
        p |= {"years": {theme: file for theme, file in themes.items() if (theme, p["source"]) in years}, "aside": aside, "keys_to": None if alone else aside / f"{n}.keys.parquet"}
        jobs.append(None)
        waits[n] = set(p["years"])
    def start():
        for n in [n for n, themes_ in waits.items() if not themes_]:
            del waits[n]
            jobs[n] = work.add(f"{pieces[n]['source']} {pieces[n]['area']}", how, pieces[n], size=pieces[n]["bytes"])
            number[jobs[n]] = n
    number, seconds, tables, t0 = {}, collections.Counter(), collections.Counter(), time.time()
    start()
    for job in work.as_done():
        if job in first:
            print(f"  {job.name}: {job.seconds:.1f} s", flush=True)
            for themes_ in waits.values():
                themes_.discard(first[job])
            start()
            continue
        source = pieces[number[job]]["source"]
        seconds[source] += job.seconds
        tables[source] += len(job.value["index"])
        left[source] -= 1
        if not left[source]:
            print(f"  {sum(not n for n in left.values())} of {len(left)}, after {(time.time() - t0) / 60:.1f} min: {source}, {seconds[source]:.1f} s, {tables[source]} tables", flush=True)
    return years, themes, [job.value for job in jobs]


def build(target, edition, repo, data, report=REPORT, only=None, checked=None, previous=None, workers=None):
    """previous: the index.csv of the edition before. workers: how many processes, if RST_WORKERS is not to say it."""
    shared, wrong = setting(target, edition, repo, data, checked, previous)
    with tempfile.TemporaryDirectory() as aside, side_by_side.Workers(at_work, ({k: v for k, v in shared.items() if k != "cat"},), workers) as work:
        go, goes, kept_out = going(work, found := sources_of(repo, shared["cat"], data), only)
        pieces = pieces_of(go, goes)
        wrong += alike_among(found, only)
        wrong += [x for _, x in hindrances(work, shared, pieces)]
        if wrong:
            raise SystemExit("\n".join(wrong))
        home = shared["home"]
        shutil.rmtree(home, ignore_errors=True)
        home.mkdir(parents=True)
        write(home / "index.csv", "")  # marks the folder as ours, also if the build is cut short
        years, use, done = lay_out_all(work, go, pieces, pathlib.Path(aside))
        con = work.here.con
        for theme, file in use.items():
            if file:
                con.execute(f"create temp table hpms_use_{theme} as select * from read_parquet({lit(file)})")
        if files := [d["keys"] for d in done if d["keys"]]:
            con.execute(f"{KEY_CHANGES}; insert into key_changes select * from read_parquet([{', '.join(map(lit, files))}])")
        finish(con, shared, report, only, previous, go, kept_out, years, done)


def ready(target, edition, repo, data, batch, earlier=None, previous=None, workers=None, measure=mend.measured, quick=False, to_fill=None):
    """(rows of PLAN, [what was mended], [everything that would stop the build]): all that can be said before the first table is written, in one go. What a machine can put right without judgment it does first, see mend.py.
    batch: the CSV for --only. quick: without what the check will say of the tables (foresee.py), which has to read them all. to_fill: a dict that takes the lines for release_known.yaml which a person may complete.
    Nothing is written but lists of rows in rst/kept_rows/, evidence of licenses beside the downloads, and what foresee.py keeps in <target>/ahead/."""
    only, done, unfiled = chosen(batch), [], {}
    wanted = {i for i, why in only.items() if not why}
    shared, wrong = setting(target, edition, repo, data, read_again(batch), previous)
    with side_by_side.Workers(at_work, ({k: v for k, v in shared.items() if k != "cat"},), workers) as work:
        found = sources_of(repo, shared["cat"], data)
        for s in found:
            if s["cfg"]["id"] in wanted:
                filed, left = mend.evidence(s["cfg"], s["raw"])
                done += filed
                if left:
                    unfiled[s["cfg"]["id"]] = left
        problems = held_back(work, found)
        def mended(old):
            again, left = mend.kept_rows(repo, data, [i for i in old if i in wanted], work.n, measure)
            done.extend(again)
            return {i: x for i, x in old.items() if i not in wanted} | left
        rows = plan(repo, data, earlier, work, problems, mended)
        now = {r["source"]: r for r in rows}
        lost = {i for i in wanted if now.get(i, {}).get("take") != "yes"}
        wrong += [f"{i} is on the list and cannot go: {now[i]['reason'] if i in now else 'no pipeline has this name'}" for i in sorted(lost)]
        # the plan asks for the lists of rows only where nothing else is wrong. Named here, and mended when the rest is put right: the table may have to be made anew first
        others = {rec["id"] for s in found for rec in s["records"] if now[s["cfg"]["id"]]["take"] == "yes"}
        more = [s for s in found if s["cfg"]["id"] in lost and now[s["cfg"]["id"]]["reason"] == " | ".join(problems[s["cfg"]["id"]])]
        wrong += [f"{x} (this will be mended once the rest is put right)" for old in work.values([work.add(f"{s['cfg']['id']}, its lists of rows", stale_lists, s, others) for s in more]) for x in old]
        for i, left in unfiled.items():  # what publish-check asks for is what counts; a page that it can do without stops nothing
            if i in lost:
                wrong += left
            else:
                done += [f"NOT FILED, which stops nothing: {x}" for x in left]
        go, goes, _ = going(work, [s for s in found if s["cfg"]["id"] not in lost], only, problems)
        wrong += [x for _, x in hindrances(work, shared, pieces_of(go, goes))]
        if not quick:
            for x in dict.fromkeys(wrong):  # a person can begin with these; the rest takes longer
                print(f"  already known: {x}", flush=True)
            for s in found:  # a source that is refused is looked at too, or its other faults would come up in the next run
                if s["cfg"]["id"] in lost and s["out"].exists():
                    go.append(s)
                    goes |= {r["id"] for r in s["records"]}
            seen = foresee.looked(work, shared, go, pieces_of(go, goes))
            more, lines = foresee.judged(shared, seen, only)
            unlaid = {f["wrong"]: f["source"] for f in seen if f["wrong"]}
            wrong += [x for x in more if x not in unlaid or not any(unlaid[x] in y for y in wrong)]  # why a source cannot be laid out was mostly said above
            if to_fill is not None:
                to_fill |= lines
    return rows, done, list(dict.fromkeys(wrong))


def finish(con, shared, report, only, previous, go, kept_out, years, done):
    """The papers of the whole edition, from what lay_out() gave for each piece."""
    target, home, edition, repo, cat, base, before, off = (shared[k] for k in ("target", "home", "edition", "repo", "cat", "base", "before", "off"))
    index, commits, plan = [r for d in done for r in d["index"]], [r for d in done for r in d["commits"]], editions.skipped(repo)
    kept_out, replaced, ruled = kept_out + [r for d in done for r in d["kept_out"]], dict.fromkeys(x for d in done for x in d["replaced"]), {k: v for d in done for k, v in d["ruled"].items()}
    con.execute("set preserve_insertion_order=true")  # as in every connection that has made keys: index.parquet and row_changes.parquet are written here
    index.sort(key=lambda r: (r["continent"], r["country"], r["state"], r["id"], r["theme"]))
    gone = gone_since(repo, edition, before, index, ruled, off, only)
    write_index(con, home, index)
    write(home / "ATTRIBUTION.md", all_credits(index, cat, repo))
    write(home / "SOURCES.csv", as_csv(all_sources(index, cat, repo), SOURCES, public=True))
    write(home / "changes.csv", as_csv([*index, *gone], ("change", "id", "country", "state", "theme", "path", "reason"), public=True))
    if any(r["theme"] == "road_attributes" for r in index):
        write(home / SHARES, as_csv(shares(index), SHARE, public=True))
    if off:
        write(home / "withdrawn.csv", as_csv(off, ("path", "withdrawn_on", "reason")))
    if with_keys(before.values()):
        con.execute(KEY_CHANGES)
        safely.table(con, "select id as dataset, country, state, theme as type, * exclude (id, country, state, theme) from key_changes order by country, state, id, theme, row_key", home / KEYS, "format parquet, compression zstd")
    renumbered = {}
    for theme in filter(lambda theme: both_years(index, theme), hpms_years.SOURCES):
        write(home / hpms_years.FILE.name, hpms_years.of_edition({r["source"] for r in index}))
        renumbered[theme] = sum(con.execute(f"select coalesce(sum(length_m), 0) / 1000 from read_parquet({lit(f)}) join hpms_use_{theme} using (source_id, area, source_record_id) where part = 'renumbered'").fetchone()[0]
                                for (t, s), tables in years.items() if t == theme and s not in hpms_years.FILLS for f in tables)
    there, values = figures(index, edition, report, repo, renumbered, list(replaced), only is not None, gone if previous else None, off, [k for k in known_of(repo, "corrections") if k["file"] in {x for r in before.values() for x in names_of(r)}])
    there |= {"row_changes"} if (home / KEYS).exists() else set()
    write(home / "README.md", readme(repo, there, values))
    write(home / "FIELDS.md", fields(index, repo, there, values))
    if before:
        write(home / NEWS, news(index, list(before.values()), gone, edition, repo, off))
    write(target / f"{edition}.not_released.csv", as_csv(kept_out, ("source", "converted", "reasons")))
    write(target / f"{edition}.commits.csv", as_csv(commits, COMMITS))
    if only is not None:
        write(target / f"{edition}.approved.csv", as_csv([{"source": s, "take": "no" if why else "yes"} for s, why in only.items()], ("source", "take")))
    (target / f"{edition}.files.csv").unlink(missing_ok=True)  # the check writes it
    past = edition_jumps.before_path(target, edition)  # for the check, which compares the two
    past.unlink(missing_ok=True)
    if previous:
        safely.copy(previous, past)
    latest = target / "latest"
    latest.mkdir(exist_ok=True)
    (latest / "withdrawn.csv").unlink(missing_ok=True)
    for name in ("index.csv", "index.parquet", "SOURCES.csv", *["withdrawn.csv"] * bool(off)):
        safely.copy(home / name, latest / name)
    write(latest / "latest.json", json.dumps({"release": edition, "readme": f"{base}/{edition}/README.md", "index": f"{base}/{edition}/index.csv", "tables": len(index), "bytes": sum(r["bytes"] for r in index), "no_warranty": f"{NO_WARRANTY} {NO_CONDITION}"}, indent=1) + "\n")
    counts = {c: sum(r["change"] == c for r in index) for c in ("new", "changed", "same_rows", "unchanged")}
    print(f"{home}: {len({r['source'] for r in index})} sources, {len(index)} tables, {sum(r['bytes'] for r in index) / 1e9:.2f} GB, of which {sum(r['bytes'] for r in index if r['last_changed_in'] == edition) / 1e9:.2f} GB written anew; "
          f"{', '.join(f'{n} {c}' for c, n in counts.items())}, {len(gone)} gone; {len({k['source'] for k in kept_out} - {r['source'] for r in index})} sources stay out")
    if silent := sorted({(g["id"], g["theme"]) for g in gone if not g["reason"]}):
        print("GONE WITHOUT A REASON, and the check will stop it; take them back, or say why with the sign `gone` under edition_jumps in release_known.yaml: " + ", ".join(f"{i} ({t})" for i, t in silent))
    for s in go:
        for text in editions.remarks(s["cfg"], s["recs"].__getitem__, plan):
            if text.startswith("SKIPPED"):
                print(f"  {s['cfg']['id']}: {text}")


def gone_since(repo, edition, before, index, ruled, off, only):
    """The tables of the edition before that this one lacks, for changes.csv, each with its reason or none."""
    here = {(r["id"], r["country"], r["state"], r["theme"]) for r in index}
    return [{k: r[k] for k in ("id", "country", "state", "theme", "path")} | {"change": "gone", "reason": why_gone(repo, edition, r, index, ruled, off, only)} for k, r in before.items() if k not in here]


def why_gone(repo, edition, r, index, ruled, off, only):
    """Why a table of the edition before is not in this one, for changes.csv: what a rule or release_papers.yaml says. Empty if neither does, and then the check fails; the note in the batch list is for ourselves and never goes out."""
    area, i, theme = edition_jumps.area_of(r), r["id"], r["theme"]
    if is_alike(r):
        return GONE_ALIKE
    for k in known_of(repo, "leave_out"):
        if (k["source"], k["area"], k["theme"]) == (i, area, theme) and not k.get("rows"):
            return k["reason"]
    if (i, area, theme) in ruled:
        return ruled[i, area, theme]
    now = sorted({x["path"].rsplit("/", 2)[0].split("/", 2)[2] for x in index if (x["id"], x["theme"], x["country"]) == (i, theme, r["country"]) and (x["state"] == "countrywide") != (r["state"] == "countrywide")})
    if now:
        return f"the same table now stands under {', '.join(now)}"
    for k in known_of(repo, "edition_jumps"):
        if (k["source"], k["area"], k["theme"]) == (i, area, theme) and str(k["edition"]) == edition and "gone" in k["signs"]:
            return k["reason"]
    return next((w["reason"] for w in off if w["path"] == r["path"]), None) or next((k["reason"] for k in papers_of(repo)["left_out"] if (only or {}).get(i) and i in k["sources"]), "")


SHARES, SHARE = "attributes.csv", ("country", "state", "state_name", "id", "column", "km_of_road", "km_with_value", "share", "km_not_filled_in")


def shares(index):
    """Rows of attributes.csv: how much of the road in each table has a value, column by column."""
    return [{"country": r["country"], "state": r["state"], "state_name": r["state_name"], "id": r["id"], "column": name, "km_of_road": r["km_once"], "km_with_value": v["km_one_side"],
             "share": round(min(1, v["km_one_side"] / r["km_once"]), 3) if r["km_once"] else "", "km_not_filled_in": v["km_not_suspected"]}
            for r in index if r["theme"] == "road_attributes" for name, v in json.loads(r["attributes"]).items()]


WIDEST = 1.2  # times the km of the widest attribute that the road of a table may be, unless `apart` in release_known.yaml says why. Three rows for each stretch make it 3; two attributes that never share a road up to 2
THIN = 0.001  # share of the road below which a column needs a word under `thin`. In the edition of 2026-12-24 it was 40 of 1,383 columns, the lowest 3%, in 5 sources; from there up to 1% the figures are those of real things, such as medians


def with_gone(known, gone):
    """release_known.yaml with the tables that are gone for a reason: changes.csv says it, so none is an odd jump."""
    home = {(k["source"], k["area"], k["theme"]) for k in known.get("leave_out") or [] if not k.get("rows")}
    told = [{"source": r["id"], "area": edition_jumps.area_of(r), "theme": r["theme"]} for r in gone if r["reason"]]
    return known | {"leave_out": [*(known.get("leave_out") or []), *(t for t in told if tuple(t.values()) not in home
                                  and not any("gone" in k["signs"] and (k["source"], k["area"], k["theme"]) == tuple(t.values()) for k in known.get("edition_jumps") or []))]}


def odd_sums(index, known):
    """(what is wrong with km_once, shares above 1, shares below THIN) of the tables of road attributes, from the figures of the index alone and not from any rule about how our rows are made."""
    apart, thin = known.get("apart") or [], known.get("thin") or []
    wide, above, below = [], [], []
    for r in (r for r in index if r["theme"] == "road_attributes"):
        once, parts = float(r["km_once"] or 0), {name: v["km_one_side"] for name, v in json.loads(r["attributes"] or "{}").items()}
        widest, name = max(parts.values(), default=0), max(parts, key=parts.get, default="none")
        most = max([WIDEST, *(k["times"] for k in apart if k["source"] == r["id"])])
        if once > most * widest + 0.1 and not (not parts and any(k["source"] == r["id"] for k in apart)):
            wide.append(f"{r['path']}: {once:,.1f} km of road, and the widest attribute, {name}, has {widest:,.1f}" + (f", {once / widest:.2f} times; {most} may be" if widest else ""))
        above += [f"{r['path']}: {n} has {m:,.1f} km of {once:,.1f}" for n, m in parts.items() if m > once + 0.1]  # both are rounded to 0.1
        below += [f"{r['path']}: {n} has {m:,.1f} km of {once:,.1f}" for n, m in parts.items() if m < THIN * once and not any(k["source"] == r["id"] and n in k.get("columns", [n]) for k in thin)]
    return wide, above, below


def stay_home(con, table, rows, by_line):
    """How much a rule of `leave_out` with `rows` takes away, in words. A rule that fits nothing stops the build: the data changed, or the rule was wrong."""
    n, m = con.execute(f"select count(*), sum({'length_m' if by_line else 'length_source_m'}) from read_parquet({lit(table)}) where {rows}").fetchone()
    if not n:
        raise SystemExit(f"{table}: leave_out in release_known.yaml has `rows` that fit no row: {rows}")
    return f" ({n:,} rows{f', {m / 1000:,.0f} km' if m else ''})"


def notes(text):
    """What the catalogue says about a source, for its metadata.json: without sentences about other sets that nobody has looked at, or about our working files."""
    return provenance.american(" ".join(s for s in re.split(r"(?<=[.;])\s+(?=[A-Z])", text) if "not probed" not in s and "handback/" not in s)) if text else text


def origin(rec):
    """Who made the values, in a plain sentence for the papers, with the address where it stands; empty where nobody looked it up, as FIELDS.md explains. The catalogue's `verdict` and notes stay home: they are our judgement."""
    o = rec.get("origin_of_values")
    return f"{provenance.american(o.get('page') or o['said'])} {o['url']}" if o else ""


def day(utc):
    """The day of a time in UTC, in US Central time, as website/snapshot.py has it."""
    return datetime.datetime.fromisoformat(utc).astimezone(zoneinfo.ZoneInfo("America/Chicago")).date().isoformat()


def pulled_from(cfg, folder, rec, lic, meta, checked=None):
    """FACTS of a table: where its data came from, how old it is, and when we last looked. checked: day of a later reading of the terms."""
    s = json.loads((folder / "state.json").read_text())
    name, f = next(iter(s["files"].items())) if s.get("files") else ("pages.csv.gz", {"url": meta["data_url"]})
    url = f["url"].split("/query?")[0]
    if not re.search(r"(?i)service=WFS|[?&]id=", url):  # else the query only names columns and pages
        url = url.split("?")[0]
    end = name.rsplit(".", 1)[-1]
    kind = "ArcGIS REST service" if "/query?" in f["url"] else "WFS" if re.search("(?i)service=WFS", url) else "JSON from an API" if name.endswith(".json.gz") else "CSV from an API" if name.endswith(".csv.gz") else \
        {"zip": "zip", "gpkg": "GeoPackage", "geojson": "GeoJSON", "csv": "CSV", "xlsx": "Excel", "gml": "GML", "parquet": "Parquet", "json": "JSON"}.get(end, end)
    if kind == "zip" and (folder / name).exists() and zipfile.is_zipfile(folder / name):
        with zipfile.ZipFile(folder / name) as z:
            inside = {n.rsplit(".", 1)[-1].lower() for n in z.namelist()}
        kind += "".join([f", {what}" for e, what in (("shp", "shapefile"), ("gpkg", "GeoPackage"), ("gdbtable", "file geodatabase"), ("geojson", "GeoJSON"), ("xlsx", "Excel"), ("csv", "CSV")) if e in inside][:1])
    return {"info_page": rec["landing_url"], "download_page": url, "last_pulled": day(meta["retrieved_at"]), "source_updated": provenance.american(str(rec["updated"] or "not stated")),
            "update_frequency": provenance.american(str(rec.get("cadence") or "not stated")), "terms_checked": max(str(lic["read_on"]), checked or ""), "format": kind, "schema_version": SCHEMA_VERSION}


def source_fields(cfg, repo):
    """Which of the publisher's fields became what, for metadata.json: {theme: ...} and the SQL that reads the publisher's files, in which {dir} is the folder of the download."""
    path = repo / "rst/source_fields.yaml"
    known, out = (rules_file.read(path) or {}).get(cfg["id"], {}) if path.exists() else {}, {}
    text = lambda d: {k: str(v) for k, v in d.items() if v is not None}
    for theme, t in cfg["tables"].items():
        if theme == "road_attributes":  # several values in a row, each from a field of its own
            out[theme] = {name: {"from": known.get(theme, {}).get(name) or list(taken_from(a["value"])), "rule": str(a["value"]), **{k: a[k] for k in ("unit", "codes", "valid_range") if k in a}} for name, a in t["attributes"].items()} | {
                "rows_used": "every row with one of these values", "columns": text({**(cfg.get("columns") or {}), **(t.get("dates") or {})}), "extra": text({**(cfg.get("extra") or {}), **(t.get("extra") or {})}),
                "flags": text({overture_form.flag(k): v for k, v in ((cfg.get("flags") or {}) | (t.get("flags") or {})).items()})}
            continue
        out[theme] = {THEMES[theme]: {"from": known.get(theme) or list(taken_from(t["value"])), "rule": str(t["value"]), "unit": t["unit"]}, "basis": str(t["basis"]), "rows_used": str(t["where"]),
                      "columns": text({**(cfg.get("columns") or {}), **(t.get("columns") or {}), "applies_when": t.get("applies_when")}),
                      "extra": text({**(cfg.get("extra") or {}), **(t.get("extra") or {})}), "flags": text({overture_form.flag(k): v for k, v in ((cfg.get("flags") or {}) | (t.get("flags") or {})).items()})}
    if cfg.get("read") and str(cfg["read"]).strip() != "select 1":
        out["read"] = cfg["read"]
    return out | {k: cfg[k] for k in ("properties", "from_members") if cfg.get(k)}


def new_names(fields):
    """source_fields() of one table with the names of the released columns."""
    return {overture_form.OLD_NAMES.get(k, k): {overture_form.OLD_NAMES.get(c, c): sql for c, sql in v.items()} if k == "columns" else v for k, v in fields.items()}


def public_metadata(meta, edition, conditions, part, pulled, origin_="", heavy=None, warranty=None):
    """The metadata inside a released table: license, credit and conditions go with every file, whoever passes it on alone.
    What the raw files looked like stays home, in fingerprints.csv, and the commit of our program too, in <edition>.commits.csv: nobody else can open that repository."""
    out = {k.replace("licence", "license"): v for k, v in meta.items() if k not in ("geo", "landing_url", "rst_commit", "licence_checked_on", "raw_sha256", "raw_sha256_of", "raw_files", "source_modified")} | pulled
    if re.search(PRIVATE["key or token"], out.get("data_url") or ""):  # a publisher's public link can be signed (Flevoland); the signature stays home
        out["data_url"] = pulled["download_page"]
    out |= {"changes": CHANGES, "conditions": conditions or "none beyond the license", "origin_of_values": origin_, "collection": f"Road Commons, {hosting.SITE}", "last_changed_in": edition, "no_warranty": f"{NO_WARRANTY} {NO_CONDITION}"}
    return out | ({"publisher_on_warranty": warranty} if warranty else {}) | ({"part_of_the_source": part} if part else {}) | ({"heavy_vehicles": heavy} if heavy else {})


def drawn_part(con, src, theme, drawn, km=True):
    """What index.csv takes from stats.json for a whole table, worked out for a part of one. km: also the km of road, each stretch once; attribute_km() says it for a table of attributes."""
    stats = {}
    if drawn and "geometry" in [c for c, *_ in con.execute(f"describe select * from {src}").fetchall()]:
        stats = dict(zip(("xmin", "ymin", "xmax", "ymax"), con.execute(f"select min(ST_XMin(geometry)), min(ST_YMin(geometry)), max(ST_XMax(geometry)), max(ST_YMax(geometry)) from {src}").fetchone()))
        if km and theme != "speed_limit_areas":
            stats["ok_km_once"] = validate.km_once(con, src, value_in(con, src, theme))
    return stats


def write(path, text):
    safely.data(path, text.encode())


def as_csv(rows, columns, public=False):
    """public: with the names of public_names.py in the first line, as in every list that goes out."""
    fh = io.StringIO()
    csv.writer(fh, lineterminator="\n").writerow(public_names.out(columns) if public else columns)
    w = csv.DictWriter(fh, columns, extrasaction="ignore", lineterminator="\n")
    w.writerows(rows)
    return fh.getvalue()


SOURCES = ("id", "title", "publisher", "country", "license", "license_name", "license_url", "terms_url", "attribution", "conditions", "publisher_on_warranty", "origin_of_values", "heavy_vehicles", "osm_import", *FACTS, "years",
           "km_limits", "rows_limits", "km_volumes", "rows_volumes", "km_attributes", "rows_attributes", "tables", "bytes", "edition", "last_changed_in")


def all_sources(index, cat, repo):
    """SOURCES.csv: one row per source. km counts each stretch of a table once, where that was worked out; points have none.
    The other side of a divided road is left out where the publisher marks it."""
    out = {}
    for r in index:
        lic = cat[r["source"]]["license"]
        s = out.setdefault(r["source"], {"id": r["source"], **{k: r[k] for k in FACTS}, "edition": r["edition"], "last_changed_in": "", "title": r["title"], "publisher": r["publisher"], "country": r["country_name"], "license": r["license"],
                                         "license_name": r["license_name"], "license_url": r["license_url"], "terms_url": lic["dataset_terms_url"], "publisher_on_warranty": disclaimers.page_of(repo, r["source"]) or "", "attribution": r["attribution"], "conditions": provenance.american(lic.get("other_conditions") or ""), "origin_of_values": origin(cat[r["source"]]), "heavy_vehicles": "", "tables": 0, "bytes": 0, "seen": []})
        if r["theme"] == "traffic":
            s["heavy_vehicles"] = common_columns.paper(r["source"])
        s["last_changed_in"] = max(s["last_changed_in"], r["last_changed_in"])  # of its tables
        s |= {k: r[k] for k in license_use.COLUMNS}
        s["seen"] += [y for y in r["years"] if y]
        s["tables"], s["bytes"] = s["tables"] + 1, s["bytes"] + r["bytes"]
        kind = {"speed_limits": "limits", "speed_limit_areas": "limits", "traffic": "volumes", "road_attributes": "attributes"}.get(r["theme"])
        if kind:
            s[f"rows_{kind}"] = s.get(f"rows_{kind}", 0) + r["rows_with_value"]
            s[f"km_{kind}"] = round(s.get(f"km_{kind}", 0) + (r["km_once"] if kind == "attributes" else (r["km"] if r["km_once"] is None else r["km_once"]) * (1 - r["km_left_out"] / (r["km"] or 1))))
    return [s | {"years": "-".join(map(str, sorted({min(s["seen"]), max(s["seen"])}))) if s["seen"] else ""} for s in out.values()]


def extra_fields(con, cfg, theme, src):
    """{key of `extra`: (the publisher's columns it comes from, rows that have it)}."""
    names = {**(cfg.get("extra") or {}), **(cfg["tables"][theme].get("extra") or {})}
    rows = dict(con.execute(f"select k, count(*) from (select unnest(json_keys(extra)) k from {src}) group by 1").fetchall())
    return {k: (taken_from(names.get(k, "")), n) for k, n in sorted(rows.items())}


SQL_WORDS = set("case when then else end and or not in is null like ilike between as distinct from true false select where order by desc asc on any all interval double int integer varchar date year month day lambda".split())


def taken_from(sql):
    """The columns an SQL expression of a config reads: those in double quotes, keys taken from JSON (p->>'key'), and bare names that are no word of SQL, no function and no type."""
    keys = re.findall(r"->>\s*'(\w[^']*)'", str(sql))
    sql = re.sub(r"'(?:[^']|'')*'", " ", str(sql))
    quoted, bare = re.findall(r'"([^"]+)"', sql), re.sub(r'"[^"]+"|::\s*\w+|\w+\.(?=\w)', " ", sql)
    return tuple(dict.fromkeys([*quoted, *keys, *(w for w in re.findall(r"\b[A-Za-z_]\w*\b(?!\s*[(:])", bare) if len(w) > 1 and w.lower() not in SQL_WORDS)]))


def fields(index, repo, there, values):
    """FIELDS.md: every column, flag and rule in plain words, and what `extra` holds in each source."""
    text, found = provenance.american((repo / "rst/release_fields.md").read_text(encoding="utf-8")), {}
    for r in index:
        for key, (column, n) in r["extra"].items():
            old = found.setdefault((r["source"], r["theme"]), {}).get(key, (column, 0))
            found[r["source"], r["theme"]][key] = (column, old[1] + n)
    out = [f"### `{source}`, {theme}\n\n| In `extra` | Taken from | Rows |\n|---|---|--:|\n" + "\n".join(f"| `{k}` | {', '.join(f'`{x}`' for x in c) or 'several fields'} | {n:,} |" for k, (c, n) in keys.items())
           for (source, theme), keys in sorted(found.items())]
    return filled(text, there | ({"row_key"} if ROW_KEYS else set()), values | {"why": "\n".join(f"| `{k}` | {v} |" for k, v in overture_form.WHY.items()), "extra": "\n\n".join(out)})


def write_index(con, home, index):
    write(home / "index.csv", as_csv(index, INDEX, public=True))
    types = {"rows": "BIGINT", "rows_with_value": "BIGINT", "km": "DOUBLE", "km_once": "DOUBLE", "km_doubtful": "DOUBLE", "km_left_out": "DOUBLE", "columns": "INTEGER", "bytes": "BIGINT", "last_pulled": "DATE", "terms_checked": "DATE"}
    cols = ", ".join(f"'{c}': '{types.get(c, 'VARCHAR')}'" for c in public_names.out(INDEX))
    safely.table(con, f"select * from read_csv({lit(home / 'index.csv')}, header=true, columns={{{cols}}})", home / "index.parquet",
                 f"format parquet, compression zstd, kv_metadata {{no_warranty: {lit(f'{NO_WARRANTY} {NO_CONDITION}')}}}")


LINKED = {"gip.gv.at": "https://www.gip.gv.at/"}  # words of a credit line that have to be a link, because the publisher asks for it


def linked(line):
    """A credit line in Markdown."""
    for word, url in LINKED.items():
        line = line.replace(word, f"[{word}]({url})")
    return line


def credit(rec, fetched):
    lic = rec["license"]
    return "\n".join(filter(None, (
        lic["attribution"], *(f"On a page, `{word}` in this line has to be a link to {url}" for word, url in LINKED.items() if word in lic["attribution"]), "", f"License: {lic['name']}, {lic['url']}", f"Data: {rec['name']}, {rec['landing_url']}", f"Downloaded on {fetched}. {CHANGES}"))) + "\n"


def all_credits(index, cat, repo):
    """ATTRIBUTION.md. Sources with the same credit, licence and conditions share an entry, such as the World Bank's African countries."""
    out = ["# Credits", "", "Every source has a license of its own. If you use a table, print the credit line given here for its source, in these words, with a link to the license, "
           "and say that the data was changed. Nobody named here endorses this collection or what you make from it.", "", CHANGES + " This holds for every source.", "", f"**No warranty.** {NO_WARRANTY} {NO_CONDITION}"]
    entries = {}
    for r in index:
        entries.setdefault((r["country_name"] if r["source"] in cat and "_wb_" not in r["source"] else "", r["attribution"], r["license_name"], r["license_url"],
                            provenance.american(cat[r["source"]]["license"].get("other_conditions") or "")), {}).setdefault(r["source"], r)
    for (_, line, name, url, more), sources in sorted(entries.items(), key=lambda e: (next(iter(e[1].values()))["country_name"], next(iter(e[1])))):
        first = next(iter(sources.values()))
        out += ["", f"## {', '.join(dict.fromkeys(r['country_name'] for r in sources.values()))}: {first['title'] if len(sources) == 1 else first['publisher']}", "", f"> {linked(line)}", "",
                f"- License: [{name}]({url})" + (" (asks for no credit)" if cat[first["source"]]["license"].get("attribution_required") == "no" else ""),
                *(f"- Data: `{s}`, <{r['info_page']}>, downloaded on {r['last_pulled']}" for s, r in sources.items())]
        if more:
            out.append(f"- Also: {more}")
        out += [f"- The publisher's own words on warranty or liability: <{page}>" for page in dict.fromkeys(filter(None, (disclaimers.page_of(repo, s) for s in sources)))]
    return "\n".join(out) + "\n"


def meanings(repo):
    """{flag: meaning} from the table in rst/README.md."""
    text = general_limits.as_it_is((repo / "rst/README.md").read_text().split("| Flag | Meaning |")[1].split("\n\n")[0])
    return {overture_form.flag(f): overture_form.in_new_names(provenance.american(m.strip())) for flags, m in re.findall(r"(?m)^\| (`.+?`) \| (.+) \|$", text) for f in re.findall(r"`(\w+)`", flags)} | OF_ONE_VALUE


# Flags of one value of road_attributes carry its name, `surface_one_value`; the README has a line for each ending.
OF_ONE_VALUE = {
    "<name>_one_value": "road attributes: one value of `<name>` stands on 99% or more of the km of a road class in an area, over at least 20 km. It was probably filled in by a rule, but on motorways it can be plainly true. Plain `paved` is not flagged where the same table has 20 km or more of unpaved roads: there the publisher tells the two apart",
    "<name>_suspected_default": "road attributes: the publisher's own rule fills in this value of `<name>` where it knows none, or its figures show such a rule although it names none, as for two lanes in most German states; the notes of the source say which",
    "<name>_out_of_range": "road attributes: `<name>` is empty, because the publisher's number is outside what is possible; its own text is still there",
    "<name>_unknown_code": "road attributes: `<name>` is empty, because the publisher's code is not explained; the code is still there"}
ENDING = re.compile(rf"(?:{'|'.join(overture_form.RENAMED.get(a, a) for a in map(attributes.base, attributes.ATTRIBUTES))})_({'|'.join(k.removeprefix('<name>_') for k in OF_ONE_VALUE)})")


def apart(a, b):
    """Whether two boxes [xmin, ymin, xmax, ymax] have nothing in common. An unknown one may be anywhere."""
    return bool(a and b) and (a[2] < b[0] or b[2] < a[0] or a[3] < b[1] or b[3] < a[1])


def around(a, b):
    """The box around two boxes, unknown if one of them is."""
    return [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])] if a and b else None


def both_years(index, theme):
    return {r["source"] for r in index if r["theme"] == theme} >= {hpms_years.SOURCES[theme][y] for y in ("2024", "2025")}


def road_km(index, theme, without=None):
    """{continent: km}, no road counted for two sources, so rather too little. A table counts with km_once, or km where that was not worked out,
    less the share of its km that is doubtful. The HPMS releases count as one source: what they are to give together was worked out row by row.
    In a state the largest source counts, and the next ones if they lie elsewhere in it, as two cities do. For a country it is the
    largest of its countrywide sources or its states together, whichever is more. without: a flag whose rows do not count."""
    states, out, hpms = {}, {}, {}
    for r in index:
        if r["theme"] == theme and r["km"]:
            n = (r["km"] if r["km_once"] is None else r["km_once"]) * (1 - ((r.get("km_doubtful") or 0) + (r.get("km_left_out") or 0)
                                                                              + (json.loads(r["flags_sound"]).get(without, {}).get("km", 0) if without else 0)) / r["km"])
            place = (r["continent"], r["country"], r["state"])
            if r.get("source") in hpms_years.SOURCES.get(theme, {}).values():
                km, box = hpms.get(place, (0, None))
                hpms[place] = (km + n, around(box, r.get("box")) if place in hpms else r.get("box"))
            else:
                states.setdefault(place, []).append((n, r.get("box")))
    for place, both in hpms.items():
        states.setdefault(place, []).append(both)
    countries = {}
    for (continent, country, state), sources in states.items():
        km, taken = 0, []
        for n, box in sorted(sources, key=lambda s: -s[0]):
            if all(apart(box, b) for b in taken):
                km, taken = km + n, [*taken, box]
        parts = countries.setdefault((continent, country), [0, 0])
        parts[state != "countrywide"] += km
    for (continent, _), parts in countries.items():
        out[continent] = out.get(continent, 0) + max(parts)
    return out


BOXES = (("at", "Vienna", (16.2, 48.1, 16.55, 48.33)), ("no", "Oslo", (10.6, 59.85, 10.9, 60)), ("fi", "Helsinki", (24.8, 60.1, 25.2, 60.3)), ("nl", "Utrecht", (5, 52.03, 5.2, 52.15)), ("us", "Columbus, Ohio", (-83.2, 39.85, -82.8, 40.15)))


def example_places(index):
    """What the queries of the README ask for: places that this edition has limits of, so that every query gives rows. `release check` runs them."""
    limits = [r for r in index if r["theme"] == "speed_limits" and r["rows_with_value"]]
    if not limits:
        return {}
    for country, name, box in BOXES:
        state = "oh" if country == "us" else None
        if here := [r for r in limits if r["country"] == country and r["state"] == (state or r["state"])]:
            return {"place_name": here[0]["country_name"], "place_country": country, "box_name": name, "box_where": f"country = '{country}'" + (f" AND state = '{state}'" if state else ""), "box": ", ".join(map(str, box)), "box_rows": rows_near(box)}
    r = max(limits, key=lambda r: (r["box"] is not None, r["rows_with_value"]))
    return {"place_name": r["country_name"], "place_country": r["country"], "box_name": r["country_name"], "box_where": f"country = '{r['country']}'", "box": ", ".join(map(str, box := r["box"] or (-180, -90, 180, 90))), "box_rows": rows_near(box)}


def rows_near(box):
    """SQL for the query of the README: with it a reader skips the parts of a file that are elsewhere, which DuckDB 2.0.1 does not do for ST_Intersects on lines in plain WKB."""
    return "l.bbox.xmin <= {2} AND l.bbox.xmax >= {0} AND l.bbox.ymin <= {3} AND l.bbox.ymax >= {1}".format(*box)


def kinds_of_limits(share):
    """How sure the limits are, in a sentence; a kind that no row has is not named. share: {basis: share of the km}."""
    words = {"posted": "{} are marked as set for this road by a sign, an order or a register", "unknown": "for {} the publisher does not say whether the limit is on a sign or a general rule",
             "statutory_default": "{} are general rules", "estimated": "{} were worked out by the publisher"}
    parts = [w.format("less than 1%" if share[b] < .005 else f"{share[b]:.0%}") for b, w in words.items() if share.get(b)]
    if list(filter(share.get, words)) == ["unknown"]:
        return "No publisher in this release says whether a limit is on a sign or a general rule."
    return "By length, " + ", ".join(parts[:-1]) + ", and " * (len(parts) > 1) + parts[-1] + "." if parts else ""


def readme(repo, there, values):
    return filled(provenance.american((repo / "rst/release_readme.md").read_text(encoding="utf-8")), there | ({"row_key"} if ROW_KEYS else set()), values)


def figures(index, edition, report, repo, renumbered=None, replaced=(), batch=False, gone=None, off=(), corrections=()):
    """(words that are true of this edition, {name: value}) for README.md and FIELDS.md."""
    count = lambda rows: len({r["source"] for r in rows})
    once = [road_km(index, "speed_limits"), road_km(index, "traffic", without=GROUPED)]
    grouped = {k: max(0, v - once[1].get(k, 0)) for k, v in road_km(index, "traffic").items()}
    once.append(grouped)
    lines = [(n.replace("-", " ").title(), [r for r in index if r["continent"] == n], [km.get(n, 0) for km in once]) for n in sorted({r["continent"] for r in index})]
    table = "\n".join(f"| {name} | {count(rows)} | {a:,.0f} | {b:,.0f} |" + (f" {c:,.0f} |" if any(grouped.values()) else "") for name, rows, (a, b, c) in [*lines, ("**All**", index, [sum(km.values()) for km in once])])
    used = sorted({f"<name>_{m[1]}" if (m := ENDING.fullmatch(f)) else f for r in index for f in json.loads(r["flags"])})
    known = meanings(repo)
    limits = [r for r in index if r["theme"] == "speed_limits"]
    general = general_limits.sentence(sum(r.get("km_general_rule") or 0 for r in limits if r["country"] == "us"), general_limits.IN_FILES)  # empty with the switch off
    doubtful = {theme: sum(r["km_doubtful"] for r in index if r["theme"] == theme) for theme in ("speed_limits", "traffic")}
    left = {theme: sum(r["km_left_out"] for r in index if r["theme"] == theme) for theme in hpms_years.SOURCES}
    hpms = {theme: sum(r["km_left_out"] for r in index if r["theme"] == theme and r["source"] in both.values()) for theme, both in hpms_years.SOURCES.items()}
    one_side = "".join(f" In `{k['source']}` the publisher marks the other side of divided roads; {sum(r['km_left_out'] for r in index if r['source'] == k['source']):,.0f} km of rows for it are left out here."
                       for k in known_of(repo, "other_side") if any(r["source"] == k["source"] for r in index))
    no_road = sum(r["km_no_road"] for r in index if r["theme"] in left)
    has_fills = {t for t in KINDS for r in index if r["theme"] == t and r["source"] in hpms_years.FILLS}
    values_of = {}
    for name, v in ((name, v) for r in index if r["theme"] == "road_attributes" for name, v in json.loads(r["attributes"]).items()):
        values_of[name] = [a + b for a, b in zip(values_of.get(name, (0, 0)), (v["km_one_side"], v["km_not_suspected"]))]
    by_source = {}
    for r, name, v in ((r, name, v) for r in index if r["theme"] == "road_attributes" for name, v in json.loads(r["attributes"]).items()):
        by_source[r["source"], name] = [a + b for a, b in zip(by_source.get((r["source"], name), (0, 0)), (v["km_one_side"], v["km_not_suspected"]))]
    filled_in = sorted((s, name, a, b) for (s, name), (a, b) in by_source.items() if a - b >= max(1000, a / 2))
    whole = [k for k in unsound_tables(repo) if any(k["source"] == r["source"] for r in index)]
    for source in sorted({r["source"] for r in index} & set(hpms_years.SOURCES["speed_limits"].values())):
        here = {f"{r['country']}-{r['state']}".upper().removesuffix("-COUNTRYWIDE") for r in index if r["source"] == source and r["theme"] == "speed_limits"}
        whole += [{"name": f"all limits of {k['name']} in `{source}`" if k["road_class"] == hpms_years.OTHERS else f"{k['name']}'s limits on `{k['road_class']}` in `{source}`",
                   "reason": k["why"]} for k in hpms_years.wrong(source) if k["state"] in here and not left_out(repo, source, k)]
    part, base = "", base_of(repo)
    query = lambda theme, state="": (f"SET VARIABLE files = (SELECT list(url) FROM '{base}/{edition}/index.parquet' WHERE type = '{theme}' AND dataset LIKE 'us_fhwa_hpms_202%'{state});\n"
                                     + hpms_years.query("getvariable('files')", theme, f"{base}/{edition}/{hpms_years.FILE.name}"))
    for theme, name in (("speed_limits", "release_readme_hpms.md"), ("traffic", "release_readme_hpms_volumes.md")):
        if both_years(index, theme):
            older = sorted({r["state"] for r in index if (r["theme"], r["source"]) == (theme, hpms_years.SOURCES[theme]["2024"])})
            part += provenance.american((repo / "rst" / name).read_text()).replace("{{query}}", query(theme, f" AND state = '{'ga' if 'ga' in older else older[0]}'")).replace("{{renumbered}}", f"{(renumbered or {}).get(theme, 0):,.0f}")
    if has_fills:
        names = [f"`{i}`" for i in sorted({r["source"] for r in index} & set(hpms_years.FILLS))]
        part += (repo / "rst/release_readme_hpms_fills.md").read_text().replace("{{fills}}", " and ".join(filter(None, (", ".join(names[:-1]), names[-1]))))
    def km_of(column, key):
        return f"{sum(json.loads(r[column]).get(key, {}).get('km', 0) for r in limits):,.0f}"
    kinds = {b: sum(json.loads(r["basis_sound"]).get(b, {}).get("km", 0) for r in limits) for b in ("posted", "statutory_default", "estimated", "unknown")}
    kinds = {b: km / (sum(kinds.values()) or 1) for b, km in kinds.items()}
    road = {name: sum(r["km_once"] or 0 for r in index if r["theme"] == "road_attributes" and name in json.loads(r["attributes"])) for name in values_of}
    words = {"speed_limits": "limits along roads", "speed_limit_areas": "limits for every road inside an outline (Japan)", "traffic": "traffic volumes", "observed_speeds": "mean speeds that were driven, not limits (Seoul)", "road_attributes": "lanes, surface, roughness, widths and more"}
    values = {"edition": edition, "no_warranty": f"{NO_WARRANTY}\n\n{NO_CONDITION}", "folder": f"{edition}/".ljust(36), "sources": count(index), "tables": len(index), "gigabytes": f"{sum(r['bytes'] for r in index) / 1e9:.1f}", "by_continent": table, "base": base, "report": report or "REPORT ADDRESS NOT DECIDED",
              "themes": ("\n" + " " * 36).join(f"{t}: {w}" for t, w in words.items() if any(r["theme"] == t for r in index)), "kinds": kinds_of_limits(kinds), **example_places(index),
              "credit_ids": ", ".join(lit(s) for s in sorted({r["source"] for r in index}, key=lambda s: (-sum(r["km"] or 0 for r in index if r["source"] == s), s))[:2]),
              "corrections": "\n".join(f"- {k['short']}" for k in corrections),
              "km_suspected": km_of("flags_sound", "suspected_class_default"), "general_rule": general, "query_limits": query("speed_limits") if both_years(index, "speed_limits") else "", "hpms": part,
              "attributes": "\n".join(f"| `{k}` | {a:,.0f} | {'' if not road[k] else f'{min(1, a / road[k]):.0%}'} | {b:,.0f} |" for k, (a, b) in sorted(values_of.items(), key=lambda x: -x[1][0])),
              "filled_in": "\n".join(f"| `{s}` | `{name}` | {a:,.0f} | {b:,.0f} |" for s, name, a, b in filled_in),
              "doubtful": f"{doubtful['speed_limits']:,.0f} km of limits" + (f" and {doubtful['traffic']:,.0f} km of volumes" if doubtful["traffic"] >= 1 else ""), "no_road": f"{no_road:,.0f}",
              "not_sound": "\n".join(["Probably wrong, though the rows have no flag:", "", *(f"- {k['name']}: {k['reason']}" for k in whole), "", ""]) if whole else "",
              "left_out": (one_side.strip() + ("" if not any(hpms.values()) else f" The {'' if has_fills else 'two '}HPMS releases count as one source, by the rule in `{hpms_years.FILE.name}`; {hpms['speed_limits']:,.0f} km of rows with a limit and {hpms['traffic']:,.0f} with a volume are left to the other year"
                                                   " or are the other side of a divided road.")).strip() + "\n\n" * bool(one_side or any(hpms.values())),
              "rows_limits": f"{sum(r['km'] for r in limits):,.0f}", "rows_traffic": f"{sum(r['km'] for r in index if r['theme'] == 'traffic'):,.0f}",
              "replaced": "".join(f"\n- `{source}`: {text}" for source, text in replaced), "flags": "\n".join(f"| `{f}` | {known.get(f, 'NOT EXPLAINED')} |" for f in used)}
    there = {r["theme"] for r in index} | {r["country"] for r in index} | {r["source"] for r in index} | {f for r in index for f in json.loads(r["flags"])}
    there |= {k for k, yes in {"general_rule": general, "filled_in": filled_in, "batch": batch, "since": gone is not None, "withdrawn": off, "corrections": corrections, "whole": whole, "wrong": any(doubtful.values()), "no_road": no_road >= 1, "replaced": replaced, "hpms": part,
                               "hpms_years": any(both_years(index, t) for t in hpms_years.SOURCES), "hpms_limits": both_years(index, "speed_limits"), "hpms_fills": has_fills,
                               "ohio": any((r["source"], r["state"], r["theme"]) == ("us_fhwa_hpms_2025", "oh", "speed_limits") for r in index)}.items() if yes}
    return there, values


KINDS = {"speed_limits": "speed limits", "speed_limit_areas": "speed limits", "traffic": "traffic volumes", "observed_speeds": "observed speeds", "road_attributes": "road attributes"}


def news(index, before, gone, edition, repo, off=()):
    """RELEASE-NOTES.md, one page for people who use the edition before. before: the rows of its index."""
    had, new, alike = {r["id"] for r in before}, {}, {}
    for r in index:
        if r["id"] not in had:
            sources, kinds = new.setdefault(r["country_name"], ({}, {}))
            sources[r["id"]] = kinds[KINDS[r["theme"]]] = None
    for country, found in sorted(new.items()):  # one line for the countries of one source
        alike.setdefault(json.dumps([*map(list, found)]), []).append(country)
    fixed = [k["text"] for k in known_of(repo, "corrections") if k["file"] in {x for r in before for x in names_of(r)}]
    n, lost = {c: sum(r["change"] == c for r in index) for c in ("new", "changed", "same_rows", "unchanged")}, {}
    named, countries = state_names(repo), {r["country"]: r["country_name"] for r in before}
    passed_on = {}  # share-alike sources of the edition before: a section of their own
    for r in (r for r in before if r["path"] in {g["path"] for g in gone if g["reason"] == GONE_ALIKE}):
        passed_on.setdefault((r["country_name"], r["id"], r["publisher"], r["license_name"], r["license_url"]), {})[KINDS[r["theme"]]] = None
    gone = [g for g in gone if g["reason"] != GONE_ALIKE]
    for g in sorted(gone, key=lambda g: (g["id"], g["reason"], g["country"], g["state"])):
        area = edition_jumps.area_of(g)
        lost.setdefault((g["id"], KINDS[g["theme"]], g["reason"]), []).append(named.get(area, area) if "-" in area else countries[g["country"]])
    values = {"edition": edition, "no_warranty": NO_WARRANTY, "before": max(r["edition"] for r in before), "alike": "\n".join(f"- `{i}`: {who}, {country}, {' and '.join(kinds)}, [{name}]({url})" for (country, i, who, name, url), kinds in sorted(passed_on.items())), "corrections": "\n\n".join(fixed), "withdrawn": "".join(f"\n- `{w['path']}`: {w['reason']}" for w in off), "attribute_sources": str(len({r["id"] for r in index if r["theme"] == "road_attributes"})),
              "new": "\n".join(f"- **{', '.join(countries)}:** {', '.join(kinds)} ({', '.join(f'`{s}`' for s in sources)})" for found, countries in alike.items() for sources, kinds in [json.loads(found)]) or "No source is new.",
              "changed": f"Of {len(index)} tables {n['new']} are new, {n['changed']} changed and {n['unchanged'] + n['same_rows']} did not." + (f" {n['same_rows']} of the last were only written anew, with the same rows." if n["same_rows"] else ""), "gone": "".join(f"\n- `{i}`, {kind}, {', '.join(places) if len(places) < 4 else f'{len(places)} places'}: {why or 'NO REASON'}" for (i, kind, why), places in lost.items())}
    there = {k for k in ("corrections", "withdrawn", "gone", "alike") if values[k]} | ({"row_key"} if ROW_KEYS and any(r["schema_version"] in ("1.0", "2.0", "2.1") for r in before) else set()) | ({"new_form"} if any(r["schema_version"] == "1.0" for r in before) else set()) | ({"new_columns"} if any(r["schema_version"] in ("1.0", "2.0") for r in before) else set())
    there |= {"license_facts"} if any("osm_import" not in r for r in before) else set()
    there |= {"new_names"} if any(float(r["schema_version"]) < 3 for r in before) else set()
    there |= {"complete"} if values["before"] <= LAST_PARTIAL else set()
    there |= {"from_before_1225"} if values["before"] < "2026-12-25" else set()  # the notes of 2026-12-25.0 said it
    there |= {"new_signs"} if any(r["source"] == "fr_signalisation_vma" and r["id"] not in had for r in index) else set()
    there |= {"bbox"} if any(r["schema_version"] in WITHOUT_BOXES and r.get("shape") != "none" for r in before) else set()  # those without lines or points stay as they are
    there |= {r["source"] for r in index} | {"at"} & {r["country"] for r in index if r["source"].startswith("at_gip")} | ({"credits"} if any(r["source"].startswith(("at_gip", "fi_digiroad_attributes")) for r in index) else set()) | {"road_attributes", "traffic"} & {r["theme"] for r in index} | ({"new_theme"} if not any(r["theme"] == "road_attributes" for r in before) else set())
    return filled(provenance.american((repo / "rst/release_notes.md").read_text(encoding="utf-8")), there, values)


def filled(text, there, values):
    """A template: {{?at}}...{{/at}} stays only if `at` is in `there`; {{name}} is the value."""
    while (less := re.sub(r"\{\{\?([\w-]+)\}\}(.*?)\{\{/\1\}\}", lambda m: m[2] if m[1] in there else "", text, flags=re.S)) != text:
        text = less
    return re.sub(r"\{\{(\w+)\}\}", lambda m: str(values[m[1]]), text)


def standard(con, tables):
    """{theme: [(column, type)]}, the columns most tables of a theme have, with the optional ones where some table has them."""
    out = {}
    for theme in {t for t, _ in tables}:
        longest = max((c for t, c in tables if t == theme), key=len)
        out[theme] = longest
    return out


def check(home, land=None, known=None, workers=None):
    """[(check, what was looked at, failures)]. land: the borders of rst/borders.py, or Natural Earth's admin_1 shapefile, to see whether lines lie in their country.
    known: findings that may stay, as in release_known.yaml. workers: how many processes, if RST_WORKERS is not to say it. What is asked of every table is asked by jobs, one for a table and a question; the answers come in the order of the index."""
    with side_by_side.Workers(at_work, ({"home": home, "land": land},), workers) as work:
        return checks(work, home, land, known or {})


def checks(work, home, land, known):
    con, results = work.here.con, []
    def explained(kind, source):
        return "|".join(f"(?:{k['text']})" for k in known.get(kind) or [] if k["source"] == source)
    def report(name, looked_at, failures):
        results.append((name, looked_at, list(failures)))
        print(f"{'FAILED' if results[-1][2] else 'ok':6} {name}: {looked_at}" + "".join(f"\n       {x}" for x in results[-1][2][:20]), flush=True)
    listed = home.parent / f"{home.name}.files.csv"
    listed.unlink(missing_ok=True)  # at once, so that no old list stands if this stops halfway
    def save():
        write(home.parent / f"{home.name}.checks.csv", as_csv([{"check": n, "looked_at": w, "failures": len(f), "details": " | ".join(f)} for n, w, f in results], ("check", "looked_at", "failures", "details")))
        return results
    def stop_here(name, why):
        report(name, why, [why])
        return save()
    full = read_index(home / "index.csv")
    complete = home.name > LAST_PARTIAL
    index = [r for r in full if r["last_changed_in"] == home.name]  # the others were written and looked at in an older edition: every byte of them is read and compared, and no rule of today is held against them
    older = [r for r in full if r["last_changed_in"] != home.name]
    if (home / "withdrawn.csv").exists():  # with the copies in other editions, which release_known.yaml does not name
        known = known | {"withdrawn": [*(known.get("withdrawn") or []), *csv.DictReader((home / "withdrawn.csv").read_text(encoding="utf-8").splitlines())]}
    there = {str(p.relative_to(home)) for p in home.rglob("*") if not p.is_dir() and not p.name.startswith("._")}
    here = [r for r in full if r["path"].startswith(home.name + "/")]
    tables, inside = {r["path"]: home.parent / r["path"] for r in index}, {r["path"].removeprefix(home.name + "/") for r in here}
    folders = {r["path"].removeprefix(home.name + "/").rsplit("/", 1)[0] for r in index}
    taken = {p.rsplit("/", 1)[0] for p in inside} - folders  # those that did not change
    past = edition_jumps.before_path(home.parent, home.name)
    with open(home / "changes.csv", newline="", encoding="utf-8") as fh:
        gone = [r for r in public_names.rows(fh) if r["change"] == "gone"]
    allowed = {"README.md", "ATTRIBUTION.md", "SOURCES.csv", "FIELDS.md", "index.csv", "index.parquet", "changes.csv"} | ({hpms_years.FILE.name} if any(both_years(full, t) for t in hpms_years.SOURCES) else set()) | ({"withdrawn.csv"} if known.get("withdrawn") else set()) | ({NEWS} if past.exists() else set()) | ({KEYS} if past.exists() and with_keys(edition_jumps.read(past)) else set()) | ({SHARES} if any(r["theme"] == "road_attributes" for r in full) else set())
    papers = {f"{d}/{n}": (home / d / n).read_text(encoding="utf-8") for d in folders | taken for n in ("LICENSE.txt", "ATTRIBUTION.txt", NOTES) if (home / d / n).exists()}
    notes_ = {d: json.loads(papers.get(f"{d}/{NOTES}", "{}")) for d in folders | taken}
    extra = {f"{d}/{n}" for d in folders | taken for n in ("LICENSE.txt", "ATTRIBUTION.txt", NOTES, *notes_[d].get("passed_on_from_publisher", []))}
    report("every file is in the index, and the other way round", f"{len(there)} files", sorted(there ^ (allowed | extra | inside)))
    notes_ = {d: m for d, m in notes_.items() if d in folders}
    if complete:
        report("every table stands in the folder of this edition", f"{len(full)} tables", [r["path"] for r in full if r["edition"] != home.name or not r["path"].startswith(home.name + "/")])
    today = datetime.datetime.now(datetime.UTC).date().isoformat()
    sizes = {r["path"]: int(r["bytes"]) for r in full}
    def ask(what, fn, paths):
        """One job for each table: fn(what at_work() gives, its path in the index)."""
        return work.each(what, fn, list(paths), sizes.get)
    def answers(jobs, paths):
        return list(zip(paths, work.values(jobs)))
    every = full if complete else index
    there_ = [r["path"] for r in every if (home.parent / r["path"]).exists()]
    whole = dict(answers(ask("reading in full", decoded, there_), there_))
    report("size and SHA-256 as in the index", f"{len(every)} tables",
           [r["path"] for r in every if r["path"] not in whole or whole[r["path"]]["bytes"] != int(r["bytes"]) or whole[r["path"]]["sha256"] != r["sha256"]])
    report("every column of every table is decoded in full", f"{len(whole)} tables, {sum(w['rows'] or 0 for w in whole.values()):,} rows, {sum(w['bytes'] for w in whole.values()) / 1e9:.2f} GB, on {today}"
           + (f"; {len(safely.CACHED)} files came partly from memory and not from the disk" if safely.CACHED else ""),
           [f"{r['path']}: {w['error'] or str(w['rows']) + ' rows, not ' + r['rows']}" for r in every if (w := whole.get(r["path"])) and (w["error"] or w["rows"] != int(r["rows"]))])
    if results[-1][2] or results[-2][2]:  # what follows reads these tables and would stop at the first bad page
        return stop_here("the rest of the checks", "not looked at, because of damaged or missing tables")
    paths, drawn = [r["path"] for r in index], {r["path"]: r for r in index if r["shape"] != "none"}
    roads = [r["path"] for r in index if r["theme"] == "road_attributes"]
    asked = {}  # all at once, so that no process waits for the largest table of one question
    if with_keys(index):
        asked["alone"] = ask("keys", keys_twice, paths)
    asked["rows"] = work.each("texts in the rows", private_in, [(p, explained("rows", p.split("/")[-2])) for p in paths], lambda x: sizes[x[0]], lambda x: x[0])
    asked |= {"names": ask("names", names_in, paths), "form": ask("Overture's form", odd_form, paths), "both": ask("lanes", total_of_both, roads), "opposite": ask("the other side", lanes_opposite, roads), "shapes": ask("shapes", odd_shapes, drawn), "boxes": ask("boxes", odd_boxes, drawn)}
    pages = {p: (home / p).read_text(encoding="utf-8") for p in ("README.md", "FIELDS.md", NEWS) if (home / p).exists()}
    asked["queries"] = work.each("queries in the papers", queries_of, [(full, p, t) for p, t in pages.items()], name=lambda x: x[1])
    asked["land"] = work.each("shapes in their country", stray, with_shapes(drawn, tables, known.get("places") or []), lambda x: x[1].stat().st_size, lambda x: x[0]) if land else []
    then = {edition_jumps.key(o): o for o in edition_jumps.read(past)} if past.exists() else {}
    report("a table that did not change is byte for byte that of the edition before, and so are its papers", f"{len(older)} tables", [f"{r['path']}: {x}" for r in older for x in [not_as_then(home.parent, r, then.get(edition_jumps.key(r)))] if x])
    off = {w["path"] for w in known.get("withdrawn") or []}
    bytes_off = {o["sha256"] for o in then.values() if o["path"] in off}
    report("no withdrawn file is in the index", f"{len(off)} withdrawn", sorted(r["path"] for r in full if r["path"] in off or r["sha256"] in bytes_off))
    home_ = {(k["source"], k["area"], k["theme"]) for k in known.get("leave_out") or [] if not k.get("rows")}
    report("no table that release_known.yaml leaves out", f"{len(home_)} tables", [r["path"] for r in full if (r["id"], edition_jumps.area_of(r), r["theme"]) in home_])
    report("nothing is gone without a reason", f"{len(gone)} tables", [r["path"] for r in gone if not (r["reason"] or "").strip()])
    if past.exists():
        jumps, accepted = edition_jumps.problems(con, home.parent, full, edition_jumps.read(past), home.name, each=lambda pairs: work.values(work.each("jumps", jumped, pairs, lambda x: sizes[x[1]["path"]], lambda x: x[1]["path"])), known=with_gone(known, gone))
        report("no odd jump against the edition before", f"{sum(o['fingerprint'] != r['fingerprint'] for r in full for o in edition_jumps.read(past) if edition_jumps.key(o) == edition_jumps.key(r))} changed tables" + "".join(f"; {x}" for x in accepted), jumps)
    else:
        report("no odd jump against the edition before", "the first edition" if not older else "not compared", ["build it again: the index of the edition before is not beside it"] if older else [])
    looked = f"{sum(r['theme'] == 'road_attributes' for r in full)} tables of road attributes"
    for name, found in zip((f"no more km of road than {WIDEST} times the widest attribute", "no attribute on more road than there is", f"no attribute on less than {THIN:.1%} of the road without a word about it"), odd_sums(full, known)):
        report(name, looked, found)
    if with_keys(index):
        report("every row has a row_key of its own", f"{len(index)} tables", [f"{p}: {n} rows" for p, n in answers(asked["alone"], paths) if n])
    if past.exists() and with_keys(edition_jumps.read(past)):
        kept, lost = keys_kept(work, home.parent, index, edition_jumps.read(past), known, home.name)
        write(home.parent / f"{home.name}.keys.csv", as_csv(kept, ("path", "before", "rows_before", "rows", "kept", "share", "same_files")))
        report("rows keep their row_key", f"{len(kept)} tables that are written anew, {sum(k['same_files'] for k in kept)} of them from the same files; all shares are in {home.name}.keys.csv"
               + "".join(f"; {k['path']}: {k['share']:.1%}" for k in sorted(kept, key=lambda k: k["share"])[:3]), lost)
    report(f"no table above {LARGEST // 10**6} MB", f"largest {max((int(r['bytes']) for r in full), default=0) / 1e6:.0f} MB", [f"{r['path']}: {int(r['bytes']) / 1e6:.0f} MB" for r in full if int(r["bytes"]) > LARGEST])
    report("the address of the files is set", "index.csv", [NOT_SET] if any(not r["url"].endswith("/" + urllib.parse.quote(r["path"])) or r["url"].startswith(NOT_SET) for r in full) else [])
    latest = home.parent / "latest"
    if (latest / "latest.json").exists() and public_names.ours(json.loads((latest / "latest.json").read_text()))["edition"] == home.name:
        same = ("index.csv", "index.parquet", "SOURCES.csv", *["withdrawn.csv"] * (home / "withdrawn.csv").exists())
        report("latest/ is this edition", f"{len(same) + 1} files", [n for n in same if not (latest / n).exists() or (latest / n).read_bytes() != (home / n).read_bytes()])
    n = con.execute(f"select count(*) from read_parquet({lit(home / 'index.parquet')})").fetchone()[0]
    report("index.parquet has the rows of index.csv", f"{n} rows", [] if n == len(full) else [f"{n} and {len(full)}"])

    texts = {p: (home / p).read_text(encoding="utf-8", errors="replace") for p in sorted(there) if not p.endswith(".parquet") and not any(p.startswith(d + "/") for d in taken)}
    metas = {p: provenance.read_metadata(con, f) for p, f in tables.items()}
    texts |= {f"{p} (metadata)": "\n".join(f"{k}: {v}" for k, v in m.items() if k != "geo") for p, m in metas.items()}
    user = re.escape(pathlib.Path.home().name)
    source_in = lambda p: p.split("/")[-2] if "/" in p else ""
    texts = {p: re.sub(x, "", t) if (x := explained("texts", source_in(p))) else t for p, t in texts.items()}
    report("no address from before the move", f"{len(texts)} texts" if home.name not in hosting.BEFORE["editions"] else "not looked at: this edition was made before it",
           [f"{p}: {', '.join(found[:3])}" for p, t in texts.items() if (found := hosting.old_in(t, home.name))])
    report("no made-up address", f"{len(texts)} texts", [f"{p}: {t[max(0, m.start() - 40):m.end() + 20]!r}" for p, t in texts.items() if (m := re.search(MADE_UP, t))])
    ours = {f"{d}/{NOTES}, {k}": str(m.get(k) or "") for d, m in notes_.items() for k in ("known_faults", "coverage", "origin_of_values", "heavy_vehicles", "conditions", "part_of_the_source")} | {"changes.csv": "\n".join(r["reason"] or "" for r in gone)}
    report("nothing about how we worked", f"{len(ours)} texts", [f"{p}: {t[max(0, m.start() - 60):m.end() + 40]!r}" for p, t in ours.items() if (m := re.search(WORKING, re.sub(r"https?://\S+", "", t)))])
    texts = {p: re.sub(rf"{re.escape(REPO_URL)}|{hosting.OLD.pattern}", "", t) for p, t in texts.items()}  # the owner's name may stand there
    for name, pattern in (PRIVATE | {"user or computer name": rf"(?i:\b(?:{user}|{re.escape(os.uname().nodename.split('.')[0])})\b)", "internal name": INTERNAL}).items():
        report(f"no {name} in papers and table metadata", f"{len(texts)} texts",
               [f"{p}: {t[max(0, m.start() - 40):m.end() + 40]!r}" for p, t in texts.items() for m in [re.search(pattern, t)] if m])
    bad = {k: [] for k in PRIVATE}
    for p, found in answers(asked["rows"], paths):
        for k, n, example in found:
            bad[k].append(f"{p}: {n} rows, such as {example!r}")
    for k, found in bad.items():
        report(f"no {k} in the rows", f"text columns of {len(tables)} tables", found)

    cols = {r["path"]: columns_of(con, tables[r["path"]]) for r in index}
    norm = standard(con, [(r["theme"], cols[r["path"]]) for r in index])
    report("the same columns and types in the same order", f"{len(tables)} tables; {', '.join(sorted(OPTIONAL))} may be missing",
           [f"{r['path']}: {set(cols[r['path']]) ^ set(norm[r['theme']])}" for r in index
            if [c for c in norm[r["theme"]] if c in cols[r["path"]]] != cols[r["path"]] or {c for c, _ in set(norm[r["theme"]]) - set(cols[r["path"]])} - OPTIONAL])
    names = dict(answers(asked["names"], paths))
    report("rows name the source and area of the index", f"{len(tables)} tables", [f"{r['path']}: {names[r['path']]}" for r in index if int(r["rows"]) and names[r["path"]] !=
                                                                                 ([r["source"]], [r["country"] + ("" if r["state"] == "countrywide" else f"-{r['state']}")])])
    want = {c: t for c, t, *_ in con.execute("describe select " + ", ".join(f"null::{t} as {c}" for c, t in overture_form.TYPES.items())).fetchall()}
    report(f"Overture's columns have the types of its release {overture_form.RELEASE}", f"{len(tables)} tables", [f"{p}: {c}" for p, cs in cols.items() for c, t in cs if c in want and t != want[c]])
    form = dict(answers(asked["form"], paths))
    report("no row claims an id of Overture's, and a limit is in speed_limits or has the reason why not", f"{len(tables)} tables",
           [p for p, (claims, _) in form.items() if claims])
    limits = [p for p, cs in cols.items() if "speed_limits" in dict(cs)]
    report("speed_limits has no limit with a doubt, as the README says", f"{len(limits)} tables of limits; a filled one is posted or unknown and has none of {len(overture_form.NOT_SET_HERE)} flags",
           [f"{p}: {form[p][1]} rows" for p in limits if form[p][1]])
    report("lane_count on one side of a road is not the total of both", "road_attributes, where the publisher gives the side's own number too", [f"{p}: {n} rows; {LACKS_TOTAL}" for p, n in answers(asked["both"], roads) if n])
    report("lanes on the other side of divided roads are that side's own", "road_attributes, against the nearest inventory line",
           [f"{p}: {t}" for p, found in answers(asked["opposite"], roads) for t in found if not opposite_lanes.answered(t, pathlib.PurePath(p).parts[-2], known)])
    versions = {m.get("schema_version") for m in metas.values()}
    report("one schema version", f"{len(tables)} tables", [] if len(versions) == 1 else sorted(map(str, versions)))
    if index and all(r["schema_version"] not in WITHOUT_BOXES for r in index):
        report("every shape has a box around it, and the metadata name the boxes", f"{len(drawn)} tables with shapes", [f"{p}: {x}" for p, found in answers(asked["boxes"], drawn) for x in found])
    broken = [f"{p}: {null} rows without a shape and without the flag, {invalid} not valid" for p, (null, invalid) in answers(asked["shapes"], drawn) if null or invalid]
    report("shapes are there and valid", f"{len(drawn)} tables with shapes", broken)
    if land:
        report("shapes lie in their country, and in their state where the borders have it", f"{len(drawn)} tables, on a grid of 0.05 degrees, {borders.SLACK} degrees of margin", [x for x in work.values(asked["land"]) if x])
    else:
        report("shapes lie in their country", "not looked at", [f"make {borders.path()} with `python -m rst.borders`, or give --borders"])

    ours_ = {p: re.sub(provenance.NOT_OURS, "", (home / p).read_text().replace("```", "")) for p in ("README.md", "FIELDS.md", NEWS) if (home / p).exists()} | {f"columns of {p}": ", ".join(c for c, _ in cs) for p, cs in cols.items()}
    ours_ |= {f"{p} (metadata)": ", ".join(m) for p, m in metas.items()} | {f"{p}, first line": (home / p).read_text().split("\n")[0] for p in ("index.csv", "SOURCES.csv", "changes.csv")}
    report("American spelling in our own words", f"{len(ours_)} texts", [f"{p}: {', '.join(found)}" for p, t in ours_.items() if (found := sorted(set(re.findall(BRITISH, t.replace("_", " ")))))])

    by_folder = [(d, json.loads(papers.get(f"{d}/{NOTES}", "{}")), papers.get(f"{d}/LICENSE.txt", ""), papers.get(f"{d}/ATTRIBUTION.txt", "")) for d in folders]
    credits = (home / "ATTRIBUTION.md").read_text()
    report("licence, link and credit line present", f"{len(by_folder)} folders and ATTRIBUTION.md",
           [d for d, m, l, a in by_folder if not all(m.get(k) for k in ("license", "license_name", "license_url", "terms_url", "attribution"))
            or m["license_url"] not in l or m["license_name"] not in l or m["attribution"] not in l or m["attribution"] not in a or linked(m["attribution"]) not in credits])
    report("credit in the tables' own metadata is the one in the papers", f"{len(tables)} tables",
           [r["path"] for r in index for m in [metas[r["path"]]] if (m["attribution"], m["license"], m["license_name"], m["license_url"], m.get("last_changed_in") or m.get("edition")) != (r["attribution"], r["license"], r["license_name"], r["license_url"], r["last_changed_in"])])
    if home.name <= LAST_ALIKE:
        report("share-alike data only in its own tree", f"{len(index)} tables", [r["path"] for r in index if license_use.share_alike(r["license"], r["license_name"]) != (r["group"] == ALIKE) or not r["path"].startswith(f"{home.name}/{r['group']}/")])
    else:
        report("no share-alike data", f"{len(full)} tables", [r["path"] for r in full if is_alike(r) or not r["path"].startswith(f"{r['edition']}/{OPEN}/")])
    kept = home.parent / f"{home.name}.commits.csv"
    commits = {r["path"]: r["converter_commit"] for r in csv.DictReader(kept.read_text(encoding="utf-8").splitlines())} if kept.exists() else {}
    report("written by committed code", f"{len(tables)} tables, by {kept.name}", [p for p in tables if uncommitted(commits.get(p))])
    report("what may stay has a reason", "release_known.yaml", foresee.without_reason(known))
    report("the papers are finished", ", ".join(pages), [f"{p}: {w}" for p, t in pages.items() for w in ("NOT EXPLAINED", "NOT DECIDED", "NO REASON", "{{", "`rst/") if w in t])
    one_line = lambda text: " ".join(text.split())
    report("the notice that there is no warranty is in the README, in the notes and beside each table", f"{len(pages)} pages, {len(folders)} folders, {len(metas)} tables",
           ["README.md: the section `No warranty` is missing or has other words"] * (f"## No warranty {NO_WARRANTY} {NO_CONDITION}" not in one_line(pages["README.md"]))
           + [f"{NEWS}: the notice is missing"] * (NEWS in pages and NO_WARRANTY not in one_line(pages[NEWS])) + ["ATTRIBUTION.md: the notice is missing"] * (NO_WARRANTY not in one_line(credits))
           + [f"{d}: the notice, or the link to the publisher's own, is missing" for d, m, l, _ in by_folder if NO_WARRANTY not in (m.get("no_warranty") or "") or NO_WARRANTY not in l or (own := m.get("publisher_on_warranty")) and (own not in l or own not in credits)]
           + [f"{p} (metadata): the notice is missing" for p, m in metas.items() if NO_WARRANTY not in (m.get("no_warranty") or "")])
    report("every state has a name", "index.csv; the names are in website/regions.csv", sorted({f"{r['country']}-{r['state']}".upper() for r in full if r["state"] != "countrywide" and not r["state_name"]}))
    report("the queries in the papers run and give rows", f"{sum(t.count('```sql') for t in pages.values())} queries", [x for found in work.values(asked["queries"]) for x in found])
    last = home.parent / "latest"
    if not any(f for *_, f in results):  # publish_r2.py takes only what is in this list, and tables only with the day on which they were decoded
        both = [p for d in (home, last) for p in sorted(d.rglob("*")) if p.is_file() and not p.name.startswith("._")]
        files = {}
        for p in both:
            key = p.relative_to(home.parent).as_posix()
            files[key] = whole.get(key) or (safely.read_in_full(con, p) if p.suffix == ".parquet" else {"bytes": p.stat().st_size, "sha256": safely.sha256(p)})
        if bad := [f"{k}: {f['error']}" for k, f in files.items() if f.get("error")]:
            return stop_here("the index as Parquet is decoded in full", "; ".join(bad))
        write(listed, as_csv([{"key": k, "bytes": f["bytes"], "sha256": f["sha256"], "decoded_in_full": today if "rows" in f else ""} for k, f in files.items()], ("key", "bytes", "sha256", "decoded_in_full")))
    return save()


# ---- what the check asks of one table: jobs, whose first argument is what at_work() gives

def uncommitted(commit):
    """Whether a table was converted by code that nobody can look up. commit: `rst_commit` in its metadata."""
    return (commit or "+uncommitted").endswith("+uncommitted")


def in_edition(w, path):
    """SQL of a table by its path in the index."""
    return f"read_parquet({lit(w.home.parent / path)})"


def decoded(w, path):
    return safely.read_in_full(w.con, w.home.parent / path)


def not_as_then(folder, r, o):
    """What is wrong with a table that is said not to have changed, or None. o: its row in the edition before. That its file has the SHA-256 of the index was looked at before."""
    if not o or (o["fingerprint"], o["sha256"]) != (r["fingerprint"], r["sha256"]) or (o.get("last_changed_in") or o["edition"]) != r["last_changed_in"]:
        return "not the file of the edition before"
    new, old = ((folder / x["path"]).parent for x in (r, o))
    papers = lambda d: {p.relative_to(d).as_posix(): p.read_bytes() for p in d.rglob("*") if p.is_file() and p.suffix != ".parquet" and not p.name.startswith("._")}
    if new != old and old.exists() and papers(new) != papers(old):  # an edition that is not here any more cannot be looked at
        return "its papers are not those of the edition before"


def jumped(w, pair):
    at_hand(w.con, w.home.parent, [pair[0]])
    return edition_jumps.compared(w.con, w.home.parent, *pair)


def keys_twice(w, path):
    return w.con.execute(f"select count(*) - count(distinct row_key) from {in_edition(w, path)}").fetchone()[0]


def private_in(w, x):
    """[(name of the fault, rows, an example)] of PRIVATE in the text columns. x: (path, what may stay, as a regular expression)."""
    (path, may), out = x, []
    text = f"concat_ws(chr(10), {', '.join(f'{c}::varchar' for c, t in columns_of(w.con, w.home.parent / path) if t in ('VARCHAR', 'JSON') or c in ('names', 'routes', 'sources'))})"
    if may:
        text = f"regexp_replace({text}, {lit(may)}, '', 'g')"
    for k, pattern in PRIVATE.items():
        if n := w.con.execute(f"select count(*) from {in_edition(w, path)} where regexp_matches({text}, {lit(pattern)})").fetchone()[0]:
            out.append((k, n, w.con.execute(f"select regexp_extract({text}, {lit('.{0,40}(' + pattern + ').{0,20}')}) from {in_edition(w, path)} where regexp_matches({text}, {lit(pattern)}) limit 1").fetchone()[0]))
    return out


def names_in(w, path):
    return w.con.execute(f"select list(distinct sources[1].dataset), list(distinct lower(coalesce(region, country))) from {in_edition(w, path)}").fetchone()


def odd_form(w, path):
    """(whether a row claims an id of Overture's or has a limit neither in speed_limits nor with the reason why not, doubted())"""
    has_limits = "speed_limits" in {c for c, _ in columns_of(w.con, w.home.parent / path)}
    claims = "count(id) > 0" + " or count(*) filter (speed_limit is not null and (speed_limits is null) <> (not_in_overture_form is not null)) > 0" * has_limits
    return w.con.execute(f"select {claims} from {in_edition(w, path)}").fetchone()[0], doubted(w.con, w.home.parent / path) if has_limits else 0


LACKS_TOTAL = f"its config lacks the flag {overture_form.TOTAL}"


def total_of_both(w, path, src=None):
    """src: SQL of the table, if it is not in an edition yet."""
    return w.con.execute(f"select count(*) from {src or in_edition(w, path)} where road_type in ('one_way', 'ramp', 'non_inventory_direction') and lane_count_one_direction >= 1 and lane_count > lane_count_one_direction").fetchone()[0]


def lanes_opposite(w, path):
    return opposite_lanes.problems(w.con, w.home.parent / path)


def odd_shapes(w, path):
    return w.con.execute(f"""select count(*) filter (geometry is null and not list_contains(quality_flags, 'geometry_missing')), count(*) filter (ST_IsEmpty(geometry) or not ST_IsValid(geometry)) from {in_edition(w, path)}""").fetchone()


def odd_boxes(w, path):
    if "bbox" not in dict(columns_of(w.con, w.home.parent / path)):
        return ["no column bbox"]
    return geoparquet.odd(w.con, in_edition(w, path), provenance.read_metadata(w.con, w.home.parent / path))


def doubted(con, file):
    """Rows of a table of limits that have a rule in `speed_limits` though the row itself says that the limit is a general one, an estimate, probably filled in or probably wrong."""
    flags = ", ".join(lit(f) for f in overture_form.NOT_SET_HERE)
    return con.execute(f"select count(*) from read_parquet({lit(file)}) where speed_limits is not null and (basis not in ('posted', 'unknown') or list_has_any(quality_flags, [{flags}]))").fetchone()[0]


def queries_of(w, x):
    index, page, text = x
    return bad_queries(w.home, index, {page: text})


def bad_queries(home, index, pages):
    """The queries of the papers that stop or give no row, run in the order of each page on the files here; on the public ones for a table of an older edition that is not here."""
    if not index:
        return []
    base, out = index[0]["url"].removesuffix("/" + urllib.parse.quote(index[0]["path"])), []
    at = lambda r: str(home.parent / r["path"]) if (home.parent / r["path"]).exists() else r["url"]
    with tempfile.TemporaryDirectory() as tmp:
        for page, text in pages.items():
            con = connect()
            con.execute("create temp table urls (path varchar, here varchar)")
            con.executemany("insert into urls values (?, ?)", [[r["path"], at(r)] for r in index])
            con.execute(f"copy (select i.* replace (u.here as url) from read_parquet({lit(home / 'index.parquet')}) i join urls u using (path)) to {lit(pathlib.Path(tmp) / 'index.parquet')} (format parquet)")
            for n, sql in enumerate(re.findall(r"```sql\n(.+?)```", text, re.S), 1):
                sql = sql.replace(f"{base}/{home.name}/index.parquet", f"{tmp}/index.parquet").replace(f"{base}/{home.name}/", f"{home}/").replace("<address of the table>", at(next((r for r in index if r["theme"] == "speed_limits"), index[0])))
                try:
                    *before, last = con.extract_statements(sql)
                    for s in before:
                        con.execute(s)
                    if not con.execute(f"select count(*) from ({last.query.strip().rstrip(';')})").fetchone()[0]:
                        out.append(f"{page}, query {n}: no rows")
                except duckdb.Error as e:
                    out.append(f"{page}, query {n}: {str(e).splitlines()[0]}")
    return out


def outside(con, drawn, tables, file, known=()):
    """Tables with cells of their shapes outside their country or state."""
    w = types.SimpleNamespace(con=con, land=file)
    return [found for x in with_shapes(drawn, tables, known) if (found := stray(w, x))]


def with_shapes(drawn, tables, known=()):
    """What stray() has to know of each table. Borders and some coasts are coarse, hence the margin in rst/borders.py."""
    may = {(k["source"], k["area"]): k["at_most"] for k in known}
    area = lambda r: r["country"].upper() if r["state"] == "countrywide" else f"{r['country']}-{r['state']}".upper()
    return [(p, tables[p], r["country"], r["state"], may.get((r["source"], area(r)), 0)) for p, r in drawn.items()]


def stray(w, x):
    """What is wrong with a table that has more rows than may be outside of its country or state, or None."""
    path, file, country, state, may = x
    if not hasattr(w, "places"):  # once in each process
        w.con.execute(f"create or replace temp table land as {borders.read(w.con, w.land)}")
        w.places = [{s for s, in w.con.execute(f"select distinct {c} from land").fetchall()} for c in ("state", "country")]
    (states, countries), country, state = w.places, country.upper(), f"{country}-{state}".upper()
    if (own := borders.OWN_CODE.get(state)) in countries:
        country = own
    if country not in countries:  # Réunion may stand under France
        state = f"FR-{country}"
    by = f"state = {lit(state)}" if state in states else f"state is null and country = {lit(country)}"
    rows, lost, example = w.con.execute(f"""with cells as (select round(ST_X(p) * 20) / 20 x, round(ST_Y(p) * 20) / 20 y, count(*) n from
        (select ST_Centroid(geometry) p from read_parquet({lit(file)}) where geometry is not null) group by all),
        seen as (select distinct x, y from cells, (select near from land where {by}) where ST_Intersects(near, ST_Point(x, y)))
        select sum(n), coalesce(sum(n) filter (s.x is null), 0), any_value([c.x, c.y]) filter (s.x is null) from cells c left join seen s using (x, y)""").fetchone()
    if lost > may:
        return f"{path}: {lost} of {rows} rows outside {state if state in states else country}, such as {example}"


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("step", choices=["plan", "ready", "build", "check"])
    a.add_argument("folder", type=pathlib.Path, help="for plan: the CSV to write")
    a.add_argument("--edition", help="for ready, build and check")
    a.add_argument("--earlier", type=pathlib.Path, help="for plan and ready: the list of the last edition")
    a.add_argument("--plan", type=pathlib.Path, help="for ready: write the plan here too")
    a.add_argument("--quick", action="store_true", help="for ready: only what stops the build, not what the check will say of the tables")
    a.add_argument("--report", default=REPORT, help="where users report a fault, if not at %(default)s")
    a.add_argument("--only", type=pathlib.Path, help="CSV with source, take, reason: the sources of a batch")
    a.add_argument("--previous", help="the edition before, a folder beside this one, or its index.csv; `none` for the first")
    a.add_argument("--borders", help="for check: another file than the one rst/borders.py makes, such as Natural Earth's ne_10m_admin_1_states_provinces.shp")
    a = a.parse_args()
    data = on_disk.folder("RST_DATA")
    on_disk.allowed(a.folder)  # the check too writes its lists beside the edition
    if a.step == "plan":
        rows = plan(REPO, data, a.earlier)
        write(a.folder, as_csv(rows, PLAN))
        show_plan(rows, a.earlier)
        sys.exit()
    if not a.edition:
        sys.exit("--edition is missing")
    safely.warn(a.folder)
    if a.step in ("ready", "build"):
        others = sorted(p.parent.name for p in a.folder.glob("*/index.csv") if p.parent.name not in ("latest", a.edition))
        if others and not a.previous:
            sys.exit(f"other editions are here ({', '.join(others)}): name the one before with --previous, or say --previous none")
        previous = None if a.previous in (None, "none") else pathlib.Path(a.previous) if a.previous.endswith(".csv") else a.folder / a.previous / "index.csv"
        if a.step == "build":
            sys.exit(build(a.folder, a.edition, REPO, data, a.report, chosen(a.only) if a.only else None, read_again(a.only) if a.only else None, previous))
        if not a.only:
            sys.exit("--only is missing: the list that the build shall take")
        rows, done, wrong = ready(a.folder, a.edition, REPO, data, a.only, a.earlier, previous, quick=a.quick, to_fill=(lines := {}))
        if a.plan:
            write(a.plan, as_csv(rows, PLAN))
        print(f"{sum(r['take'] == 'yes' for r in rows)} of {len(rows)} sources could go")
        names = {i for i, why in chosen(a.only).items() if not why}
        print("\nWOULD GO TOO, but is not on the list: " + (", ".join(sorted({r["source"] for r in rows if r["take"] == "yes"} - names)) or "nothing"))
        print(f"\nMENDED: {len(done)}" + "".join(f"\n  {x}" for x in done))
        print(f"\nSTOPS THE BUILD: {len(wrong)}" + "".join(f"\n  {x}" for x in wrong) if wrong else f"\nREADY: nothing is known that would stop the build of {len(names)} sources" + (", or its check" if not a.quick else ""))
        print(foresee.to_fill(lines))
        sys.exit(bool(wrong))
    else:
        sys.exit(any(f for _, _, f in check(a.folder / a.edition, a.borders or (borders.path() if borders.path().exists() else None), yaml.safe_load((REPO / "rst/release_known.yaml").read_text()))))
