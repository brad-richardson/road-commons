"""Heights (object type 591) and sign plates (type 96) of Norway's NVDB -> the view `raw`, one row per number that is published. Which of the two it is, the config's layers say.

Heights: an object can have the height on the sign (5277), the height worked out from measurements ("smallest measured height less the safety margin, rounded down to the
nearest decimetre", 10247) and up to three smallest measured ones: right edge, a 3 m strip in the middle, left edge (3868, 3869, 3870). Each is a row, with `what` saying which; an object without any is one row, `nothing`.

Signs: a row per plate. `others` has the plates of the 800 series (additional plates) on the same post that face the same way, each with its number and text. `exceptions` and `conditions` are the texts of those
that let somebody through, and of those that say for what the sign holds. Whether such a plate belongs to this
sign or to another one on the post is not recorded; `signs_on_post` counts the signs they could belong to."""
from . import nvdb
from .convert import lit

HEIGHTS = {"signed": 5277, "computed": 10247, "right_edge": 3868, "middle": 3869, "left_edge": 3870}
# The text of a plate is written "in a fixed system": @ and $ mark lines and symbols. A text is read as a number if it has one number and otherwise nothing but these words.
WORDS = "høyde|høgde|hoyde|maks|max|meter|metre|tonn|m|t|h"
PROPERTIES = "struct(id bigint, verdi json)[]"
SIGN = f"""struct(id bigint, metadata struct(startdato varchar), egenskaper {PROPERTIES}, relasjoner struct(foreldre struct(type struct(id bigint), vegobjekter bigint[])[], barn struct(type struct(id bigint), vegobjekter bigint[])[]),
    lokasjon struct(kommuner int[], adresser struct(navn varchar)[], stedfestinger struct(kortform varchar, sideposisjon varchar)[], geometri struct(wkt varchar)),
    vegsegmenter struct("typeVeg" varchar, feltoversikt varchar[], vegsystemreferanse struct(vegsystem struct(vegkategori varchar, fase varchar, nummer bigint), kortform varchar))[])"""


def prop(i):
    return f"(list_filter(o.egenskaper, lambda x: x.id = {i})[1].verdi->>'$')"


def pages(folder, layer, shape):
    return f"(select unnest(objekter) o from read_json('{folder}/{layer}.[0-9]*.json.gz', columns={{objekter: '{shape}[]'}}, maximum_object_size=200000000))"


def prepare(con, cfg, area, folder):
    heights(con, cfg, area, folder) if "heights" in cfg["fetch"]["layers"] else signs(con, area, folder)


def heights(con, cfg, area, folder):
    nvdb.prepare(con, cfg | {"properties": HEIGHTS | cfg["properties"]}, area, folder)
    con.execute("create or replace temp table objects_ as select * from raw")
    parts = [f"select '{what}' what, {what}::varchar said, * from objects_ where {what} is not null" for what in HEIGHTS]
    nothing = " and ".join(f"{w} is null" for w in HEIGHTS)
    con.execute(f"create or replace temp view raw as {' union all '.join(parts)} union all select 'nothing', null, * from objects_ where {nothing}")


def signs(con, area, folder):
    con.execute(f"""create or replace temp table posts as select o.id post, unnest(flatten(list_transform(list_filter(o.relasjoner.barn, lambda r: r.type.id = 96), lambda r: r.vegobjekter))) plate from {pages(folder, 'posts', SIGN)}""")
    con.execute(f"""create or replace temp table plates as select o.id plate, post, {prop(5530)} number, {prop(1910)} said, coalesce({prop(1894)}, '') face, {prop(5128)}::int place from {pages(folder, 'plates', SIGN)} left join posts on plate = o.id""")
    con.execute("""create or replace temp table beside as select post, face, string_agg(concat_ws(' ', number, nullif(trim(said), '')), '; ' order by place, plate) filter (number like '8%' or number like 'U8%') others,
        count(*) filter (coalesce(number, '') not similar to '(8|U8|9).*') signs_on_post,
        string_agg(coalesce(nullif(trim(said), ''), number), '; ' order by place, plate) filter (number similar to '(8|U8).*' and regexp_matches(concat_ws(' ', number, said), $$gjelder ikke|gjeld ikkje|tillat|tillet|unnt|sentrisk|løyve$$, 'i')) not_for,
        string_agg(coalesce(nullif(trim(said), ''), number), '; ' order by place, plate) filter (number like '806%' or (number similar to '8.*' and regexp_matches(concat_ws(' ', number, said), 'gjelder|gjeld ', 'i')
            and not regexp_matches(concat_ws(' ', number, said), $$gjelder ikke|gjeld ikkje|tillat|tillet|unnt|sentrisk|løyve$$, 'i'))) only_when from plates where post is not null group by 1, 2""")
    con.execute(f"""create or replace temp table signs as select o.id object_id, o.metadata.startdato valid_from, {prop(5530)} number, {prop(1910)} said, {prop(1894)} face, {prop(1897)} face_compass, {prop(2108)} put_up_on, {prop(2107)} replaced_on,
        {prop(1890)} decision, {prop(11826)} owner, {prop(11536)} remark, {prop(13113)} shown_when, list_filter(o.relasjoner.foreldre, lambda r: r.type.id = 95)[1].vegobjekter[1] post,
        o.lokasjon.kommuner[1] municipality, o.lokasjon.adresser[1].navn road_name, o.lokasjon.stedfestinger[1].kortform placement, o.lokasjon.stedfestinger[1].sideposisjon side,
        o.vegsegmenter[1].vegsystemreferanse.vegsystem.vegkategori category, o.vegsegmenter[1].vegsystemreferanse.vegsystem.fase phase, o.vegsegmenter[1].vegsystemreferanse.vegsystem.nummer road_number,
        o.vegsegmenter[1].vegsystemreferanse.kortform reference, o.vegsegmenter[1]."typeVeg" way, len(o.vegsegmenter[1].feltoversikt) lanes,
        ST_Transform(ST_Force2D(ST_GeomFromText(replace(o.lokasjon.geometri.wkt, ' NaN', ' 0'))), 'EPSG:25833', 'EPSG:4326') geom from {pages(folder, 'signs', SIGN)}""")
    own = "regexp_replace(translate(lower(said), '@$', '  '), '^ *' || replace(split_part(number, ' ', 1), '.', '\\.') || ' ', ' ')"  # some texts begin with the sign's own number, @320@6t@
    con.execute(f"""create or replace temp view raw as select {lit(area)} area, s.* exclude post, s.post, others, concat_ws('; ', case when regexp_matches(said, 'gjelder ikke|gjeld ikkje|tillat |unnt', 'i') then said end, not_for) exceptions_, concat_ws('; ', case when regexp_matches(said, 'gjennomkj', 'i') then said end, only_when) conditions_,
        nullif(exceptions_, '') exceptions, nullif(conditions_, '') conditions, coalesce(signs_on_post, 1) signs_on_post, s.post is not null and k.post is null post_ended,
        case when regexp_matches(regexp_replace({own}, '[0-9]+([.,][0-9]+)?', '#'), '^[^#]*#[^#0-9]*$') and trim(regexp_replace(regexp_replace({own}, '[0-9]+([.,][0-9]+)?', ' '), '\\b({WORDS})\\b|[ .:=]', '', 'g')) = ''
            then replace(regexp_extract({own}, '[0-9]+([.,][0-9]+)?'), ',', '.')::double end as number_read
        from signs s left join beside b on b.post = s.post and b.face = coalesce(s.face, '') left join (select distinct post from posts) k on k.post = s.post""")
