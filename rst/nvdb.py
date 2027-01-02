"""Road objects of Norway's NVDB -> one row per object. The config names the properties to read: `properties: {name: number}`.

Columns of the view `raw`: object_id, valid_from, one text column per property, geom (EPSG:4326), length_m, placements (the
stretches of road links, from-to@link), road_names, and the facts of the road. An object can lie on roads of several classes: category
is the one with the most length, the other facts come from the longest piece in it, and by_category has the metres of each."""
from . import checked
from .checked import lit

PIECE = """struct("veglenkesekvensid" bigint, startposisjon double, lengde double, retning varchar,
    "kjørefelt" varchar[], feltoversikt varchar[], "typeVeg" varchar, kommune int, fylke int, geometri struct(wkt varchar),
    vegsystemreferanse struct(vegsystem struct(vegkategori varchar, fase varchar, nummer bigint),
        strekning struct("adskilte_løp" varchar, trafikantgruppe varchar), kortform varchar))"""
OBJECT = f"""struct(id bigint, metadata struct(startdato varchar), egenskaper struct(id bigint, verdi json)[],
    lokasjon struct(stedfestinger struct(kortform varchar)[], adresser struct(navn varchar)[]), vegsegmenter {PIECE}[])"""
# 'odd' or 'even' if all lanes of a list are, else null. A lane is a number that letters may follow, as in 1V1.
SIDE = """case when len({0}) > 0 then case when list_bool_and(list_transform({0}, lambda x: regexp_extract(x, '^[0-9]+')::int % 2 = 1)) then 'odd'
    when list_bool_and(list_transform({0}, lambda x: regexp_extract(x, '^[0-9]+')::int % 2 = 0)) then 'even' end end"""


def prepare(con, cfg, area, folder):
    properties = {checked.name(name, f"{cfg.get('id')}: a name under properties"): checked.number(n, f"{cfg.get('id')}: the number of the property {name}") for name, n in cfg["properties"].items()}
    con.execute(f"""create or replace temp table objects as select o.id, o.metadata.startdato valid_from,
            {', '.join(f"list_filter(o.egenskaper, lambda x: x.id = {n})[1].verdi->>'$' as {name}" for name, n in properties.items())},
            list_transform(o.lokasjon.stedfestinger, lambda x: x.kortform) placements,
            list_sort(list_distinct(list_transform(o.lokasjon.adresser, lambda x: x.navn))) road_names, o.vegsegmenter pieces
        from (select unnest(objekter) o from read_json('{folder}/[a-z]*.json.gz', columns={{objekter: '{OBJECT}[]'}}, maximum_object_size=100000000))""")
    # The API draws a piece along its road link where `retning` is MED and against it where it is MOT. Lane numbers belong to the
    # link: odd lanes run along it, even ones against it (checked on 1,023 pieces of divided roads: the other carriageway is on the
    # left of 94%). An object for one side only, or on one-way roads only, is turned to run with its traffic: one_side is then true.
    con.execute(f"""create or replace temp table pieces as select *, coalesce({SIDE.format('only_lanes')}, one_way) side from (
        select *, {SIDE.format('all_lanes')} one_way from (
        select id, p.lengde m, p.startposisjon place, p."veglenkesekvensid" link, p."typeVeg" way, p.kommune municipality, p.fylke county,
            coalesce(p.vegsystemreferanse.vegsystem.vegkategori, 'none') category, p.vegsystemreferanse.vegsystem.fase phase,
            p.vegsystemreferanse.vegsystem.nummer number, p.vegsystemreferanse.kortform reference,
            p.vegsystemreferanse.strekning."adskilte_løp" carriageway, p.vegsystemreferanse.strekning.trafikantgruppe users,
            p.retning = 'MOT' against, coalesce(p."kjørefelt", []) only_lanes, coalesce(p.feltoversikt, []) all_lanes,
            ST_Force2D(ST_GeomFromText(replace(p.geometri.wkt, ' NaN', ' 0'))) line
        from (select id, unnest(pieces) p from objects)))""")
    con.execute(f"""create or replace temp view raw as
        select {lit(area)} as area, objects.id object_id, objects.* exclude (id, pieces), whole.* exclude (id), by_category, unnest(facts) from objects
        left join (select id, sum(m order by m) length_m, bool_and(one_side) one_side, ST_Transform(ST_LineMerge(ST_Collect(list(
                case when one_side and (side = 'odd') = against then ST_Reverse(line) else line end order by link, place, m)),
                true), 'EPSG:25833', 'EPSG:4326') geom
            from (select *, bool_and(side is not null) over (partition by id) one_side from pieces) group by id) whole on whole.id = objects.id
        left join (select id, arg_max(f, (m, f.category)) facts, case when count(*) > 1 then to_json(map_from_entries(list((f.category, round(m)) order by f.category))) end by_category
            from (select id, sum(m order by m) m, arg_max(struct_pack(category := category, way := way, phase := phase, number := number, reference := reference,
                    carriageway := carriageway, users := users, municipality := municipality, county := county, one_way := one_way,
                    lanes_both_ways := one_way is null and len(all_lanes) > 0), (m, reference, link, place)) f
                from pieces group by id, category) group by id) main on main.id = objects.id""")
