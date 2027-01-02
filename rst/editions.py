"""Older editions and copies: what stays out of a release because another source has the same roads.

A record in sources/ says it with the field `superseded_by`:

    superseded_by:
      id: uk_nh_srn_speed_limits_2025      the source that takes its place
      why: the same roads eight years later      in words, printed in the release
      areas: [CA-NB]                       optional: only in these areas of the config
      tables: [speed_limits]               optional: only these tables
      keep: road_type = 'ramp'             optional: SQL on the converted table; these rows are released all the same
      keep_rows: true                      optional: so are the rows that rst/kept_rows/<source>.csv names for this `id`, because the other source has no value on more than half of their length
      kept: slip roads                     what `keep` and `keep_rows` keep, in words; goes with them
      columns: [lanes]                     optional, for road_attributes: only these values give way, the row stays for its others. What is kept, keeps them

Where several sources take its place, each for a part, `superseded_by` is a list of such rules. A row stays if every rule keeps it.
A rule holds only while its other source is in the same release; if that stays out, for its licence say, the older one goes out as if the rule were not there.
No converted table is changed. The lists of rows are made by areas/kept_rows.py from the lines of both tables; keys.csv beside them says of which tables, and a release stops if one of these has changed since."""
import csv, pathlib

import yaml

from . import attributes, checked, hpms_years, safely

TABLES = {"speed_limit": ("speed_limits", "speed_limit_areas"), "traffic_volume": ("traffic",), "observed_speed": ("observed_speeds",)}  # by theme of the plan
KEPT = "rst/kept_rows"
VALUE = {"speed_limits": "speed_limit", "traffic": "aadt"}


def rules(record, area, table):
    """The rules of a record that are about this table, whether or not the other sources are in the release."""
    r = record.get("superseded_by") or []
    return [r for r in (r if isinstance(r, list) else [r]) if area in (r.get("areas") or [area]) and table in (r.get("tables") or [table]) and (table == "road_attributes" or not r.get("columns"))]


def whole(r):
    """Whether nothing of the table is left."""
    return not (r.get("keep") or r.get("keep_rows") or r.get("columns"))


def simple(r):
    """Whether a condition on the rows says it all; else apply() has to make the table."""
    return not (r.get("keep_rows") or r.get("columns"))


def gone(rules_):
    """The attributes of which no row keeps a value."""
    return {c for r in rules_ if not r.get("kept") for c in r.get("columns") or ()}


def sentence(r):
    """For people."""
    if r.get("columns"):
        names = " and ".join(attributes.base(c).replace("_", " ") for c in r["columns"])
        return f"without {names}{', except on ' + r['kept'] if r.get('kept') else ''}; for {'that' if len(r['columns']) == 1 else 'these'} take `{r['id']}` ({r['why']})"
    return (f"only {r['kept']}; for all else take" if not whole(r) else f"left out{' in ' + ', '.join(r['areas']) if r.get('areas') else ''}; take") + f" `{r['id']}` ({r['why']})"


def text(path):
    return "'" + str(path).replace("'", "''") + "'"


def value(columns, r, table):
    """SQL: whether a row has a value that the rule is about. columns: those of the table."""
    names = [c for c in r.get("columns") or attributes.ATTRIBUTES if c in columns] if table == "road_attributes" else [VALUE[table]]
    return f"coalesce({', '.join(f'{c}::varchar' for c in names)}) is not null"


def columns_of(con, path):
    return [c for c, *_ in con.execute(f"describe select * from read_parquet({text(path)})").fetchall()]


def key(con, path, r, table):
    """(rows, a number) of what a list of rows depends on: the ids, the lines, what else decides which line is beside which, and which rows have a value."""
    has = columns_of(con, path)
    road = "".join(f"coalesce({c}::varchar, ''), " for c in ("direction", "road_type", "functional_class") if c in has)
    return tuple(map(str, con.execute(f"""select count(*), coalesce(sum(md5_number_lower(concat_ws('|', source_record_id, hex(ST_AsWKB(geometry)), {road}{value(has, r, table)}))::hugeint), 0)
        from read_parquet({text(path)})""").fetchone()))


def read(repo, name):
    path = pathlib.Path(repo) / KEPT / name
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def stale(con, repo, data, source, folder, area, table, r):
    """What is wrong with the list of rows of a rule, or None. folder: the source's folder in out/."""
    if not r.get("keep_rows"):
        return None
    again = f"run areas/kept_rows.py {source}"
    mine = [k for k in (read(repo, "keys.csv") if (pathlib.Path(repo) / KEPT / "keys.csv").exists() else []) if (k["source"], k["instead"], k["area"], k["table"]) == (source, r["id"], area, table)]
    if not mine:
        return f"{source}: no list of the rows that stay beside {r['id']} in {area}, {table}; {again}"
    for path, rows, sum_ in ((folder / table / f"{area}.parquet", "rows", "key"), (pathlib.Path(data) / "out" / mine[0]["against"], "rows_against", "key_against")):
        if not path.exists() or key(con, path, r, table) != (mine[0][rows], mine[0][sum_]):
            return f"{source}: {path.name} of {path.parent.parent.name} is not the table that the list of rows beside {r['id']} was made from; {again}"


def apply(con, repo, source, area, table, path, rules_, new):
    """Writes `new`: the converted table without what the rules take from it, in the same order. For rules with `columns` or `keep_rows`; `keep` alone is a condition in the release."""
    have, joins, where, gone = columns_of(con, path), "", [], {}
    for i, r in enumerate(rules_):
        stays = [f"coalesce(({r['keep']}), false)"] if r.get("keep") else []
        if r.get("keep_rows"):
            ids = [k["source_record_id"] for k in read(repo, f"{source}.csv") if (k["instead"], k["area"], k["table"]) == (r["id"], area, table)]
            con.execute(f"create or replace temp table kept_{i} as select distinct unnest(?::varchar[]) as kept_id_{i}", [ids])
            joins += f" left join kept_{i} on source_record_id = kept_id_{i}"
            stays.append(f"kept_id_{i} is not null")
        stays = f"({' or '.join(stays) or 'false'})"
        if r.get("columns"):
            for c in r["columns"]:
                gone.setdefault(checked.one_of(c, attributes.ATTRIBUTES, f"{source}: columns of superseded_by"), []).append(stays)
        else:
            where.append(stays)
    changed, flags = {}, []
    for c, stays in gone.items():
        b, stays = attributes.base(c), " and ".join(stays)
        changed |= {x: f"case when {stays} then {x} end" for x in (c, f"{b}_original", f"{b}_unit", *(["iri_date"] if c == "iri_m_per_km" else [])) if x in have}
        flags.append((stays, b))
    if flags:  # a flag begins with the name of its value; `lanes_forward_...` is not one of `lanes`
        names = sorted({attributes.base(a) for a in attributes.ATTRIBUTES} | {"lane_count"}, key=len, reverse=True)
        of = f"regexp_extract(x, '^({'|'.join(names)})_', 1)"
        gone_ = " or ".join(f"(not {stays} and {of} in ('{b}'{", 'lane_count'" if b == 'lanes' else ''}))" for stays, b in flags)  # lane_count_total_of_both_sides
        changed["flags"] = f"list_filter(flags, lambda x: not ({gone_}))"
        before, after = (f"coalesce({', '.join(f'({changed[a]})::varchar' if later and a in changed else f'{a}::varchar' for a in attributes.ATTRIBUTES if a in have)}) is not null" for later in (False, True))
        where.append(f"({after} or not ({before}))")  # a row that had nothing else goes
    out = ", ".join(f"{changed[c]} as {c}" if c in changed else c for c in have)
    safely.table(con, f"select {out} from read_parquet({text(path)}, file_row_number = true){joins} where {' and '.join(where) or 'true'} order by file_row_number", new, "format parquet, compression zstd")


def skipped(repo):
    """[(source, area of the plan, table, reason)] of everything that the plans in areas/ skip."""
    return [(s["id"], a["area"], table, s["reason"]) for p in sorted(repo.glob("areas/*.yaml")) if not p.name.startswith(".") for a in yaml.safe_load(p.read_text()) or []
            for theme, t in a.get("themes", {}).items() for s in t.get("skipped") or [] for table in TABLES[theme]]


def remarks(cfg, record_of, plan):
    """What a release does with a source beside its licence: tables that it leaves out, and tables that it holds although the plan skips them."""
    out = {}
    for area in cfg["areas"]:
        rec = record_of(area)
        for table in cfg["tables"]:
            if found := rules(rec, area, table):
                for r in found:
                    out.setdefault(f"{table} superseded by {r['id']}: a release that has it leaves " + (f"the {', '.join(r['columns'])} of these rows" if r.get("columns") else "these rows") + " out" + (f", but keeps {r['kept']}" if r.get("kept") else ""), []).append(area)
            elif not (table in hpms_years.SOURCES and cfg["id"] in hpms_years.SOURCES[table].values() and area in hpms_years.states(table)):  # hpms_years.csv decides
                for source, where, t, reason in plan:
                    if source == rec["id"] and t == table and (area == where or area.startswith(where + "-")):
                        out.setdefault(f"SKIPPED IN THE PLAN BUT RELEASED: {table}; the plan of {where} says: {reason}", []).append(area)
    return [f"{text} [{', '.join(areas) if len(areas) < 6 else f'{len(areas)} areas'}]" for text, areas in out.items()]
