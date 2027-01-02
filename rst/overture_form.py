"""The released form of a table: the same rows with the columns of Overture's road segments where these say the same thing. See OVERTURE-MAPPING.md.
rst/release.py writes it; the tables in out/, the converters and the maps keep the flat columns of rst/README.md.

    uv run python -m rst.overture_form <table.parquet> <new.parquet>     one table, for a look

Nothing here is matched to Overture. A row is still one stretch as its publisher drew it: `id` is empty, there is no class, no connectors, no
theme, type or version, and `between` counts along our own line. A limit becomes a rule in `speed_limits` only if Overture can say all of it, and only if it was
set for this road as far as anybody knows: posted, or of unknown basis and not flagged. Every other limit has null there, and `not_in_overture_form`
says why; `speed_limit` has the number in both cases. A rule never holds for more traffic or more hours than the publisher's."""
import argparse, pathlib, re

from . import common_columns, geoparquet, no_name
from .convert import connect, has_join, lit

PACKAGE = "overture-schema-theme-transportation 2.1.0"
RELEASE = "2026-12-16.0"  # whose Parquet types these are, read with DESCRIBE
WHEN = 'STRUCT(during VARCHAR, heading VARCHAR, "using" VARCHAR[], recognized VARCHAR[], "mode" VARCHAR[], vehicle STRUCT(dimension VARCHAR, comparison VARCHAR, "value" DOUBLE, unit VARCHAR)[])'
SPEED = 'STRUCT("value" INTEGER, unit VARCHAR)'
TYPES = {
    "names": 'STRUCT("primary" VARCHAR, common MAP(VARCHAR, VARCHAR), rules STRUCT(variant VARCHAR, "language" VARCHAR, perspectives STRUCT("mode" VARCHAR, countries VARCHAR[]), "value" VARCHAR, "between" DOUBLE[], side VARCHAR)[])',
    "routes": 'STRUCT("name" VARCHAR, network VARCHAR, "ref" VARCHAR, symbol VARCHAR, wikidata VARCHAR, "between" DOUBLE[])[]',
    "subclass": "VARCHAR",
    "speed_limits": f'STRUCT(min_speed {SPEED}, max_speed {SPEED}, is_max_speed_variable BOOLEAN, "when" {WHEN}, "between" DOUBLE[])[]',
    "road_surface": 'STRUCT("value" VARCHAR, "between" DOUBLE[])[]',
    "road_flags": 'STRUCT("values" VARCHAR[], "between" DOUBLE[])[]',
    "width_rules": 'STRUCT("value" DOUBLE, "between" DOUBLE[])[]',
    "sources": 'STRUCT(property VARCHAR, dataset VARCHAR, license VARCHAR, record_id VARCHAR, update_time VARCHAR, confidence DOUBLE, "between" DOUBLE[], provider VARCHAR, "resource" VARCHAR, "version" VARCHAR)[]',
    "bbox": geoparquet.TYPE,
}
# `road_surface` has Overture's words and, since schema 3.0, six more of ours (the owner, 2026-12-28: rather a word that their list lacks, in their column, than a column beside it). Overture's Parquet type is plain text there, so readers take
# them; only a check against its model does not. Here: the word of Overture's list for each, for that check and for people who need it. `wood` has none, and `other` says too little to go into the column.
SURFACE = {**{s: s for s in ("paved", "unpaved", "gravel", "dirt", "paving_stones", "metal")}, "asphalt": "paved", "concrete": "paved", "chipseal": "paved", "sett": "paved", "compacted": "unpaved"}
TOTAL = "lane_count_total_of_both_sides"  # flag: `lanes` stands on one side of the road and counts both. It must not pass for the side's own number
NO_LANE_COUNT = [TOTAL, "lanes_doubtful"]  # flags that keep the number out of `lane_count`; it stays in `lane_count_original`
# A line that stands for one direction only. Not a row for one direction of a road that is drawn once (`two_way`, or its second side): there the lanes of the other direction are missing, not absent.
ONE_WAY = "(coalesce(road_type, '') = 'one_way' or direction in ('forward', 'backward', 'one_way') and coalesce(road_type, '') not in ('two_way', 'non_inventory_direction', 'unbuilt'))"
# On such a line the publisher may give its lanes only along or against the line. Then that one number is the road's. Two numbers are never added up, and nothing is taken if `lanes_original` has a text.
ONLY_SIDE = f"""(lanes_original is null and {ONE_WAY} and (lanes_forward is null) <> (lanes_backward is null) and greatest(lanes_forward, lanes_backward) > 0)"""
LANES_KEPT = f"case when not coalesce(list_has_any(flags, {NO_LANE_COUNT}), false) then lanes end"  # the publisher's own number, where it goes out
LANES = f"case when not coalesce(list_has_any(flags, {NO_LANE_COUNT}), false) then coalesce(lanes, case when {ONLY_SIDE} then greatest(lanes_forward, lanes_backward) end) end"  # `lane_count`, from a table in out/
RENAMED = {"flags": "quality_flags", "lanes": "lane_count", "lanes_original": "lane_count_original", **{f"lanes_{d}{o}": f"lane_count_{d}{o}" for d in ("forward", "backward", "one_direction") for o in ("", "_original")},
           "aadt_single_unit": "aadt_single_unit_trucks", "aadt_combination": "aadt_combination_trucks"}
# Flags carry the name of their column, so those of the lanes and of the trucks change with it. Keys of `extra` that begin the same way are the publisher's and stay; hence the list of endings.
FLAG = r"^lanes_((?:(?:forward|backward|one_direction)_)?(?:one_value|suspected_default|out_of_range|unknown_code|not_believed|doubtful|directions_not_stated|change_along_stretch|doubled_likely))$"
TRUCKS = ("aadt_combination_not_believed", "aadt_combination_trucks_not_believed")
MOVED = {"source_id": "sources[1].dataset", "source_record_id": "sources[1].record_id", "licence": "sources[1].license", "retrieved_on": "sources[1].version::date", "area": "coalesce(region, country)",
         "road_name": "names.primary", "road_ref": "array_to_string(list_transform(routes, lambda r: r.ref), ';')"}  # old column: SQL that gives it back
KMH = "round(speed_limit * if(speed_limit_unit = 'mph', 1.609344, 1.0), 1)"  # the column speed_limit_kmh, which the released form leaves out
OLD_NAMES = RENAMED | {c: sql.removesuffix("::date") for c, sql in MOVED.items()} | {"area": "region", "road_ref": "routes", "license": "sources[1].license"}  # for texts that name a column


_KEPT = list(no_name.KEPT.values())
UNKEPT = f"case when extra->>'{_KEPT[0]}' is not null or extra->>'{_KEPT[1]}' is not null then nullif(json_merge_patch(extra, '{{\"{_KEPT[0]}\": null, \"{_KEPT[1]}\": null}}'::json)::varchar, '{{}}')::json else extra end"  # `extra` as it was; convert.py never writes an empty one


def flag(f):
    """The name under which a flag goes out."""
    return TRUCKS[1] if f == TRUCKS[0] else re.sub(FLAG, r"lane_count_\1", f)


def flags_out(flags):
    """SQL for a list of flags as it goes out."""
    return f"list_transform({flags}, lambda f: case f when {lit(TRUCKS[0])} then {lit(TRUCKS[1])} else regexp_replace(f, {lit(FLAG)}, 'lane_count_\\1') end)"


def flags_back(flags):
    """SQL for the flags of a released table as they are in out/. Those of a release before schema 3.0 have these names already."""
    return f"list_transform({flags}, lambda f: case f when {lit(TRUCKS[1])} then {lit(TRUCKS[0])} else regexp_replace(f, {lit(FLAG.replace('^lanes_', '^lane_count_'))}, 'lanes_\\1') end)"


def in_new_names(text):
    """A text of ours that names old columns or flags in backticks."""
    return re.sub(r"`(\w+)`", lambda m: f"`{OLD_NAMES.get(m[1]) or flag(m[1])}`", text) if text else text


# Second limits that stand in `extra`: name: (which speed, unit, mode). Only where the value is a plain number and the publisher's words fit the mode.
SECOND = {"lorry_limit": ("max_speed", "km/h", "hgv"), "minimum_speed_kmh": ("min_speed", "km/h", None)}
NOT_FOR_ALL = ("other_vehicles_only", "vehicle_class_unclear")
# The one list of flags that keep a value out of Overture's columns, because they say that it was probably not set for this road, or is probably wrong. {flag: word of WHY}. The value itself stays in its plain
# column. A new flag of that kind has to come here; tests/test_overture.py asks for each flag whose name sounds like it.
NOT_SET_HERE = {"source_error_likely": "doubtful", "publisher_doubts_value": "doubtful", "outdated_likely": "doubtful", "default_doubtful": "doubtful",
                "suspected_class_default": "suspected_default", "general_limit_likely": "general_limit_likely", "may_be_general_limit": "may_be_general_limit"}
FILLED_IN = ("suspected_default", "one_value")  # the same for one value of road_attributes, whose flags are <name>_<this>: no `road_surface`, no `width_rules`
NO_SURFACE = ["surface_layers_disagree", "surface_doubtful", "surface_from_the_road_type"]  # flags: two kinds of surface on one stretch, and ours is a choice; a word that is often wrong there; or a word that no publisher says, concluded from the kind of road
# Why a limit is not in `speed_limits`. The first that fits stands there. The first three are what Overture's form cannot say; so a row with one of the later ones has clear hours and vehicles, and
# whoever wants general limits too can read `speed_limit`, `direction` and `applies_when` of those rows without a further thought.
WHY = {"vehicles": "it is for some vehicles only, and which ones is not clear or cannot be said in Overture's form",
       "value": "it is not a whole number from 1 to 350",
       "condition": "it holds only at times or in conditions that `applies_when` does not give exactly",
       "doubtful": "it is probably wrong or old, or the publisher itself doubts it: flag `source_error_likely`, `outdated_likely`, `publisher_doubts_value` or `default_doubtful`, or `FIELDS.md` names the limits of this road class under the totals",
       "suspected_default": "it was probably filled in by kind of road: flag `suspected_class_default`",
       "general_limit_likely": "the publisher names no order for it, and it has the value of the general rule for such roads: flag `general_limit_likely`",
       "may_be_general_limit": "it has the value that the state's law gives such a road where nobody set another, and nothing says whether somebody did: flag `may_be_general_limit`",
       "general_limit": "nobody set it for this road; it is the general rule for such roads: `basis` is `statutory_default`",
       "estimated": "the publisher worked it out: `basis` is `estimated`"}

FORM_ONLY = ("vehicles", "value", "condition")  # these say something of the form, not of the value

DAYS = {"monday": "Mo", "tuesday": "Tu", "wednesday": "We", "thursday": "Th", "friday": "Fr", "saturday": "Sa", "sunday": "Su",
        "montag": "Mo", "dienstag": "Tu", "mittwoch": "We", "donnerstag": "Th", "freitag": "Fr", "samstag": "Sa", "sonntag": "Su", "mo": "Mo", "fr": "Fr"}
MONTHS = dict(zip("january february march april may june july august september october november december".split(), "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()))
CLOCK = r"([0-2]?\d):([0-5]\d)"


def during(text):
    """Our words for a time -> the opening hours text that Overture's `when.during` wants, or None if they do not say exactly when."""
    t = text.strip()
    if t.startswith("outside "):
        inner = during(t[8:])
        if inner is None:
            return None
        plain = re.fullmatch(r"(\d\d:\d\d)-(\d\d:\d\d)", inner)
        return f"{plain[2]}-{plain[1]}" if plain else f"24/7; {inner} off"
    t = re.sub(r"^playground zone, ", "", t)
    if m := re.fullmatch(r"from (\d\d)-(\d\d) to (\d\d)-(\d\d)", t):
        name = list(MONTHS.values())
        return f"{name[int(m[1]) - 1]} {m[2]}-{name[int(m[3]) - 1]} {m[4]}"
    if m := re.fullmatch(r"(\d{1,2}) (\w+) to (\d{1,2}) (\w+)", t):
        if m[2].lower() in MONTHS and m[4].lower() in MONTHS:
            return f"{MONTHS[m[2].lower()]} {int(m[1]):02}-{MONTHS[m[4].lower()]} {int(m[3]):02}"
        return None
    m = re.fullmatch(rf"((?:{CLOCK} ?(?:-|to) ?{CLOCK}(?:, | and )?)+)[, ]*(.*)", t)
    if not m:
        return None
    hours = ",".join(f"{int(a):02}:{b}-{int(c):02}:{d}" for a, b, c, d in re.findall(rf"{CLOCK} ?(?:-|to) ?{CLOCK}", m[1]))
    days = months = ""
    for part in filter(None, (p.strip() for p in m[m.lastindex].split(","))):
        pair = re.fullmatch(r"(\w+) (?:to|bis) (\w+)", part)
        a, b = (pair[1].lower(), pair[2].lower()) if pair else ("", "")
        if a in DAYS and b in DAYS and not days:
            days = f"{DAYS[a]}-{DAYS[b]} "
        elif a in MONTHS and b in MONTHS and not months:
            months = f"{MONTHS[a]}-{MONTHS[b]} "
        else:
            return None
    return months + days + hours


def condition(text):
    """(during, variable, why not) of one `applies_when`."""
    if text.startswith("variable limit"):
        return None, True, None
    d = during(text)
    return d, None, None if d else "condition"


def vehicles(text):
    """(modes, why not) of `extra.vehicles`. Overture lists the modes a rule is for and cannot take some out, so "all vehicles except mopeds" becomes `car`: true, and
    narrower than the publisher's. What we cannot read says nothing."""
    t = text.strip()
    if t == "all_vehicles":
        return None, None
    if t in ("motor_vehicles", "not for: bicycle") or "motor traffic" in t.split(", "):
        return ["motor_vehicle"], None
    if re.fullmatch(r"all_vehicles except [a-z ]+|not for: emergencyServices", t) or {"cars", "class 29"} & set(t.split(", ")):  # 29: counted for cars in at_gip_ogd.yaml
        return ["car"], None
    return None, "vehicles"


def columns_of(con, src):
    return {c: t for c, t, *_ in con.execute(f"describe select * from {src}").fetchall()}


def struct(type_, **given):
    """A STRUCT of Overture's type with these members and null for the others."""
    inner = type_.removesuffix("[]")
    names, depth, at = [], 0, 0
    body = inner[inner.index("(") + 1:-1]
    for i, ch in enumerate(body + ","):
        depth += (ch == "(") - (ch == ")")
        if ch == "," and not depth:
            names.append(body[at:i].strip().split()[0].strip('"'))
            at = i + 1
    if odd := set(given) - set(names):
        raise ValueError(f"{sorted(odd)} is not in {inner}")
    return f"struct_pack({', '.join(f'\"{n}\" := {given.get(n, 'null')}' for n in names)})::{inner}"


def pieces(have, source=None):
    """{column: SQL} for each of Overture's columns that this table can fill. Texts such as `Unknown` are no name and no number: rst/no_name.yaml has them by source."""
    out = {}
    own = lambda name: f"not coalesce(list_has_any(flags, {[f'{name}_{x}' for x in FILLED_IN]}), false)"
    if "road_name" in have:
        out["names"] = f"case when {no_name.name(source)} is not null then {struct(TYPES['names'], primary=no_name.name(source))} end"
        # Several signs on one stretch: 20;132. Kept whole if the parts do not give the text back.
        road_ref = no_name.ref(source)
        parts = f"string_split({road_ref}, ';')"
        refs = f"case when len(list_filter({parts}, lambda x: x <> trim(x) or x = '')) = 0 then {parts} else [trim({road_ref})] end"
        refs = f"list_filter({refs}, lambda x: not {no_name.is_none(source, 'refs', 'x')})"
        out["routes"] = f"case when trim({road_ref}) <> '' then nullif(list_transform({refs}, lambda r: {struct(TYPES['routes'], ref='r')}), []) end"
    out["subclass"] = "case when road_type = 'ramp' then 'link' end"
    if "speed_limit" in have:
        heading = "case when direction in ('forward', 'backward') then direction end"
        when = lambda during="null::varchar", mode="null::varchar[]": f"case when coalesce({during}, {heading}, ({mode})[1]) is not null then {struct(WHEN, during=during, heading=heading, mode=mode)} end"
        speed = lambda v, u: f"{struct(SPEED, value=f'({v})::integer', unit=u)}"
        rules = [f"case when speed_limit is not null and not_said is null then {struct(TYPES['speed_limits'], max_speed=speed('speed_limit', 'speed_limit_unit'), is_max_speed_variable='is_variable', when=when('during', 'modes'))} end"]
        for name, (which, unit, mode) in SECOND.items():
            number = f"try_cast(extra->>'{name}' as integer)"
            rules.append(f"case when {number} between 1 and 350 then {struct(TYPES['speed_limits'], **{which: speed(number, lit(unit)), 'when': when(mode=f'[{lit(mode)}]' if mode else 'null::varchar[]')})} end")
        # Without a limit for all, a second one may stand alone (Austria: several limits for cars, one for lorries), but not where the row itself is in doubt or a general rule
        out["speed_limits"] = f"case when not_said is null or speed_limit is null and not_said in {FORM_ONLY} then nullif(list_filter([{', '.join(rules)}], lambda x: x is not null), []) end"
        out["not_in_overture_form"] = "case when speed_limit is null then null else not_said end"
    if "surface" in have:
        out["road_surface"] = f"case when surface <> 'other' and {own('surface')} and not coalesce(list_has_any(flags, {NO_SURFACE}), false) then [{struct(TYPES['road_surface'], value='surface')}] end"
    if widths := [w for w in ("road_width", "paved_width") if f"{w}_m" in have]:  # Overture's width has the shoulders in it; so have these, and carriageway_width_m has not. road_reserve_width_m is the land, often wider than the road, and never goes in. Nor does a number with <name>_doubtful, which may be only a part of the road's width
        out["width_rules"] = "case " + " ".join(f"when {w}_m > 0 and {own(w)} and not coalesce(list_contains(flags, '{w}_doubtful'), false) then [{struct(TYPES['width_rules'], value=f'{w}_m')}]" for w in widths) + " end"
    return out


def none_kept(have, source):
    """SQL for `extra`: where a text was no name or no number, or a part of it was none, all of it stays here as the publisher wrote it. Other rows have their `extra` as it is."""
    if "road_name" not in have:
        return "extra"
    name = f"trim(road_name) <> '' and {no_name.name(source)} is distinct from trim(road_name)"
    ref = f"trim(road_ref) <> '' and len(list_filter(string_split(road_ref, ';'), lambda x: {no_name.is_none(source, 'refs', 'x')} and trim(x) <> '')) > 0 or {no_name.ref(source)} is distinct from road_ref"
    return f"""case when ({name}) or ({ref}) then json_merge_patch(coalesce(extra, '{{}}'::json), case when {name} then json_object('{no_name.KEPT['names']}', road_name) else '{{}}'::json end,
        case when {ref} then json_object('{no_name.KEPT['refs']}', road_ref) else '{{}}'::json end) else extra end"""


def flag_rules(source):
    """SQL for `road_flags`. Bridges and tunnels only, and only where the publisher says which stretch it is; each source has its own words."""
    whole = lambda case: f"[{struct(TYPES['road_flags'], values=f'[{case}]')}]"
    if source == "us_fhwa_hpms_2025_attributes":  # the section is the structure; 3 is a causeway
        kind = "case extra->>'structure_type' when '1' then 'is_bridge' else 'is_tunnel' end"
        return f"case when extra->>'structure_type' in ('1', '2') then {whole(kind)} end"
    if source in ("ca_on_orn_attributes", "ca_on_orn_speed_limit"):  # [[from, to, kind]] in metres along the element, as route_from and route_to; clipped to the row
        at = lambda i: f"round(greatest(0, least(1, (s[{i}]::double - route_from) / (route_to - route_from))), 9)"
        rule = struct(TYPES["road_flags"], values="[if(s[3] like 'Tunnel%', 'is_tunnel', 'is_bridge')]", between=f"[{at(1)}, {at(2)}]")
        return f"nullif(list_transform(list_filter(from_json(extra->>'structures', '[[\"varchar\"]]'), lambda s: regexp_matches(s[3], '^(Bridge|Tunnel)') and {at(1)} < {at(2)}), lambda s: {rule}), [])"
    if source == "ca_qc_rqrr":  # the length of the bridge is given and not its place, so only where it is as long as the row
        kind = "case when extra->>'structure_type' = 'Tunnel' then 'is_tunnel' else 'is_bridge' end"
        return f"case when extra->>'structure_type' in ('Pont', 'Pont à étagement', 'Pont couvert', 'Tunnel') and (extra->>'structure_length_m')::double >= 0.9 * length_m then {whole(kind)} end"
    return None


def select(con, src, source=None, doubtful="false"):
    """SQL of the table in its released form: Overture's columns and the flat ones. Each fact stands there once, except the limit, the surface and the width. `src` may have row_key (rst/row_key.py).
    doubtful: SQL for rows whose limit is probably wrong though no flag of theirs says so."""
    have = columns_of(con, src)
    source = source or con.execute(f"select any_value(source_id) from {src}").fetchone()[0]
    p = pieces(have, source)
    if "speed_limit" in have or "surface" in have:  # in every table of the theme, so that all have the same columns
        p["road_flags"] = flag_rules(source) or f"null::{TYPES['road_flags']}"
    new = {"id": "null::varchar", "row_key": "row_key" if "row_key" in have else None, "names": p.pop("names", None), "country": "left(area, 2)", "region": "case when area like '%-%' then area end"}
    kept = {c: c for c in have if c not in (*MOVED, "row_key", "geometry", "extra", "flags", "speed_limit_kmh")}
    if "direction" in have:  # a source whose config names no column for it
        kept["direction"] = "coalesce(direction, 'unknown')"
    if "lanes" in have:
        kept["lanes"] = LANES
    if "aadt" in have:  # the two columns that publishers have under many names, behind the lorries
        shared = common_columns.columns(source)
        kept = {n: s for c, sql in kept.items() for n, s in ({c: sql} | (shared if c == common_columns.AFTER else {})).items()}
    new |= {c: p.pop(c, None) for c in ("routes", "subclass")} | p | {RENAMED.get(c, c): sql for c, sql in kept.items()} | {"quality_flags": flags_out(common_columns.flags(source) if "aadt" in have else "flags"), "extra": none_kept(have, source)}
    # `version` is the snapshot of the source: the day we fetched it. `update_time` is for the publisher's day for this record, under another name in every `extra`.
    new["sources"] = f"[{struct(TYPES['sources'], property=lit(''), dataset='source_id', license='licence', record_id='source_record_id', version='retrieved_on::varchar')}]"
    if "geometry" in have:
        new["geometry"] = "case when not coalesce(list_contains(flags, 'geometry_missing'), false) then ST_SetCRS(geometry, 'EPSG:4326') end"  # a line from a point to the same point is no shape
        new["bbox"] = geoparquet.box(f"({new['geometry']})")
    return f"select {', '.join(f'{sql} as \"{c}\"' for c, sql in new.items() if sql)} from {conditions(con, src, have, doubtful)}"


def conditions(con, src, have, doubtful):
    """The table with `during`, `is_variable` and `not_said` (why the limit is no rule, a word of WHY) beside each row. Written as CASE, not as a join: with
    two threads DuckDB 2.0.1 writes the rows of a hash join in another order, and it makes one of a long IN or list_contains too."""
    if "speed_limit" not in have:
        return src
    words = lambda sql: [t for t, in con.execute(f"select distinct {sql} from {src} where {sql} is not null order by 1").fetchall()]
    times = {t: condition(t) for t in words("applies_when")} if "applies_when" in have else {}
    kinds = {t: vehicles(t) for t in words("extra->>'vehicles'")} if have.get("extra") == "JSON" else {}

    def case(column, said, i, type_):
        whens = " ".join(f"when {lit(t)} then {v[i] if isinstance(v[i], list) else lit(v[i])}" for t, v in said.items() if v[i] is not None)
        return f"(case {column} {whens} end)::{type_}" if whens else f"null::{type_}"
    who = "extra->>'vehicles'"
    return f"""(select t.*, {case('applies_when', times, 0, 'varchar')} as during, {case('applies_when', times, 1, 'boolean')} as is_variable, {case(who, kinds, 0, 'varchar[]')} as modes,
        coalesce(case when list_has_any(flags, {list(NOT_FOR_ALL)}) then 'vehicles' end, {case(who, kinds, 1, 'varchar')}, case when speed_limit <> floor(speed_limit) or speed_limit not between 1 and 350 then 'value' end,
        {case('applies_when', times, 2, 'varchar')}, case when {doubtful} then 'doubtful'
        {' '.join(f"when list_contains(flags, {lit(f)}) then {lit(w)}" for f, w in NOT_SET_HERE.items())} when basis = 'statutory_default' then 'general_limit' when basis not in ('posted', 'unknown') then 'estimated' end) as not_said from {src} t)"""


def back(con, new):
    """SQL that makes the table with the old columns from the released one, and from nothing but it."""
    have = columns_of(con, new)
    undo, old = {b: a for a, b in RENAMED.items()}, {c: MOVED[c] for c in ("source_id", "source_record_id", "area")}
    for c in have:
        if c in (*TYPES, *common_columns.NEW, "id", "row_key", "country", "region", "not_in_overture_form", "quality_flags", "extra", "geometry"):
            continue
        old[undo.get(c, c)] = f'"{c}"' if c != "lane_count" else f"case when lane_count_original is not null then coalesce(lane_count, case when list_has_any({flags_back('quality_flags')}, {NO_LANE_COUNT}) then try_cast(lane_count_original as double)::smallint end) end"
        if c == "county":
            old |= {c: f"coalesce(extra->>'{no_name.KEPT[k]}', {MOVED[c]})" for c, k in (("road_name", "names"), ("road_ref", "refs"))}
        if c == "speed_limit":
            old["speed_limit_kmh"] = KMH
    old |= {"flags": flags_back(common_columns.without("quality_flags") if "aadt" in have else "quality_flags"), "extra": UNKEPT, "licence": MOVED["licence"], "retrieved_on": MOVED["retrieved_on"]} | ({"geometry": "geometry"} if "geometry" in have else {})
    return f"select {', '.join(f'{sql} as \"{c}\"' for c, sql in old.items())} from {new}"


FLAT_VIEW = """-- One plain row per limit, for a map or a spreadsheet. A row whose limit is not in speed_limits has rule = 0 and the reason.
select sources[1].dataset as source, sources[1].record_id as record_id, names.primary as name, u.i as rule,
    coalesce(u.r.max_speed.value, case when u.i = 0 then speed_limit end) as max_speed, coalesce(u.r.max_speed.unit, speed_limit_unit) as unit, not_in_overture_form as why_rule_0,
    u.r.min_speed.value as min_speed, u.r."when".heading as heading, u.r."when".during as during, array_to_string(u.r."when"."mode", ',') as mode,
    basis, direction, array_to_string(quality_flags, ',') as quality_flags, geometry
from {table} t, lateral (select unnest(coalesce(list_transform(speed_limits, lambda r, i: {{'i': i, 'r': r}}), [{{'i': 0, 'r': null}}])) as u)"""


def metadata():
    """What a released file says about its form, beside provenance's metadata."""
    return {"overture_types": f"{PACKAGE}, Parquet types of release {RELEASE}", "overture_match": "none: rows are the publisher's stretches, id is empty and no value was compared with Overture's map"}


def write(con, sql, dst, meta, largest=None, meant=None):
    """Writes what select() gives, the rows in their order, and returns what safely.table does; `meant` goes to it. A file above `largest` bytes is written again, packed as tightly as zstd is meant to go; that takes many times longer.
    A table with lines or points gets the `geo` metadata of geoparquet.py."""
    from . import safely
    from .provenance import parquet_options
    con.execute("set preserve_insertion_order=true")
    if has_join(con, sql):
        raise ValueError(f"{dst}: DuckDB would write these rows in another order, because the query has a join")
    have, more = columns_of(con, f"({sql})"), ""
    if "bbox" in have:
        meta, more = meta | {"geo": geoparquet.geo(*geoparquet.seen(con, sql))}, geoparquet.OPTIONS
        sql = f"select * replace ({geoparquet.stored()} as geometry) from ({sql})"
    for level in (3, 19):
        found = safely.table(con, sql, dst, parquet_options(meta | metadata(), level) + more, meant)
        if not largest or found["bytes"] <= largest:
            return found
    return found


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("table", type=pathlib.Path)
    p.add_argument("new", type=pathlib.Path)
    a = p.parse_args()
    if a.new.exists():
        p.error(f"{a.new} exists")
    from .provenance import read_metadata
    con = connect()
    write(con, select(con, f"read_parquet({lit(a.table)})"), a.new, {k: v for k, v in read_metadata(con, a.table).items() if k != "geo"})
    print(f"{a.table.stat().st_size:,} -> {a.new.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
