"""The tables `restrictions` (how high, wide, long or heavy a vehicle may be, and bans of trucks: one row per limit) and `clearances` (what somebody measured at a
bridge or tunnel: never a limit, so never in the same table). Design: handback/restrictions.md. publish-check refuses both, see HELD_TABLES in provenance.py.

In a config, `tables: restrictions: columns:` has SQL for the names of COLUMNS that the source has. limit_value is read from limit_original if it is not given.
Unlike in the other tables a number outside PLAUSIBLE stays and is only flagged: a null would look as if there were no limit, and some odd ones are real. Only a number outside POSSIBLE is
emptied, with the publisher's text beside it, and never mended: `90` was 1.9 m on the sign and not 0.9. seen_on_signs.csv has the rows that somebody compared with the sign itself."""
import csv, functools, pathlib

SI = {"m": ("m", 1.0), "cm": ("m", 0.01), "mm": ("m", 0.001), "ft": ("m", 0.3048), "in": ("m", 0.0254), "t": ("t", 1.0), "kg": ("t", 0.001), "lb": ("t", 0.00045359237), "st": ("t", 0.90718474)}  # st: the US short ton, as in Overture
PLAUSIBLE = {  # kind: SI unit, low, high. Written down before the first source was converted
    "height": ("m", 1.5, 7), "width": ("m", 1.2, 12), "length": ("m", 3, 60), "weight": ("t", 0.5, 100),  # Overture's words
    "combination_weight": ("t", 3, 100), "axle_weight": ("t", 0.5, 20), "axle_group_weight": ("t", 1, 40),  # ours: Overture has none
    "payload": ("t", 0.3, 40)}  # what a truck may carry by its papers, as on Japanese signs: not its weight, so no `weight_meaning`
CLEAR = {"height": ("m", 1.5, 30), "width": ("m", 1.2, 100)}
# What no sign can say, wider than any real one we know: 13 m under a power line, 180 t at a ferry, 12.4 m wide. Also in metres and tonnes. A zero is no limit either, so it falls under this
POSSIBLE = {"height": (0.5, 20), "width": (0.5, 25), "length": (1, 100), "weight": (0.05, 500), "combination_weight": (0.5, 500), "axle_weight": (0.05, 50), "axle_group_weight": (0.1, 100), "payload": (0.05, 100), "ban": (0.05, 500)}
POSSIBLE_CLEAR = {"height": (0.5, 100), "width": (0.5, 300)}
DOUBTS = ("impossible", "sign_differs", "sign_of_another_kind", "above_usual", "below_usual")  # why value_doubtful is set, the first that holds
SEEN = ("same", "lower_number", "higher_number", "other_kind")  # what the sign says beside our number. The sign's own number is never written down: it comes from pictures of others
SIGNS = pathlib.Path(__file__).with_name("seen_on_signs.csv")
WORDS = {"restrictions": {"kind": (*PLAUSIBLE, "ban"), "limit_unit": tuple(SI), "comparison": ("greater_than", "greater_than_equal"), "weight_meaning": ("actual", "permitted", "unknown"),
                          "basis": ("posted", "ordered", "registered", "unknown"), "drawn_at": ("sign", "structure", "stretch", "unknown")},
         "clearances": {"kind": tuple(CLEAR), "clearance_unit": tuple(SI), "method": ("measured", "computed", "unknown"), "measured_at": ("middle", "left_edge", "right_edge", "lowest", "unknown")}}
COLUMNS = {"restrictions": {"kind": "varchar", "limit_original": "varchar", "limit_unit": "varchar", "limit_value": "double", "limit_si": "double", "limit_si_unit": "varchar", "comparison": "varchar",
                            "weight_meaning": "varchar", "vehicles": "varchar", "vehicles_original": "varchar", "exceptions": "varchar", "applies_when": "varchar", "basis": "varchar",
                            "drawn_at": "varchar", "bearing_deg": "double", "valid_from": "date", "valid_to": "date"} | (CHECKED := {"doubtful_because": "varchar", "seen_on_sign": "varchar", "seen_on_sign_date": "date", "seen_on_sign_link": "varchar"}),
           "clearances": {"kind": "varchar", "clearance_original": "varchar", "clearance_unit": "varchar", "clearance_value": "double", "clearance_si": "double", "clearance_si_unit": "varchar",
                          "method": "varchar", "measured_at": "varchar", "measured_date": "date", "structure": "varchar"} | CHECKED}
WARNING = {  # in the README beside the files, and in rst/README.md
    "restrictions": "No list of limits is complete, and a number can be wrong or out of date: do not route trucks by it alone. The signs on the road decide.",
    "clearances": "A measured or worked-out height is not a limit. Most lie above what the sign says, so never use one in place of a signed height. The plate can be 0.1 to 0.4 m lower: in Tasmania it was at 6 of 9 places whose plates were read in pictures."}
NUMBER = {"restrictions": "limit", "clearances": "clearance"}  # the start of the names of a table's number
NEEDS = {"restrictions": ("kind", "comparison", "basis", "drawn_at"), "clearances": ("kind", "method", "measured_at")}  # never null


def number(text):
    """SQL for the number in a text that is a single number with or without a unit, `4,3 m`, else null: `3,5/7,5 t` is no guess of ours."""
    return f"try_cast(replace(regexp_extract(trim({text}), '^([0-9]+(?:[.,][0-9]+)?) *(?:m|cm|t|tonn|kg)?\\.?$', 1, 'i'), ',', '.') as double)"


@functools.cache
def seen_on_signs():
    """The rows that somebody compared with a picture of the sign. `number` is ours at that time in metres or tonnes, so a row that changed since is not taken for a checked one."""
    with open(SIGNS, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    if odd := [r for r in rows if r["verdict"] not in SEEN or not r["link"].startswith("https://") or not float(r["number"])]:
        raise ValueError(f"{SIGNS.name}: {odd}")
    return rows


def signs_compared(t, table, where):
    """How many places of the table were compared with a sign, in words. Every config has to say it, a zero too: a table nobody compared must not look like one that was right."""
    c = t.get("signs_compared")
    if not isinstance(c, dict) or not {"places", "equal"} <= set(c) or not 0 <= c["equal"] <= c["places"]:
        raise ValueError(f"{where}, {table}: signs_compared has to say how many `places` were compared with a sign and how many were `equal`")
    what = "limits" if table == "restrictions" else "clearances"
    if not c["places"]:
        return f"**None of these {what} was ever compared with a sign.**" + (f" {c['note']}" if c.get("note") else "")
    return f"{c['places']} places of a random draw were compared with the sign in a picture: {c['equal']} equal, {c['places'] - c['equal']} not." + (f" {c['note']}" if c.get("note") else "")


def write(con, cfg, area, table, t, path, meta):
    """Writes one area's file of `restrictions` or `clearances` from the view `raw`."""
    from . import provenance, safely
    from .convert import COMMON, extra_json, flag_list, lit
    n, columns, given = NUMBER[table], COLUMNS[table], t["columns"]
    signs_compared(t, table, cfg["id"])
    if odd := set(given) - set(columns) - set(COMMON) | {c for c in given if c.startswith(f"{n}_si") or c in CHECKED}:
        raise ValueError(f"{table}: not columns that a config gives: {sorted(odd)}")
    common = {**{c: "null" for c in COMMON}, "source_id": lit(provenance.area_id(cfg, area)), "area": "area", **cfg["columns"], **{c: s for c, s in given.items() if c in COMMON}}
    drawn = cfg.get("geometry") != "none"  # else a list of bridges by road and kilometer, and the file has no column geometry
    geometry = common.pop("geometry", "null::geometry")
    common.pop("length_m")
    ours = {**{c: "null" for c in columns}, f"{n}_value": number(f"({given[f'{n}_original']})::varchar"), **({"comparison": "'greater_than'"} if table == "restrictions" else {}), **{c: s for c, s in given.items() if c in columns}}
    cols = [f"({common[c]})::{COMMON[c]} as {c}" for c in common] + [f"({ours[c]})::{ty} as {c}" for c, ty in columns.items()]
    con.execute(f"""create or replace temp table rows_ as select {', '.join(cols)}, {geometry} as geometry, {extra_json({**(cfg.get('extra') or {}), **(t.get('extra') or {})})} as extra,
        {flag_list({**(cfg.get('flags') or {}), **(t.get('flags') or {})})} as flags_ from raw where {t['where']}""")
    if not con.execute("select count(*) from rows_").fetchone()[0] and not t.get("may_be_empty"):
        raise ValueError(f"{area}, {table}: no rows were read")
    for c, words in WORDS[table].items():
        if odd := con.execute(f"select distinct {c} from rows_ where {c} not in {words} or ({c} is null and {c in NEEDS[table]})").fetchall():
            raise ValueError(f"{area}, {table}: {c} has to be one of {words}, not {odd}")
    si = lambda i: "case " + f"{n}_unit " + " ".join(f"when '{u}' then {v[i]!r}" for u, v in SI.items()) + " end"
    bounds = PLAUSIBLE if table == "restrictions" else CLEAR
    if bad := con.execute(f"select distinct kind, {n}_unit from rows_ where {si(0)} <> case kind {' '.join(f'when {k!r} then {b[0]!r}' for k, b in bounds.items())} end").fetchall():
        raise ValueError(f"{area}, {table}: units that do not fit the kind: {bad}")
    if table == "restrictions":
        if bad := con.execute("""select kind, count(*) from rows_ where (kind = 'ban' and vehicles is null) or (weight_meaning is null) = (kind like '%weight') group by 1""").fetchall():
            raise ValueError(f"{area}: a ban without `vehicles`, a weight without `weight_meaning`, or a size with it: {bad}")
    ban, possible = "kind = 'ban'" if table == "restrictions" else "false", POSSIBLE if table == "restrictions" else POSSIBLE_CLEAR
    outside = lambda b, op: "(" + " or ".join(f"(kind = '{k}' and {n}_si {op.format(*v[-2:])})" for k, v in b.items()) + ")"
    con.execute("create or replace temp table seen_ (id varchar, seen_kind varchar, number double, verdict varchar, seen_on date, link varchar)")
    if seen := [[r["source_record_id"], r["kind"], float(r["number"]), r["verdict"], r["seen_on"], r["link"]] for r in seen_on_signs() if (r["source_id"], r["table"]) == (cfg["id"], table)]:
        con.executemany("insert into seen_ values (?, ?, ?, ?, ?, ?)", seen)
    doubt = f"""case when {outside(possible, 'not between {0} and {1}')} then 'impossible' when seen_on_sign = 'other_kind' then 'sign_of_another_kind' when seen_on_sign = 'same' then null
        when {"seen_on_sign is not null" if table == "restrictions" else "false"} then 'sign_differs' when {outside(bounds, '> {1}')} then 'above_usual' when {outside(bounds, '< {0}')} then 'below_usual' end"""  # a clearance never was the sign's number
    rules = {"value_missing": f"not {ban} and nullif(trim({n}_original), '') is null", "value_not_read": f"nullif(trim({n}_original), '') is not null and {n}_value is null and doubtful_because is null",
             "value_doubtful": "doubtful_because is not null", "sign_is_lower": f"seen_on_sign = 'lower_number' and {n}_value is not null", "geometry_missing": "geometry is null or ST_IsEmpty(geometry)"}
    con.execute(f"""create or replace temp table checked_ as select * replace ({doubt} as doubtful_because) from (select r.* exclude (seen_on_sign, seen_on_sign_date, seen_on_sign_link), verdict as seen_on_sign, seen_on as seen_on_sign_date, link as seen_on_sign_link
        from (select * replace (round({n}_value * {si(1)}, 4) as {n}_si, case when {n}_value is not null then {si(0)} end as {n}_si_unit) from rows_) r left join seen_ on source_record_id = id and kind = seen_kind and abs({n}_si - number) < 0.0005)""")
    if bad := con.execute("select source_record_id from checked_ where seen_on_sign = 'same' and doubtful_because = 'impossible'").fetchall():
        raise ValueError(f"{area}, {table}: seen on a sign and outside POSSIBLE, so POSSIBLE is wrong: {bad}")
    path.parent.mkdir(parents=True, exist_ok=True)
    kept = ", ".join(f"case when doubtful_because is distinct from 'impossible' then {c} end as {c}" for c in (f"{n}_value", f"{n}_si", f"{n}_si_unit"))
    safely.table(con, f"""select {', '.join(COMMON)}, {', '.join(columns)}, list_concat(flags_, {flag_list(rules)}) as flags, extra, {provenance.added_columns(meta)}{", ST_SetCRS(geometry, 'EPSG:4326') as geometry" if drawn else ""}
        from (select * replace ({kept}), case when ST_Dimension(geometry) = 1 then ST_Length_Spheroid(geometry) end as length_m from checked_)
        order by case when not ST_IsEmpty(ST_Centroid(geometry)) then ST_Hilbert(ST_Centroid(geometry), {{'min_x': -180, 'min_y': -90, 'max_x': 180, 'max_y': 90}}::BOX_2D) end, source_record_id""", path, provenance.parquet_options(meta or {'source_id': cfg['id']}))


def stats(con, path, table, drawn=True):
    """Rows of one area's file, by kind and basis or method. No km: a sign is a point, and a bridge has no useful length. `drawn` is false for a source with `geometry: none`, where no row can lack its place."""
    from .convert import lit
    n, src, by = NUMBER[table], f"read_parquet({lit(path)})", "basis" if table == "restrictions" else "method"
    one = lambda sql: con.execute(sql).fetchall()
    rows, ids, ok, bad = one(f"select count(*), count(distinct source_record_id), count({n}_si), {'count(*) filter (geometry is null or ST_IsEmpty(geometry) or not ST_IsValid(geometry))' if drawn else '0'} from {src}")[0]
    return {"rows_all": rows, "distinct_ids": ids, "ok_rows": ok, "ok_km": 0, "ok_geom_km": 0, "bad_geometry": bad, "flags": {f: {"rows": c, "km": 0} for f, c in one(f"select unnest(flags) f, count(*) from {src} group by 1 order by 1")},
            "kinds": {f"{k} {b}": {"rows": c, "with_value": v, "lowest": lo, "highest": hi} for k, b, c, v, lo, hi in one(f"select kind, {by}, count(*), count({n}_si), min({n}_si), max({n}_si) from {src} group by 1, 2 order by 1, 2")}}


def problems(where, s, expected, no_place=0):
    """`no_place` in the config: how many rows are meant to have no place, for example because their lines are not the publisher's own; any other number is an error."""
    return [f"{where}: {s['rows_all']} rows, expected {expected}"] * (s["rows_all"] != expected) + [f"{where}: record ids repeat"] * (s["distinct_ids"] != s["rows_all"]) \
        + [f"{where}: {s['bad_geometry']} missing or invalid geometries" + f", expected {no_place}" * bool(no_place)] * (s["bad_geometry"] != no_place)


def add_up(parts):
    out = {k: sum(p[k] for p in parts) for k in ("rows_all", "ok_rows", "ok_km", "ok_geom_km")} | {"flags": {}, "kinds": {}}
    for p in parts:
        for f, v in p["flags"].items(): out["flags"].setdefault(f, {"rows": 0, "km": 0})["rows"] += v["rows"]
        for k, v in p["kinds"].items():
            have = out["kinds"].setdefault(k, {"rows": 0, "with_value": 0, "lowest": None, "highest": None})
            have.update(rows=have["rows"] + v["rows"], with_value=have["with_value"] + v["with_value"], lowest=min((x for x in (have["lowest"], v["lowest"]) if x is not None), default=None),
                        highest=max((x for x in (have["highest"], v["highest"]) if x is not None), default=None))
    return out


def original(table):
    """SQL for what the second column of a `sample` SQL has to be: `height 4,3 m m`, kind, the publisher's text and unit."""
    n = NUMBER[table]
    return f"concat_ws(' ', kind, {n}_original, {n}_unit)"
