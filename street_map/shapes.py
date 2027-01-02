"""Step 1 of the map of single roads: what an edition hands out in one place, a country or a US state, as light lines and points for tippecanoe.

RST_DATA=<folder of the edition> uv run --no-project --with duckdb,pyyaml,numpy,numba,shapely,pyarrow python street_map/shapes.py US-MA

Reads  $RST_DATA/out, and the list of the edition (LIST): only sources with take = yes. Of these only the rows and values that rst/release.py lets out, in the released form of rst/overture_form.py,
       so the map never shows a value that the download does not have. Not drawn although a table has them: rows without any of the values below, without a shape, not built yet, or a ferry.
Writes $STREET_MAP/lines/<place>/{limit,volume,road}.geojsonl and $STREET_MAP/lines/<place>/sources.json. Sources with a share-alike license are left out (DECISIONS.md, 3); join.py stops if one gets here all the same.

Neighboring rows of one route of a source become one line where everything that the map says of them is the same. Lines of different sources stay apart, and so do their values.

What a line says (short, because it is in every tile): s number of the source, the same in all places of an edition (numbers()), z the kinds for which another line is drawn in its stead (once.py), n name, r road number, y year, d direction (forward, backward, one_way; nothing where it is both or not said),
c kind of road for its width on the map and the zoom from which it is there: 1 motorway, or the highest class where a country has none for motorways, to 5 local street. By CLASS and classes.csv, the agencies' own classes, and in a few tables their road numbers; where the agency says none, by unclassed(). Nothing else follows from it, and the panel does not show it. A number at the end of a letter is 1 where the coverage map would not count the value (filled in, modeled, a general limit).
  limit   v limit, u unit, v1, w why the released form does not take it for a limit set here (WHY in rst/overture_form.py), a when it applies, g the vehicles it is for
  volume  v vehicles a day, v1, k year of the count, e 1 if the publisher estimated it, o 1 if its count is more than five years old, t vehicles in one piece (trucks and buses), m trucks with trailers, p heavy vehicles in percent, t1
  road    l lanes, l1, f surface, f1, w width as published, u its unit, h what the width is of, w1
  points  also x, what a bridge crosses
"""
import csv, fnmatch, functools, json, os, pathlib, shutil, sys, tempfile, time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "coverage_map")]
import once  # noqa: E402
import attributes as A  # noqa: E402  what counts on the coverage map
from attributes import lines as L  # noqa: E402
from rst import editions, hpms_years, places, provenance, release  # noqa: E402
from rst.convert import connect, lit  # noqa: E402

NUMBERS = ROOT / "street_map/numbers.csv"  # which source a number in the tiles means
LIST = ROOT / "rst/release_seventh_batch.csv"
THEMES = {"speed_limits": "limit", "traffic": "volume", "road_attributes": "road"}
NOT_DRAWN = ["unbuilt", "ferry"]
CLASS = """case when functional_class in ('interstate', 'motorway', 'other_freeway_expressway') then 1 when functional_class in ('trunk', 'other_principal_arterial', 'primary') then 2
  when functional_class in ('minor_arterial', 'secondary') then 3 when functional_class in ('major_collector', 'minor_collector', 'collector', 'tertiary') then 4 when functional_class is not null then 5 end"""
MOTORWAYS = ["interstate", "motorway", "other_freeway_expressway", "freeway", "autobahn", "motorway_trunk", "motorway_principal", "motorway or expressway", "national_expressway"]  # so wide that the lines of two tables lie farther apart: WIDE in once.py
OWN_NETWORK = {"us_usfs_national_forest_roads_attributes"}  # forest roads have numbers too
OF_STATE_ROADS = {"se_trafikverket_korfalt", "ca_bc_mot_surface_type", "au_vic_ausrap_attributes", "nl_rws_weggeg_attributes", "fi_vayla_attributes", "nl_wkd_attributes"}  # tables without a class or a number, but of the main roads alone, by their titles in sources/
FROM_ZOOM = {1: 7, 2: 8, 3: 10, 4: 11, 5: 11}
POINTS_FROM = 13
FILLED_VOLUME = ["given_to_group", "suspected_class_default", "few_distinct_values"]  # as in coverage_map/attributes.py
WIDTHS = {"carriageway_width": "carriageway", "paved_width": "paved width", "road_width": "road", "width_unspecified": ""}


def place_of(area):
    """Tiles are made for whole countries and for US states, because in a country a table of the whole and one of a region can have the same road."""
    return area if area.startswith("US-") else area[:2]


@functools.cache
def configs(): return list(release.configs(ROOT, provenance.catalogue(ROOT)))


@functools.cache
def numbers():
    """{(id of a record, theme): its number in the tiles}, from numbers.csv, in order. A number never changes and none is given twice, so tiles of a place that were made for an older release can be joined with new ones. A new source gets the next number there."""
    with open(NUMBERS, newline="", encoding="utf-8") as f: known = {(r["id"], r["theme"]): int(r["number"]) for r in csv.DictReader(f)}
    if list(known.values()) != list(range(len(known))): raise SystemExit(f"{NUMBERS}: the numbers do not run from 0 on, each once")
    if new := sorted(taken() - set(known)): raise SystemExit(f"{NUMBERS} lacks {len(new)}, to be added at its end, never in between:\n" + "\n".join(f"{i},{a},{b}" for i, (a, b) in enumerate(new, len(known))))
    return known


def taken():
    """{(id of a record, theme)} of all sources that the edition takes."""
    chosen = {r["source"] for r in csv.DictReader(open(LIST, newline="", encoding="utf-8")) if r["take"] == "yes"}
    return {(r["id"], t) for cfg, _, records in configs() if cfg["id"] in chosen for r in records for t in cfg["tables"] if t in THEMES}


def unclassed(source, theme, have):
    """SQL for the kind of a road whose agency does not say one. Only for when it shows and how wide: a road with a number, one with a traffic count and those of a national or state network come with the main roads, all others with the local streets."""
    if theme == "traffic" or source in OF_STATE_ROADS: return "3"
    return "case when len(routes) > 0 then 3 else 5 end" if "routes" in have and source not in OWN_NETWORK else "5"


@functools.cache
def classes():
    """The rows of classes.csv: how the agencies that do not use the words of CLASS name their main roads."""
    with open(pathlib.Path(__file__).with_name("classes.csv"), newline="", encoding="utf-8") as f: return list(csv.DictReader(f))


def kind_of(source, theme, have):
    """SQL for the kind of a road, 1 to 5: what classes.csv has for this source, else its class by the words of CLASS, else unclassed()."""
    tests = []
    for r in classes():
        if not fnmatch.fnmatchcase(source, r["source"]): continue
        field, value = r["field"], lit(r["value"])
        test = {"": "true", "route": f"len(list_filter(routes, lambda r: regexp_full_match(r.ref, {value}))) > 0", "vehicles": f"aadt >= {r['value']}"}.get(field) or (f"extra->>'{field[6:]}' = {value}" if field.startswith("extra.") else f"{field} = {value}")
        if (needs := {"": None, "route": "routes", "vehicles": "aadt"}.get(field, field.split(".")[0])) is None or needs in have: tests.append(f"when {test} then {r['kind']}")
    return f"coalesce({f'case {chr(32).join(tests)} end' if tests else 'null'}, {CLASS if 'functional_class' in have else 'null'}, {unclassed(source, theme, have)})"


def folder():
    return pathlib.Path(os.environ.get("STREET_MAP") or places.folder("COVERAGE_MAP") / "street-trial")


def tables(con, area, tmp, chosen, data):
    """(id of the config, its record, theme, SQL of the released rows) of each table that the edition has for this area: the rules of build() in rst/release.py, without its papers."""
    going, goes = [], {}
    fine = lambda rec: rec["license"]["redistribute"] != "share_alike"  # the edition 2026-12-25.0 still has eight that are not
    for cfg, record_of, records in configs():
        if cfg["id"] in chosen and chosen[cfg["id"]] is None:
            goes |= {r["id"]: False for r in records if fine(r)}
            if area in cfg["areas"] and fine(record_of(area)): going.append((cfg, record_of(area)))
    for theme, ids in (("speed_limits", hpms_years.SOURCES["speed_limits"]), ("traffic", hpms_years.SOURCES["traffic"]), ("road_attributes", hpms_years.ATTRIBUTES)):
        if area in hpms_years.states(theme) and (files := [data / "out" / i / theme / f"{area}.parquet" for i in ids.values() if chosen.get(i, "no") is None and (data / "out" / i / theme / f"{area}.parquet").exists()]):
            hpms_years.rows_to_use(con, files, theme)
    for cfg, rec in going:
        out = {k["theme"]: k for k in release.known_of(ROOT, "leave_out") if (k["source"], k["area"]) == (cfg["id"], area)}
        rules = release.rules_of(rec, area, cfg["tables"], goes)
        for theme in cfg["tables"]:
            table, mine = data / "out" / cfg["id"] / theme / f"{area}.parquet", rules.get(theme, [])
            if theme not in THEMES or not table.exists() or theme in out and not out[theme].get("rows") or any(map(editions.whole, mine)): continue
            keep = [f"not coalesce(({out[theme]['rows']}), false)"] if theme in out else []
            keep += [f"({k['by']}) is not null" for k in release.known_of(ROOT, "split") if (k["source"], k["area"]) == (cfg["id"], area) and k["left_out"]]  # rows that lie in no state are in no table
            if cfg["id"] in hpms_years.FILLS: hpms_years.only_new(con, table, theme, table := tmp / f"{cfg['id']}.{theme}.new.parquet")
            if all(map(editions.simple, mine)): keep += [f"({r['keep']})" for r in mine]
            else: editions.apply(con, ROOT, cfg["id"], area, theme, table, mine, table := tmp / f"{cfg['id']}.{theme}.rules.parquet")
            wrong = release.doubtful(cfg["id"], area, theme, release.unsound_tables(ROOT))
            yield cfg["id"], rec, theme, release.overture_form.select(con, release.rows_of(table, " and ".join(keep) or "true"), cfg["id"], wrong)


def gone(kind, source, area, record=None):
    """Whether the ledger that the coverage map follows (coverage_map/attributes.py) has the source here only as filled in, modeled or a class. record: the one of this area, where many files stand under one source."""
    by = record if record and A.ledger().get((kind, record)) else source
    return (kind, by) in A.OLDER or bool(c := A.classes(kind, by, area)) and not c & set(A.coverage.REAL)


def says(con, sql, source, theme, area, record=None):
    """{short name: SQL} of what a row says on the map. `quality_flags` and `not_in_overture_form` are those of the released form. What counts is what counts on the coverage map: the same functions and lists say it."""
    have = {c: t for c, t, *_ in con.execute(f"describe {sql}").fetchall()}
    col = lambda c, t="varchar": f"{c}::{t}" if c in have else f"null::{t}"
    some = lambda *flags: f"coalesce(list_has_any(quality_flags, {list(flags)}), false)"
    extra = lambda k: f"nullif(extra->>'{k}', '')" if have.get("extra") == "JSON" else "null::varchar"
    left = lambda kind: f"coalesce({A.NOT_COUNTED.get((kind, source), 'false')}, false)".replace("(flags", "(quality_flags")  # rows that only the note of the ledger names
    out = {"n": "nullif(regexp_replace(trim(names.primary), '\\s+', ' ', 'g'), '')" if "names" in have else "null::varchar", "r": "array_to_string(list_transform(routes, lambda r: r.ref), ' ')" if "routes" in have else "null::varchar",
           "y": col("year", "integer"), "d": "case when direction in ('forward', 'backward', 'one_way') then direction end" if "direction" in have else "null::varchar", "c": kind_of(source, theme, have),
           "x": f"nullif(regexp_replace(trim({extra('crosses')}), '\\s+', ' ', 'g'), '')"}
    if theme == "speed_limits":
        kind = L.kind(source).replace(f"filename like '%/{L.DOUBTFUL.get(source, '-')}'", "not_in_overture_form = 'doubtful'").replace("flags", "quality_flags")
        return out | {"v": "speed_limit::double", "u": "speed_limit_unit", "v1": f"nullif(({kind} not in (1, 2) or {gone('limits', source, area, record)} or {left('limits')})::int, 0)",
                      "w": "not_in_overture_form", "a": col("applies_when"), "g": extra("vehicles")}
    if theme == "traffic":
        judged = record and record != source and ("volumes", record) in A.ledger()  # then the ledger has looked at this file by itself, and few different values are no fault
        real, truck = f"not {some(*FILLED_VOLUME[:2] if judged else FILLED_VOLUME)} and not {gone('volumes', source, area, record)} and not {left('volumes')}", "coalesce(aadt_single_unit_trucks, aadt_combination_trucks, heavy_share_pct)" if "aadt_single_unit_trucks" in have else "heavy_share_pct"
        share = "round((coalesce(aadt_single_unit_trucks, 0) + coalesce(aadt_combination_trucks, 0)) / nullif(aadt, 0), 3)" if "aadt_single_unit_trucks" in have else "round(heavy_share_pct / 100, 3)"
        # one share of trucks on many roads was applied, not counted: SHARE_REPEATED of the coverage map
        same = [s for s, in con.execute(f"select s from (select {share} s, sum(coalesce(length_m, 0)) m from ({sql}) where aadt > 100 and {truck} > 0 and {real} group by 1) qualify m > {A.SHARE_REPEATED} * sum(m) over () and count(*) over () > 1").fetchall()]
        return out | {"v": "aadt::double", "v1": f"nullif((not ({real}))::int, 0)", "k": "count_year", "o": f"case when {some('measured_over_5_years_old')} then 1 end", "e": "case when basis = 'estimated' then 1 end", "t": col("aadt_single_unit_trucks", "double"), "m": col("aadt_combination_trucks", "double"), "p": "heavy_share_pct",
                      "t1": f"case when {truck} is not null and (not ({real}) or {truck} = 0 and coalesce(aadt, 0) >= 100 or aadt > 100 and coalesce({share} in ({', '.join(map(str, same)) or 'null'}), false)) then 1 end"}
    filled = lambda b, *more: f"({some(*map(release.overture_form.flag, (f'{b}_one_value', f'{b}_suspected_default', *more)))} or {gone(b if b in ('surface', 'lanes') else 'width', source, area)})"
    widths = [w for w in WIDTHS if f"{w}_m" in have]
    first = lambda sql_: "case " + " ".join(f"when {w}_m is not null then {sql_(w)}" for w in widths) + " end" if widths else "null"
    return out | {"l": col("lane_count", "integer"), "l1": f"case when {'lane_count' if 'lane_count' in have else 'null'} is not null and {filled('lanes', *A.DOUBTFUL['lanes'])} then 1 end",
                  "f": "nullif(surface, 'other')" if "surface" in have else "null::varchar", "f1": f"case when {col('surface')} is not null and {filled('surface', *A.DOUBTFUL['surface'])} then 1 end",
                  "w": f"({first(lambda w: f'coalesce(try_cast({w}_original as double), round({w}_m, 2))')})::double", "u": f"({first(lambda w: f'case when try_cast({w}_original as double) is not null then {w}_unit else $$m$$ end')})::varchar",
                  "h": f"({first(lambda w: lit(WIDTHS[w]))})::varchar", "w1": f"({first(lambda w: f'case when {filled(w)} then 1 end')})::int"}


VALUE = {"limit": {"l": ("v",)}, "volume": {"v": ("v",), "t": ("t", "m", "p")}, "road": {"n": ("l",), "s": ("f",), "w": ("w",)}}  # letter of the switch: the properties with its value; the first with a 1 behind it marks one that does not count


def write(con, sql, what, theme, number, out):
    """Writes the lines and points of one table, as `out`. Returns the rows and km of the table as the edition has it, then those with a value or a line, how many of them are drawn, and their km."""
    kinds = VALUE[THEMES[theme]]; value = " or ".join(f"{x} is not null" for v in kinds.values() for x in v); names = list(what)
    have = {c for c, *_ in con.execute(f"describe {sql}").fetchall()}
    con.execute(f"""create or replace temp table told as select *, shape is not null and not coalesce(ST_IsEmpty(shape), true) and not not_drawn as drawn, coalesce(ST_Dimension(shape), 0) = 1 as line from (select {', '.join(f'{v} as "{k}"' for k, v in what.items())}, {'route_id' if 'route_id' in have else 'null'} as route, {f'coalesce(list_contains({MOTORWAYS}, functional_class), false)' if 'functional_class' in have else 'false'} as wide, coalesce(length_m, 0) as length_m,
        coalesce(list_has_any(quality_flags, {NOT_DRAWN}), false) as not_drawn, ST_GeomFromWKB(ST_AsWKB(ST_Force2D(geometry))) as shape from ({sql}))""")
    whole = con.execute("select count(*), sum(length_m) / 1000 from told").fetchone()  # as in the index of the edition
    con.execute(f"delete from told where not (({value}) or line)")  # a line without a value is drawn too: without it other roads would hang in the air
    rows, drawn, km = con.execute("select count(*), count(*) filter (drawn), sum(length_m) filter (drawn) / 1000 from told").fetchone()
    # what depends on a shape stands in a column of its own: tests/test_repacked.py says why no filter asks the shape itself
    keys = ", ".join(f'"{k}"' for k in names)
    # the direction of a line means something, so parts are only joined end to start; what has no route stays as it is
    con.execute(f"""create or replace temp table joined as
        select {keys}, ST_LineMerge(ST_Collect(list(shape)), true) as shape, bool_or(wide) as wide from told where drawn and line and route is not null group by {keys}, route
        union all select {keys}, shape, wide from told where drawn and (route is null or not line)""")
    some = lambda sure: " || ".join(f"case when ({' or '.join(f'{x} is not null' for x in v)}){f' and {v[0]}1 is null' if sure else ''} then '{k}' else '' end" for k, v in kinds.items()); name = " || case when n is not null then 'm' else '' end"
    any_ = lambda sql_: f"(select x || case when x <> '' then 'u' else '' end from (select {sql_} as x))"
    con.execute(f"""copy (select json_merge_patch('{{}}', json_object('s', {number}, {', '.join(f"'{k}', {chr(34)}{k}{chr(34)}" for k in names)}))::varchar as says, c, wide, {number} as table_no, {any_(some(True))}{name} as sure, {any_(some(False))}{name} as given, ST_AsWKB(shape) as shape,
        ST_Dimension(shape) = 1 as line from joined) to {lit(out)} (format parquet, compression zstd)""")
    return {"table_rows": whole[0], "table_km": round(whole[1] or 0, 1), "rows": rows, "drawn": drawn, "km": round(km or 0), "joined": con.execute("select count(*) from joined").fetchone()[0]}


def lay_out(con, tables, home):
    """Puts the tables of a place together, says which line of several on one road is drawn, and writes the files for tippecanoe. tables: {number: (files, layer, km)}."""
    ranks = {n: i for i, (n, x) in enumerate(sorted(tables.items(), key=lambda t: (-t[1][2], t[0])))}; src = f"read_parquet({[str(f) for x in tables.values() for f in x[0]]!r})"
    con.execute(f"create or replace temp table told as select row_number() over () as id, says, c, wide, table_no, sure, given, line, ST_GeomFromWKB(shape) as shape from {src}")
    con.execute(f"create or replace temp view every as select id, table_no, sure, given, wide, shape, case table_no {' '.join(f'when {n} then {i}' for n, i in ranks.items())} end as rank from told where line"); once.mark(con)
    zoom = f"case when not line then {POINTS_FROM} {' '.join(f'when c = {c} then {z}' for c, z in FROM_ZOOM.items())} end"
    for layer in THEMES.values():
        mine = [n for n, x in tables.items() if x[1] == layer]
        con.execute(f"""copy (select '{{"type":"Feature","tippecanoe":{{"minzoom":' || {zoom} || '}},"properties":' || case when z is null then says else says[:-2] || ',"z":"' || z || '"}}' end || ',"geometry":' || ST_AsGeoJSON(ST_ReducePrecision(shape, 0.0000001)) || '}}'
                from (select says, c, line, z, m.shape from told t join marked m using (id) where list_contains({mine}::int[], table_no) union all select says, c, line, null, shape from told where not line and list_contains({mine}::int[], table_no))) to {lit(home / f'{layer}.geojsonl')} (format csv, header false, quote '', escape '', delimiter E'\\x01')""")


def main(place):
    if "RST_DATA" not in os.environ: raise SystemExit("RST_DATA has to name the folder of the edition: the usual one holds other tables")
    home, data, t0 = folder() / "lines" / place, places.folder("RST_DATA"), time.time(); shutil.rmtree(home, ignore_errors=True); home.mkdir(parents=True); (folder() / "tmp").mkdir(exist_ok=True)
    con, told, made = connect(), [], {}
    con.execute(f"set threads={os.environ.get('STREET_THREADS', 4)}; set memory_limit='{os.environ.get('STREET_MEMORY', '6GB')}'; set temp_directory='{folder()}/tmp/{place}'; set preserve_insertion_order=false")
    with open(LIST, newline="", encoding="utf-8") as f: chosen = {r["source"]: None if r["take"] == "yes" else r["reason"] for r in csv.DictReader(f)}
    with tempfile.TemporaryDirectory(dir=folder() / "tmp") as tmp:
        tmp = pathlib.Path(tmp)
        for area in sorted({f.stem for s in chosen if chosen[s] is None for f in (data / "out" / s).glob("*/*.parquet") if not f.name.startswith(".") and place_of(f.stem) == place}):
            for source, rec, theme, sql in tables(con, area, tmp, chosen, data):
                if "geometry" not in {c for c, *_ in con.execute(f"describe {sql}").fetchall()}:  # only names of places, or numbers of roads: nothing to draw
                    x = {"table_rows": (n := con.execute(f"select count(*) from {sql if sql.lstrip().startswith('(') else f'({sql})'}").fetchone()[0]), "table_km": 0, "rows": n, "drawn": 0, "km": 0, "joined": 0, "no_shapes": True}; told.append({"number": numbers()[rec["id"], theme], "id": rec["id"], "area": area, "theme": theme, **x}); print(area, source, theme, x, flush=True); continue
                number = numbers()[rec["id"], theme]; file = tmp / f"{number}.{area}.lines.parquet"
                x = write(con, sql, says(con, sql, source, theme, area, rec["id"]), theme, number, file)
                made.setdefault(number, []).append((file, THEMES[theme], x["km"])); told.append({"number": number, "id": rec["id"], "area": area, "theme": theme, **x}); print(area, source, theme, x, round(time.time() - t0), "s", flush=True)
        if made: lay_out(con, {n: ([f[0] for f in x], x[0][1], sum(f[2] for f in x)) for n, x in made.items()}, home)
    (home / "sources.json").write_text(json.dumps(told, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"); print(place, "lines ready", round(time.time() - t0), "s", flush=True)


if __name__ == "__main__": main(sys.argv[1])
