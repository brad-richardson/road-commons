"""The table `road_attributes`: the road itself (lanes, surface, roughness, widths ...). Unlike the other tables a row has several values, each with the publisher's own
text beside it and flags of its own, `<name>_<flag>`. A row is the same record as in the source's other tables, so source_record_id joins them.

In a config, under `tables: road_attributes: attributes:`, every name of ATTRIBUTES that the source has gets
  value: SQL for the publisher's value
  codes: {code: word}               for the names whose values are words, or null for a code that gives none, as where two observers disagree: then no flag <name>_unknown_code; {} where the publisher explains no code
  valid_range: [low, high]          for numbers, with `unit` if the name has one; what is outside becomes null and is flagged
  one_value: false                  leaves out the test for filled-in values, with the reason in a comment
  suspected_default: SQL condition  where the publisher's own rule fills the value in, or its figures show such a rule; gives the flag <name>_suspected_default
  not_believed: SQL condition       where we have proof that the publisher's value is wrong; ours is then empty, its own stays, with the flag <name>_not_believed
`also: [width_class]` names fields of `extra` that are reason enough to keep a row: for a source that has a width only as a class, with `attributes: {}` if it has nothing else.
`flags: {flag: SQL condition}` under road_attributes: flags of this table alone, beside those of the whole config.
`dates` gives `iri_date`. Everything else of the source goes to `extra`, under the publisher's names."""
import csv, gzip, os

from . import checked

UNITS = {"ft": 0.3048, "m": 1.0, "cm": 0.01, "in/mi": 0.0254 / 1.609344, "m/km": 1.0, "mm/m": 1.0}
SURFACES = ("asphalt", "concrete", "chipseal", "paving_stones", "sett", "metal", "wood", "paved", "compacted", "gravel", "dirt", "unpaved", "other")  # `paved` and `unpaved`: the source says no more
ACCESS, MEDIANS = ("full", "partial", "none"), ("none", "unprotected", "curbed", "barrier")
SHOULDERS = ("none", "asphalt", "concrete", "stabilized", "earth", "combination", "curb")
ATTRIBUTES = {  # name: SQL type, or the words it can have. The names that end in _m or _m_per_km are converted from the source's unit
    "lanes": "smallint",  # both directions together; with the flag `lanes_directions_not_stated` the publisher does not say whether they are, or whether it is one direction's
    "lanes_forward": "smallint", "lanes_backward": "smallint",  # along and against the drawn line
    "lanes_one_direction": "smallint",  # one direction, not known which
    "surface": SURFACES, "iri_m_per_km": "double", "access_control": ACCESS, "lane_width_m": "double",
    "carriageway_width_m": "double", "paved_width_m": "double",  # without the shoulders; all that is paved
    "road_width_m": "double",  # from edge to edge with the shoulders, paved or not: what Overture's width_rules means
    "width_unspecified_m": "double",  # a width as published, where the publisher does not say of what: lanes, all that is paved or the whole road. Not Overture's width
    "road_reserve_width_m": "double",  # the land set aside for the road, often more than the road itself; not Overture's width
    "median": MEDIANS, "median_width_m": "double", "shoulder": SHOULDERS, "shoulder_width_right_m": "double", "shoulder_width_left_m": "double"}
ONE_SIDE = "coalesce(road_type, '') not in ('non_inventory_direction', 'unbuilt')"  # each stretch once
UNPAVED = ('unpaved', 'compacted', 'gravel', 'dirt')  # the words of SURFACES for a road without a pavement
SHARE, LEAST_KM = 0.99, 20  # one value on this share of the km of a road class in an area, over at least this length, counts as filled in


def in_extra(name, where="the table"):
    return f"json_extract_string(extra, '$.{checked.name(name, f'{where}: a name under also')}')"


def base(name):
    return name.removesuffix("_m_per_km").removesuffix("_m")


def columns():
    out = {}
    for name, kind in ATTRIBUTES.items():
        out |= {name: "varchar" if isinstance(kind, tuple) else kind, f"{base(name)}_original": "varchar"} | ({f"{base(name)}_unit": "varchar"} if base(name) != name else {})
    return out | {"iri_date": "date"}


def value(name, a, where="the table"):
    """(SQL for our value, {flag: SQL condition}) of one attribute."""
    where, raw, kind = f"{where}: {name}", f"trim(({a['value']})::varchar)", ATTRIBUTES[name]
    if isinstance(kind, tuple):
        if odd := set(a["codes"].values()) - {*kind, None}:
            raise ValueError(f"{where}: {sorted(odd)} is not one of {kind}")
        codes = [(checked.code(c, f"{where}: a code of codes"), word) for c, word in a["codes"].items()]
        if not codes:  # the publisher explains none of its codes: they stay in <name>_original
            return "null", {f"{base(name)}_unknown_code": f"{raw} is not null"}
        whens = " ".join(f"when {c} then '{word}'" for c, word in codes if word)
        return f"case {raw} {whens} end", {f"{base(name)}_unknown_code": f"{raw} is not null and {raw} not in ({', '.join(c for c, _ in codes)})"}
    number, (lo, hi) = f"try_cast({raw} as double)", checked.span(a["valid_range"], f"{where}: valid_range")
    factor = UNITS[checked.one_of(a.get("unit"), UNITS, f"{where}: unit")] if base(name) != name else None
    ours = f"round({number} * {factor!r}, 3)" if factor else number
    return f"case when {number} between {lo} and {hi} then {ours} end", {f"{base(name)}_out_of_range": f"{raw} is not null and not coalesce({number} between {lo} and {hi}, false)"}


def length_of(cfg):
    """The column that km are added up from: the publisher's own section length, or the drawn line for a source that gives none."""
    return "length_source_m" if "length_source_m" in cfg["columns"] else "length_m"


def one_value(con, name, length="length_source_m"):
    """{class: value} where one value has nearly all km of a road class: filled in by a rule, or so regular that nobody can tell."""
    n = base(name)
    found = con.execute(f"""select cls, original, word from (select *, sum(m) over (partition by cls) as whole from (select coalesce(functional_class_original, '') as cls, {n}_original as original, any_value({name})::varchar as word,
        sum({length}) as m from rows_ where {name} is not null and {ONE_SIDE} group by 1, 2)) where m >= {SHARE} * whole and whole >= {LEAST_KM * 1000}""").fetchall()
    if name == "surface" and any(word == "paved" for *_, word in found):
        # A publisher who has unpaved roads in the same area tells the two apart, so "paved" on all its streets or main roads is what it saw, not what it filled in (the Netherlands, 2026-12-30).
        # One material on a whole class, such as asphalt, may still be a default, and so may unpaved on every track: those stay.
        if con.execute(f"select coalesce(sum({length}), 0) from rows_ where surface in {UNPAVED} and {ONE_SIDE}").fetchone()[0] >= LEAST_KM * 1000:
            found = [f for f in found if f[2] != "paved"]
    return {cls: original for cls, original, _ in found}


def write(con, cfg, area, table, t, path, meta):
    """Writes one area's file from the view `raw`; returns the values that look filled in, {attribute: {class: value}}."""
    from . import provenance, safely
    from .convert import COMMON, ORDER, PLACE, extra_json, flag_list, lit
    where = f"{cfg['id']}, {table}"
    if unknown := set(t["attributes"]) - set(ATTRIBUTES):
        raise ValueError(f"{where}: unknown attributes {sorted(unknown)}")
    common = {**{c: "null" for c in COMMON}, "source_id": lit(provenance.area_id(cfg, area)), "area": "area", **cfg["columns"]}
    lines = cfg.get("geometry") != "none"  # else a table of sections whose lines are not published
    geometry = common.pop("geometry") if lines else "null::geometry"
    common.pop("length_m")
    cols, rules = [f"({common[c]})::{COMMON[c]} as {c}" for c in common], {**(cfg.get("flags") or {}), **(t.get("flags") or {})}
    made = columns()
    for name, a in t["attributes"].items():
        ours, flags = value(name, a, where)
        if no := a.get("not_believed"):
            flags |= {f"{base(name)}_not_believed": f"({ours}) is not null and ({no})"}
            ours = f"case when not coalesce({no}, false) then {ours} end"
        rules |= flags | ({f"{base(name)}_suspected_default": f"({ours}) is not null and ({a['suspected_default']})"} if a.get("suspected_default") else {})
        cols += [f"({ours})::{made[name]} as {name}", f"trim(({a['value']})::varchar) as {base(name)}_original"]
        if base(name) != name:
            cols.append(f"case when {base(name)}_original is not null then {lit(a['unit'])} end as {base(name)}_unit")
    cols += [f"({sql})::{made[checked.one_of(c, made, f'{where}: a name under dates')]} as {c}" for c, sql in (t.get("dates") or {}).items()]
    given = {n for name in t["attributes"] for n in (name, f"{base(name)}_original", *([f"{base(name)}_unit"] if base(name) != name else []))} | set(t.get("dates") or {})
    cols += [f"null::{ty} as {c}" for c, ty in made.items() if c not in given]
    any_value = " or ".join([f"{base(n)}_original is not null" for n in t["attributes"]] + [f"{in_extra(n, where)} is not null" for n in t.get("also") or []])
    con.execute(f"""create or replace temp table rows_ as select * from (select {', '.join(cols)}, {geometry} as geometry, {extra_json(t.get('extra'))} as extra, {flag_list(rules)} as flags_ from raw) where {any_value}""")
    if not con.execute("select count(*) from rows_").fetchone()[0]:
        raise ValueError(f"{area}, {table}: no rows were read")
    drawn = "case when ST_Dimension(geometry) = 1 then ST_Length_Spheroid(geometry) end"
    length = "length_source_m" if length_of(cfg) == "length_source_m" else drawn
    found = {name: one_value(con, name, length) for name, a in t["attributes"].items() if a.get("one_value", True)}
    more = {f"{base(name)}_one_value": " or ".join(f"(coalesce(functional_class_original, '') = {lit(c)} and {base(name)}_original = {lit(v)})" for c, v in classes.items())
            for name, classes in found.items() if classes}
    more |= {} if not lines else {"geometry_missing": "geometry is null or ST_IsEmpty(geometry) or length_m = 0",  # a line from a point to the same point has no centroid either
              "length_mismatch": "abs(length_m - length_source_m) > greatest(50, 0.2 * length_source_m)"}
    path.parent.mkdir(parents=True, exist_ok=True)
    safely.table(con, f"""select {'* exclude (geometry)' if lines else '*'}, {provenance.added_columns(meta)} {", ST_SetCRS(geometry, 'EPSG:4326') as geometry" if lines else ''}
        from (select {', '.join(COMMON)}, {', '.join(made)}, list_concat(flags_, {flag_list(more)}) as flags, extra {', geometry' if lines else ''} from (select *, {drawn} as length_m from rows_)) whole
        order by {PLACE if lines else 'source_record_id'}, {ORDER}""", path, provenance.parquet_options(meta or {'source_id': cfg['id']}))
    return {base(name): classes for name, classes in found.items() if classes}


def once(con, src, rows, road="1"):
    """{name: km of road under the rows for which the SQL rows[name] holds}, by the lines as drawn: a stretch counts once, however many rows lie on it. A publisher with a table for each attribute gives every
    stretch several rows, and no name or record id says so reliably; the lines do. road: SQL for the km of road in a km of line, for a publisher who draws both carriageways."""
    from .convert import pieces_beside
    n, any_of = range(len(rows)), " or ".join(f"r{i}" for i in range(len(rows)))
    con.execute(f"create or replace temp table once_ as select ({road})::double as road, geometry, {', '.join(f'coalesce({x}, false) as r{i}' for i, x in enumerate(rows.values()))} from {src}")
    pieces_beside(con, f"select rowid as id, if({any_of}, true, null) as value, geometry from once_")
    # the lines beside a piece, how many of them have each value: few pieces have any
    con.execute(f"create or replace temp table beside_ as select o.s, {', '.join(f'count(*) filter (r{i}) as n{i}' for i in n)} from line_others o join once_ b on b.rowid = o.b where o.beside group by o.s")
    found = con.execute(f"""select {', '.join(f'coalesce(sum(m / (1 + coalesce(n{i}, 0))) filter (r{i}), 0) / 1000' for i in n)} from
        (select p.m * a.road as m, {', '.join(f'a.r{i}, k.n{i}' for i in n)} from line_pieces p join once_ a on a.rowid = p.id left join beside_ k on k.s = p.rowid where p.y >= -91 and p.y < 91)""").fetchone()
    con.execute("drop table line_pieces; drop table line_others; drop table beside_; drop table once_")
    return dict(zip(rows, found))


def stats(con, path, names, length="length_source_m", lines=True, each_once=False):
    """Rows and km of one area's file, for the table and for every attribute, km by the column `length`: `km` all rows, `km_once` one side of the road, `km_not_suspect` without the values that look filled in. `lines` is false for a source without geometry. each_once: the last two by the drawn lines, each stretch once, as in the index of a release; not where the publisher's own totals are the test."""
    from .convert import lit
    src, some = f"read_parquet({lit(path)})" if lines else f"(select *, 'LINESTRING EMPTY'::geometry as geometry from read_parquet({lit(path)}))", " or ".join(f"{n} is not null" for n in names) or "true"  # a table without attributes of its own has only rows with a value in `extra`
    cur = con.execute(f"""select count(*) as rows_all, count(distinct source_record_id) as distinct_ids, count(*) filter ({some}) as ok_rows, coalesce(sum({length}) filter ({some}), 0) / 1000 as ok_km,
        coalesce(sum(length_m) filter ({some}), 0) / 1000 as ok_geom_km, coalesce(sum({length}) filter (({some}) and {ONE_SIDE}), 0) / 1000 as ok_km_once,
        count(*) filter (ST_GeometryType(geometry)::varchar <> 'LINESTRING') as not_linestring, count(*) filter (geometry is null or ST_IsEmpty(geometry) or not ST_IsValid(geometry)) as bad_geometry,
        min(ST_XMin(geometry)) as xmin, min(ST_YMin(geometry)) as ymin, max(ST_XMax(geometry)) as xmax, max(ST_YMax(geometry)) as ymax from {src}""")
    s = dict(zip([d[0] for d in cur.description], cur.fetchone()))
    if not lines: s |= {"not_linestring": 0, "bad_geometry": 0}
    s["flags"] = {f: {"rows": n, "km": round(km or 0, 1)} for f, n, km in con.execute(f"select unnest(flags) f, count(*), sum({length}) / 1000 from {src} group by 1 order by 1").fetchall()}
    s["attributes"] = {n: dict(zip(("rows_all", "ok_rows", "ok_km", "ok_km_once", "ok_km_not_suspect"), con.execute(f"""select count({base(n)}_original), count({n}), coalesce(sum({length}) filter ({n} is not null), 0) / 1000,
        coalesce(sum({length}) filter ({n} is not null and {ONE_SIDE}), 0) / 1000, coalesce(sum({length}) filter ({n} is not null and {ONE_SIDE} and not list_has_any(flags, ['{base(n)}_one_value', '{base(n)}_suspected_default'])), 0) / 1000
        from {src}""").fetchone())) for n in names}
    if lines and each_once:
        km = once(con, src, {"": f"({some}) and {ONE_SIDE}"} | {n: f"{n} is not null and {ONE_SIDE}" for n in names} | {f"{n}, not suspect": f"{n} is not null and {ONE_SIDE} and not list_has_any(flags, ['{base(n)}_one_value', '{base(n)}_suspected_default'])" for n in names})
        s["ok_km_once"] = km[""]
        for n in names: s["attributes"][n] |= {"ok_km_once": km[n], "ok_km_not_suspect": km[f"{n}, not suspect"]}
    return s


def problems(where, s, t, total, unit_km):
    """What differs from the publisher's own totals, which are called <column>_rows, <column>_ok_rows and <column>_ok_length."""
    out = [f"{where}: record ids repeat"] * (s["distinct_ids"] != s["rows_all"]) + [f"{where}: {s['not_linestring']} not linestrings, {s['bad_geometry']} bad geometries"] * bool(s["not_linestring"] or s["bad_geometry"])
    for name, a in t["attributes"].items():
        mine, column = s["attributes"][name], a["value"]
        no = s["flags"].get(f"{base(name)}_not_believed", {"rows": 0, "km": 0})  # the API counts them
        mine = mine | {"ok_rows": mine["ok_rows"] + no["rows"], "ok_km": mine["ok_km"] + no["km"]}
        for key, label in (("rows_all", "rows"), ("ok_rows", "ok_rows")):
            if mine[key] != int(total[f"{column}_{label}"]): out.append(f"{where} {name}: {mine[key]} {key}, API says {int(total[f'{column}_{label}'])}")
        if abs(mine["ok_km"] - total[f"{column}_ok_length"] * unit_km) > 0.1: out.append(f"{where} {name}: {mine['ok_km']:.1f} km, API says {total[f'{column}_ok_length'] * unit_km:.1f}")
    return out


def file_problems(where, s, expected):
    """For a source that is files: `rows`, and under `values` the number of each attribute's original values, counted in the publisher's file by the config's own SQL (`expected`)."""
    out = [f"{where}: {s['rows_all']} rows, expected {expected['rows']}"] * (s["rows_all"] != expected["rows"]) + [f"{where}: record ids repeat"] * (s["distinct_ids"] != s["rows_all"])
    out += [f"{where}: {s['bad_geometry']} missing or invalid geometries"] * bool(s["bad_geometry"])
    return out + [f"{where} {n}: {s['attributes'][n]['rows_all']} values, expected {v}" for n, v in expected["values"].items() if s["attributes"][n]["rows_all"] != v]


def originals(t):
    """SQL for all original values of a row in one text, `lanes=2; surface=7`, in the config's order (for a source without attributes the fields of `also`, `width_class=under 3 m`): what the `sample` SQL of a source that is files has to return as its second column."""
    return "concat_ws('; ', " + ", ".join(f"'{base(n)}=' || {base(n)}_original" for n in t["attributes"]) + ("" if t["attributes"] else ", ".join(f"'{n}=' || {in_extra(n)}" for n in t["also"])) + ")"


def add_up(parts):
    """The statistics of several areas together."""
    out = {k: sum(p[k] for p in parts) for k in ("rows_all", "ok_rows", "ok_km", "ok_km_once", "ok_geom_km")} | {"flags": {}, "attributes": {}}
    for kind in ("flags", "attributes"):
        for p in parts:
            for name, values in p[kind].items():
                have = out[kind].setdefault(name, dict.fromkeys(values, 0))
                for k, v in values.items(): have[k] = round(have[k] + v, 1)
    return out


def sample(con, cfg, t, files, seed, n, get):
    """n random rows against the live API, by record id: every attribute as published, the length and every coordinate."""
    from .convert import lit
    f, names = cfg["fetch"], list(t["attributes"])
    rows = con.execute(f"""select source_record_id, area, length_source_m, ST_AsText(geometry), {', '.join(f'{base(x)}_original' for x in names)} from (select * from read_parquet({files})
        order by hash(source_record_id || {lit(seed)}) limit {n})""").fetchall()
    body, _ = get(f["url"] + ".csv", {"$select": ",".join([f["key"], f["area_column"], "sectionlength", "line", *(a["value"] for a in t["attributes"].values())]), "$where": f"{f['key']} in ({','.join(r[0] for r in rows)})"})
    live, result = {r[f["key"]]: r for r in csv.DictReader(gzip.decompress(body).decode().splitlines())}, []
    for rid, area, length, wkt, *mine in rows:
        r = live.get(rid)
        bad = ["not in the live API"] if r is None else [f"{x}: {m}, not {r[t['attributes'][x]['value']]}" for x, m in zip(names, mine) if (m or "") != r[t["attributes"][x]["value"]]]
        if r is not None:
            if str(cfg["areas"][area]) != r[f["area_column"]]: bad.append("area")
            if abs(float(r["sectionlength"]) * f["totals"]["length_unit_m"] - length) > 1e-6: bad.append("length")
            a, b = ([[float(x) for x in p.split()] for p in w[w.index("(") + 1:-1].split(",")] for w in (r["line"], wkt))
            if len(a) != len(b) or any(abs(x - y) > 1e-9 for p, q in zip(a, b) for x, y in zip(p, q)): bad.append("geometry")
        result.append({"id": rid, "area": area, **{x: m for x, m in zip(names, mine) if m is not None}, "mismatch": bad})
    return result
