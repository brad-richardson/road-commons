"""Yield and stop plates (object type 96) and signal systems (type 89) of Norway's NVDB -> the view `raw`, a row per plate and per system.

`others` has the additional plates on the same post that face the same way. Whether such a plate belongs to this sign or to another one on the post is not recorded, and other signs were not asked for.
`exceptions` and `conditions` are those plates that let somebody through, and those that say when or for whom the sign holds."""
from .convert import lit
from .nvdb_limits import SIGN, pages, prop

LETS_OFF = "gjelder ikke|gjeld ikkje|tillat|tillet|unnt|løyve"
POST = "list_filter(o.relasjoner.foreldre, lambda r: r.type.id = 95)[1].vegobjekter[1]"
SHARED = f"""o.id object_id, o.metadata.startdato valid_from, o.lokasjon.kommuner[1] municipality, o.lokasjon.adresser[1].navn road_name, o.lokasjon.stedfestinger[1].kortform placement, o.lokasjon.stedfestinger[1].sideposisjon side,
    o.vegsegmenter[1].vegsystemreferanse.vegsystem.vegkategori category, o.vegsegmenter[1].vegsystemreferanse.vegsystem.fase phase, o.vegsegmenter[1].vegsystemreferanse.vegsystem.nummer road_number,
    o.vegsegmenter[1].vegsystemreferanse.kortform reference, o.vegsegmenter[1]."typeVeg" way, len(o.vegsegmenter[1].feltoversikt) lanes,
    ST_Transform(ST_Force2D(ST_GeomFromText(replace(o.lokasjon.geometri.wkt, ' NaN', ' 0'))), 'EPSG:25833', 'EPSG:4326') geom"""


def prepare(con, cfg, area, folder):
    con.execute(f"""create or replace temp table beside as select post, face, string_agg(concat_ws(' ', number, nullif(trim(said), '')), '; ' order by place, id) others,
        string_agg(coalesce(nullif(trim(said), ''), number), '; ' order by place, id) filter (off) exceptions, string_agg(coalesce(nullif(trim(said), ''), number), '; ' order by place, id) filter (not off and holds) conditions
        from (select *, regexp_matches(concat_ws(' ', number, said), '{LETS_OFF}', 'i') off, number similar to '(806|807).*' or regexp_matches(concat_ws(' ', number, said), 'gjelder|gjeld ', 'i') holds
        from (select o.id id, {POST} post, coalesce({prop(1894)}, '') face, {prop(5530)} number, {prop(1910)} said, {prop(5128)}::int place from {pages(folder, 'plates', SIGN)})) where post is not null group by 1, 2""")
    con.execute(f"""create or replace temp table controls_ as select {lit(area)} area, s.* exclude post, others, exceptions, conditions from (select {SHARED}, {prop(5530)} number, null::varchar as use, null::varchar as name, coalesce({prop(1894)}, '') face,
        {prop(1897)} face_compass, {prop(2108)} put_up_on, {prop(1890)} decision, {prop(11826)} owner, {POST} post from {pages(folder, 'signs', SIGN)}) s left join beside b using (post, face)
        union all by name select {lit(area)} area, {SHARED}, {prop(1273)} as use, {prop(7570)} as name, {prop(1889)} decision, {prop(7998)} owner from {pages(folder, 'signals', SIGN)}""")
    con.execute("create or replace temp view raw as select * from controls_")
