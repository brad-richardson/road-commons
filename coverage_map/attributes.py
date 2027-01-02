"""What the coverage map knows about a road: one bit per attribute. To add an attribute, add a line to ATTRIBUTES and a rule to rows(), then run strokes.py, match.py and pyramid.py again. The Overture points stay."""
import functools, pathlib, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "map"), str(ROOT / "areas")]
import coverage, lines  # noqa: E402
from rst.overture_form import NO_LANE_COUNT, NO_SURFACE  # noqa: E402

# name: (bit of a real value, bit of a filled-in one: modelled, a default, or one value over a whole file)
ATTRIBUTES = {"limits": (0, 1), "volumes": (2, 3), "trucks": (4, 5), "lanes": (6, 7), "surface": (8, 9), "width": (10, 11)}
NAMES = list(ATTRIBUTES)
SHARE_REPEATED = 0.10  # one truck share on this part of an area's truck km (volumes over 100): the share was applied, not counted. Shares that the publisher gives in whole percent repeat by themselves, so only counts are tested
ONE_VALUE = 0.99  # one number of lanes, surface or width on this part of a file: a default
X = lambda *keys: "coalesce(" + ", ".join(f"nullif(json_extract_string(extra, '$.{k}'), '')" for k in keys) + ")"
TRUCK_COUNT, TRUCK_PCT = X("aadt_heavy", "aawt_heavy", "heavy_vehicles"), X("heavy_pct", "heavy_share_pct", "heavy_vehicles_pct", "truck_pct", "single_unit_trucks_pct")
LANES = X("lanes", "lanes_per_direction", "lanes_forward")
SURFACE = X("surface", "pavement", "surface_type", "surface_code", "pavement_type_code")
WIDTH = X("width_m", "carriageway_width_m", "surface_width_ft", "paved_width_ft", "surface_width")
WIDTH_CLASS = X("width_class")  # only a class, such as "3.5 to 7 m"; with width_from_m and width_to_m where the publisher says what it means
NOT_KNOWN = "('0', '0.0', 'unknown', 'other', 'n/a', 'none', 'non conosciuto', 'null', '-1')"


# What counts as real follows the ledgers, areas/coverage.csv and areas/attributes.csv, so that the map and COVERAGE.md agree by construction: by source, area and kind. Where a ledger has both real and other km of
# a source in one area, the flags of the rows tell them apart, by the same rule with which the ledger was measured (map/lines.py for limits, areas/attribute_measure.py for road data), or a line of NOT_COUNTED.
OLDER = {("volumes", "it_piemonte_svr_2024")}  # COVERAGE.md has only the next year of the same traffic model
NOT_COUNTED = {  # (theme, source): the rows that the ledger does not count, where its note says which and no flag of the general kind does
    ("limits", "ca_ab_grande_prairie_county"): "list_contains(flags, 'private_road')", ("limits", "ca_bc_kamloops_streets"): "list_contains(flags, 'low_value_unexplained')",
    ("volumes", "de_uba_hauptverkehrsstrassen_2022"): "basis = 'estimated'",  # Hesse, Bremen and Bavaria reported a traffic model or an old count carried forward
    ("volumes", "fr_marne_classement_sonore"): "basis = 'estimated'", ("volumes", "fr_tarn_classement_sonore"): "basis = 'estimated'", ("volumes", "ca_on_sudbury_traffic_counts"): "year = 2017"}
OFF_ROAD = ("walking_and_cycling", "farm_or_forest_way")  # their surface, lanes and width are not the road's beside them; as in areas/attribute_measure.py


@functools.cache
def ledger():
    """{(kind, source): {area: its classes}}, without the ramps, which the ledger of road data has apart."""
    seen = {}
    for file in ("coverage.csv", "attributes.csv"):
        for r in coverage.rows(file):
            if r["class"] != "ramp": seen.setdefault((r["theme"], r["source"]), {}).setdefault(r["area"], set()).add(r["class"])
    return seen


def classes(kind, source, area):
    """The classes that the ledger gives a source in an area: its own line and those of its parts, or that of the country, or of all its areas there or anywhere. Empty if the ledger does not have the source for this kind."""
    has = ledger().get((kind, source), {})
    for fits in (lambda a: a == area or a.startswith(area + "-"), lambda a: a == area[:2], lambda a: a[:2] == area[:2], lambda a: True):
        if got := [c for a, c in has.items() if fits(a)]: return set().union(*got)
    return set()


def areas_without(kind, source, files):
    """SQL for the rows in areas where the ledger has the source only as filled in, modelled or a class."""
    bad = [a for a in sorted({pathlib.Path(f).stem for f in files}) if (c := classes(kind, source, a)) and not c & set(coverage.REAL)]
    return f"area in ({', '.join(map(repr, bad))})" if bad else "false"


def not_real(theme, source, files):
    """SQL for the limits or volumes that the ledger does not count, whatever their flags say."""
    return "true" if (theme, source) in OLDER else f"({areas_without(theme, source, files)} or coalesce({NOT_COUNTED.get((theme, source), 'false')}, false))"


def kind_of_limit(source, files):
    """SQL for the kind of a limit (map/lines.py), with what the ledger says of the source: 1 and 2 are real. For the map and for the comparison with OpenStreetMap."""
    return f"case when {not_real('limits', source, files)} then 4 else {lines.kind(source)} end"


def road_data(source, files, name, value, filled, only_class="false"):
    """The bits of surface, lanes or width of a row, as SQL. value, filled, only_class: SQL for a row that has a number or word, one that is filled in, and one that has only a class.
    Nothing is drawn where the ledger does not have the source for this kind, or only for tracks: the same values then stand in the table road_attributes of another id, or on no road of the network."""
    if not set().union(*ledger().get((name, source), {}).values()) - {"track"}: return "0"
    real, some = (1 << b for b in ATTRIBUTES[name])
    return f"(case when {value} and not ({filled}) and not ({areas_without(name, source, files)}) then {real} when {value} or {only_class} then {some} else 0 end)"


# In the table road_attributes: the columns of each attribute. What rst/attributes.py flags as one value for a whole road class, or as the publisher's own default, is filled in. The width of a lane is not that of the road
OF_ROAD = {"lanes": ("lanes", "lanes_one_direction", "lanes_forward"), "surface": ("surface",), "width": ("carriageway_width_m", "paved_width_m", "road_width_m", "width_unspecified_m")}
DOUBTFUL = {"lanes": NO_LANE_COUNT, "surface": NO_SURFACE}  # flags with which a release leaves the value out of `lane_count` and `road_surface`: drawn like filled-in values, not as real ones


def road_rows(con, source):
    """rows() for the table road_attributes, which has its values in columns of their own. False for a table without lines, such as Peru's, which names the roads only."""
    have = {r[0] for r in con.execute(f"describe select * from read_parquet({lines.files(source, 'road_attributes')!r}, union_by_name=true)").fetchall()}
    if "geometry" not in have: return False
    parts, theirs, files = [], lines.gives_up(source), lines.files(source, "road_attributes")
    for name, columns in OF_ROAD.items():
        columns = [c for c in columns if c in have]  # a table from before a new column came in lacks it
        only_class = f"coalesce(lower({WIDTH_CLASS}) not in {NOT_KNOWN}, false)" if name == "width" and "extra" in have else "false"
        if not columns and only_class == "false": continue
        there = lambda c: f"({c} is not null" + (" and surface <> 'other'" if c == "surface" else "") + (f" and {theirs[c]}" if c in theirs else "") + ")"; base = lambda c: c.removesuffix("_m")
        real, some = (" or ".join(f"({there(c)}{more(base(c))})" for c in columns) or "false" for more in (lambda b: f" and not list_has_any(flags, {[f'{b}_one_value', f'{b}_suspected_default', *DOUBTFUL.get(b, [])]})", lambda b: ""))
        parts.append(road_data(source, files, name, f"({some})", f"not ({real})", only_class))
    on_road = f" and coalesce(functional_class, '') not in {OFF_ROAD!r}" if "functional_class" in have else ""
    con.execute(f"""create or replace temp table rows as select * from (select ({' | '.join(parts) or '0'})::usmallint bits, area, coalesce(length_m, 0) m, null::double kmh, 0 way, ST_AsWKB(ST_Simplify(ST_GeomFromWKB(ST_AsWKB(ST_Force2D(geometry))), 0.00002)) g
        from read_parquet({lines.files(source, 'road_attributes')!r}, union_by_name=true) where geometry is not null and not list_has_any(flags, {lines.SKIP!r}) and ST_GeometryType(geometry)::varchar like '%LINE%'{on_road}{lines.stays(source, 'road_attributes')}) where bits > 0 and g is not null""")
    return True


def rows(con, source, table, years):
    """Makes the temporary table rows(bits, area, m, kmh, way, g) for one converted table. kmh is not rounded: speed_limit_kmh is, to 80.5 for 50 mph, and a second rounding would make that 81. way: 1 the value holds along the line, -1 against it, 0 both ways or not said The rows of the map (map/lines.py) carry limits and volumes; the other attributes need no limit or volume."""
    if table == "road_attributes": return road_rows(con, source)
    src = f"read_parquet({lines.files(source, table)!r}, union_by_name=true, filename=true)"
    cols = {r[0]: r[1] for r in con.execute(f"describe select * from {src}").fetchall()}
    if "geometry" not in cols: return False
    if years: src = f"(select t.*, u.part from {src} t left join {years} u using (source_id, area, source_record_id))"
    limits = table == "speed_limits"; theme = "limits" if limits else "volumes"
    extra = "extra" in cols; col = lambda c, t="double": f"{c}::{t}" if c in cols else f"null::{t}"
    files = lines.files(source, table); kind = lines.kind(source) if limits else "case when list_has_any(flags, ['given_to_group', 'suspected_class_default', 'few_distinct_values']) then 4 else 1 end"  # the last: Massachusetts' 40,350 km of modeled local roads, in one file with counts
    counted = "false"
    if "source_id" in cols and (records := {r: v for r, in con.execute(f"select distinct source_id from {src}").fetchall() if r != source and (v := set().union(*ledger().get((theme, r), {}).values()))}):  # many files under one source: COVERAGE.md judges each, the 12 roads of Mauritania and the assumed values of Angola
        named = lambda real: ", ".join(f"'{r}'" for r, v in records.items() if bool(v & set(coverage.REAL)) == real) or "''"
        kind, counted = f"case when source_id in ({named(False)}) then 4 else {kind} end", f"source_id in ({named(True)}) and not list_has_any(flags, ['given_to_group', 'suspected_class_default'])" if not limits else "false"
    main = f"case when {'speed_limit_kmh' if limits else 'aadt'} is null then 0 when (({kind}) in (1, 2) or {counted}) and not {not_real(theme, source, files)} then 1 else 2 end"
    where = f"geometry is not null and not list_has_any(flags, {lines.SKIP!r}) and ST_GeometryType(geometry)::varchar like '%LINE%'" + (" and applies_when is null" if "applies_when" in cols else "") + (" and coalesce(part, 'used') = 'used'" if years else "") + lines.stays(source, table)
    aadt = "null::double" if limits else "aadt::double"
    count = f"coalesce(coalesce({col('aadt_single_unit')}, 0) + coalesce({col('aadt_combination')}, 0) + case when {col('aadt_single_unit')} is null and {col('aadt_combination')} is null then null else 0 end" + (f", try_cast({TRUCK_COUNT} as double)" if extra else "") + ")"
    text = lambda e: f"case when lower({e}) in {NOT_KNOWN} then null else {e} end" if extra else "null::varchar"
    con.execute(f"""create or replace temp table r as select area, coalesce(length_m, 0) m, {"case when speed_limit_unit = 'mph' then speed_limit * 1.609344 else speed_limit_kmh end" if limits else 'null::double'} kmh, case {col('direction', 'varchar')} when 'forward' then 1 when 'backward' then -1 else 0 end way, {main} main, {aadt} aadt, {'null::double' if limits else count} truck,
        {'null::double' if limits or not extra else f'try_cast({TRUCK_PCT} as double)'} pct, {text(LANES)} lanes, {text(SURFACE)} surface, {text(WIDTH)} width, {text(WIDTH_CLASS)} width_class, {f"coalesce(functional_class, '') not in {OFF_ROAD!r}" if "functional_class" in cols else 'true'} on_road,
        ST_AsWKB(ST_Simplify(ST_GeomFromWKB(ST_AsWKB(ST_Force2D(geometry))), 0.00002)) g from {src} where {where}""")
    con.execute(f"""create or replace temp table shares as with s as (select area, round(truck / aadt, 3) p, sum(m) m from r
        where main = 1 and aadt > 100 and truck > 0 group by 1, 2) select area of_area, p from s qualify m > {SHARE_REPEATED} * sum(m) over (partition by area) and count(*) over (partition by area) > 1""")
    one = {}
    for a in ("lanes", "surface", "width"):
        top = con.execute(f"select max(m) / nullif(sum(m), 0) from (select {a}, sum(m) m from r where {a} is not null group by 1)").fetchone()[0]
        one[a] = top is not None and top >= ONE_VALUE
    two = lambda a, real, some: f"(case when {real} then {1 << ATTRIBUTES[a][0]} when {some} then {1 << ATTRIBUTES[a][1]} else 0 end)"
    truck = "coalesce(truck, pct) is not null"
    bits = " | ".join([two(theme, "main = 1", "main = 2"),
                       two("trucks", f"{truck} and main = 1 and not (coalesce(truck, pct) = 0 and coalesce(aadt, 0) >= 100) and s.p is null", truck),
                       *(road_data(source, files, a, f"({a} is not null and on_road)", "true" if one[a] else "false", "(width_class is not null and on_road)" if a == "width" else "false") for a in one)])
    con.execute(f"create or replace temp table rows as select * from (select ({bits})::usmallint bits, r.area, m, kmh, way, g from r left join shares s on s.of_area = r.area and s.p = round(truck / nullif(aadt, 0), 3) and aadt > 100) where bits > 0 and g is not null")
    return True
