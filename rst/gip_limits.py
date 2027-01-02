"""Austria, GIP open export: limits of vehicles and bans of lorries per link -> the view `raw`, a row per limit. `read` in the config gives the links of the network file (layer LINK); the limits
stand there and in LINK_2_TRUCK of the routing export, the bans in LINK_2_TRUCK and TRUCK_RESTRICTION.

Where both files have a limit they agree but for a few rows, yet the truck table has none (-1) for hundreds of heights and thousands of weights of the network file, for no reason that the documentation
gives. Both are read and the lower counts. Standard of the GIP, 4.10.1: where lorries may not drive, a weight of 3.5 t is entered, so 3.5 t is often a ban of lorries and no weak bridge.

Bans have three origins: `access`, the lorry classes from 3.5, 7.5 and 16 t may not use a link that cars may, and no weight limit says why; `through`, closed to through traffic of lorries (ABUTTER_TRUCK, 4.10.2: by
order, or not fit for lorries by its build); `zone`, a ban that depends on where the lorry comes from or goes to (TRUCK_RESTRICTION, 4.10.3), whose zones are not in the open export."""
import gzip

from .convert import lit

SIZES = (("height", "m", "MAX_HEIGHT", "max_height"), ("width", "m", "MAX_WIDTH", "max_width"), ("weight", "t", "MAX_WEIGHT", "max_weight"), ("length", "m", "MAX_LENGTH", None))
CAR = 4  # bit 2 of access_tow and access_bkw: passenger cars
LORRIES = (("3500", 3.5), ("7500", 7.5), ("16000", 16))


def table(con, name, path):
    """Loads one table of the export, all text: `tbl;`, `atr;` with the names, `frm;`, `num;` with the number of rows, then `rec;` rows. The number has to be right."""
    with gzip.open(path, "rt", encoding="utf-8-sig") as f:
        head = [f.readline().rstrip("\r\n").split(";") for _ in range(4)]
    if [h[0] for h in head] != ["tbl", "atr", "frm", "num"]:
        raise ValueError(f"{path.name} is no table of the export: {head}")
    columns = ", ".join(f"{lit(c)}: 'varchar'" for c in ["k", *(c for c in head[1][1:] if c)])
    con.execute(f"""create or replace temp table {name} as select * exclude k from read_csv('{path}', delim=';', quote='"', escape='"', header=false, skip=4, auto_detect=false, null_padding=true, columns={{{columns}}}) where k = 'rec'""")
    if (n := con.execute(f"select count(*) from {name}").fetchone()[0]) != int(head[3][1]):
        raise ValueError(f"{path.name}: {n} rows, it says {head[3][1]}")


def prepare(con, cfg, area, folder):
    for name, file in (("truck_", "truck.txt.gz"), ("ban_", "zone_bans.txt.gz"), ("part_", "zone_links.txt.gz")):
        table(con, name, folder / file)
    con.execute("create or replace temp table links_ as select * from raw")
    con.execute("create or replace temp table j_ as select l.*, t.* exclude (OBJECT_ID, SHORT_ID, MAX_WIDTH, MAX_HEIGHT, MAX_WEIGHT, MAX_LENGTH), t.MAX_WIDTH as t_width, t.MAX_HEIGHT as t_height, t.MAX_WEIGHT as t_weight, t.MAX_LENGTH as t_length from links_ l left join truck_ t on t.SHORT_ID::int = l.short_id")
    parts = [f"""select '{kind}' as what, '{kind}:' || short_id as rid, '{kind}' as kind, least(x, y) as value, '{unit}' as unit, 'unknown' as way, null as vehicles_word, null::varchar as words, null::varchar as zone, x as in_truck_table, y as in_network_file,
            {'false' if network is None else 'x is distinct from y'} as differ, * exclude (x, y) from (select *, nullif(t_{kind}::double, -1) as x, nullif(nullif({network or 'null'}::double, -1), 0) as y from j_) where coalesce(x, y) is not null"""
             for kind, unit, _, network in SIZES]
    lowest = lambda col, hit: "case " + " ".join(f"when {col.format(n)} = '{hit}' then {v}" for n, v in LORRIES) + " end"
    banned = lambda way: f"case when access_{way} & {CAR} <> 0 then {lowest('ACCESS_TRUCK{}_' + way.upper(), '-1')} end"
    parts.append(f"""select 'access' as what, 'access:' || w.way || ':' || short_id as rid, 'ban' as kind, w.value as value, 't' as unit, w.way as way, 'ACCESS_TRUCK' || (w.value * 1000)::int as vehicles_word, null as words, null as zone, * exclude (f, b, w)
        from (select *, unnest(case when f = b then [{{'way': 'both', 'value': f}}] else [{{'way': 'forward', 'value': f}}, {{'way': 'backward', 'value': b}}] end) as w
              from (select *, {banned('tow')} as f, {banned('bkw')} as b from j_ where coalesce(t_weight, '-1') = '-1' and not coalesce(max_weight, -1) > 0) where coalesce(f, b) is not null) where w.value is not null""")
    parts.append(f"""select 'through' as what, 'through:' || short_id as rid, 'ban' as kind, through_from as value, 't' as unit, 'unknown' as way, 'ABUTTER_TRUCK' || (value * 1000)::int as vehicles_word, 'through traffic' as words, null as zone, * exclude through_from
        from (select *, {lowest('ABUTTER_TRUCK{}', '1')} as through_from from j_ where coalesce(abutter_car, 0) <> 1) where through_from is not null""")
    parts.append("""select 'zone' as what, 'zone:' || z.SHORT_ID as rid, 'ban' as kind, case when regexp_matches(concat_ws(' ', NAME_TEXT, FEATURE_NAME), '26 ?t') then null when TRUCK_TYPE = '1' then 3.5 when TRUCK_TYPE = '2' then 7.5 end as value, case when value is not null then 't' end as unit,
        case when TRUCK_RESTRICTION_DIRECTION = '2' then 'both' when EDGE_DIRECTION = '1' then 'forward' when EDGE_DIRECTION = '0' then 'backward' else 'unknown' end as way, 'TRUCK_TYPE ' || TRUCK_TYPE as vehicles_word, trim(coalesce(NAME_TEXT, FEATURE_NAME)) as words,
        TRUCK_RESTRICTION_ID as zone, j_.* from part_ z join ban_ r on r.OBJECT_ID = z.REFERENCE_OBJECT_ID join j_ on j_.short_id = z.LINK_SHORT_ID::int""")
    con.execute("create or replace temp table limits_ as " + " union all by name ".join(parts))
    con.execute(f"create or replace temp view raw as select *, {lit(area)} as area_ from limits_ where regional_code like 'AT%'")  # seven rows abroad are in the file; whose data they are is not said
