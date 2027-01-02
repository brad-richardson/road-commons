"""Signs C21 (weight), C23 (no goods vehicles), C25 (length), C27 (width) and C29 (height) of the Flemish register -> the view `raw`, a row per sign.

`said` is the free text of the sign as stored; where that is empty, the text behind the code ("C29-2m60"). A comma stands between the lines on the sign, or for a decimal comma. It is read as a number only if it is one:
"3,80", "5,3,T", "3m80", "3t5" and "2,t,5" (the same, line by line), with "+" or "max" before it; "t,3,5" and "12m,400m" are not.

Additional plates are signs of their own on the same view (a view: what hangs on one post and faces one way): types I to VII (G...), M... for cyclists, and XX... with a free text. The register does not say to which sign a plate
belongs; `signs_on_post` counts the others it could belong to. What a plate says is judged by its words, as its type is not always right. A UUID that comes twice, on two views, gets the view's number behind it."""
from .convert import lit

CODE = "regexp_extract(trim(bordcode), '^(C21|C23|C25|C27|C29)([-_ ].*)?$', 1)"
OUT = "uitgen?z|uitg\\.|behalve|behoudens|excepte|\\bm\\.?u\\.?v|plaatselijk"  # who may pass
TIMES = "[0-9] ?(u|h|uur)\\b|[0-9][uh][0-9]{2}|(maan|dins|woens|donder|vrij|zater|zon|school)dag|\\bma\\b.*\\bvr"
MASS = "\\+ ?,?[0-9]|\\+,?t|[0-9][., ]*(t|ton)\\b|[0-9]t[0-9]|\\b(t|ton),[0-9]|\\bmax\\b.*[0-9]|[0-9]m[0-9]"
FAR = "^(op |stop |brug op )?([0-9][0-9., ]*,?(m|km|meter)\\b|k?m,[0-9])"  # "200m", "m,200", "OP 600m"


def number(said):
    """SQL for the number in the text of a sign, or null where it could be read in more than one way."""
    t = f"regexp_replace(regexp_replace(lower(replace({said}, ' ', '')), '^(sy-)?(c2[1579],?)?', ''), '^(max\\.?,?)?\\+?', '')"
    whole, split = f"regexp_extract({t}, '^([0-9]+)([.,]+([0-9]+))?,?(m|t|ton)?\\.?$', ['a', 'b', 'c'])", f"regexp_extract({t}, '^([0-9]+)(,?)[mt],?([0-9]+)$', ['a', 'b', 'c'])"
    return f"""case when {whole}.a <> '' then concat({whole}.a, '.', coalesce(nullif({whole}.c, ''), '0'))::double when {split}.a <> '' then concat({split}.a, '.', {split}.c)::double end"""


def prepare(con, cfg, area, folder):
    pages = lambda name: f"read_csv('{folder}/{name}.[0-9]*.csv.gz', header = true, all_varchar = true, quote = '\"', escape = '\"')"
    day = lambda c: f"nullif(try_strptime({c}, '%d/%m/%Y')::date, date '1950-01-01')"  # 1950 stands for unknown
    con.execute(f"create or replace temp table signs_ as select *, {CODE} as code, coalesce(nullif(trim(parameters), ''), nullif(regexp_extract(trim(bordcode), '^C2[13579][-_ ](.*)$', 1), '')) as said from {pages('signs')}")
    con.execute("create or replace temp table limits_ as select * from signs_ where code <> ''")
    con.execute(f"""create or replace temp table near_ as select id_aanzicht, UUID, trim(bordcode) as bordcode, coalesce(trim(regexp_replace(parameters, '^(Vrije ingave|Tekst),', '')), '') as text from signs_ semi join limits_ using (id_aanzicht)
        union all select id_aanzicht, UUID, trim(bordcode), coalesce(trim(parameters), '') from {pages('signs_rest')} semi join limits_ using (id_aanzicht)""")
    is_ = lambda pattern, col="text": f"regexp_matches({col}, {lit(pattern)}, 'i')"
    con.execute(f"""create or replace temp table plates_ as select *, {is_(OUT)} as lets_through, {is_(FAR)} and bordcode not like 'GII%' as distance,
        not distance and (({is_('^GVIIa', 'bordcode')} and {is_('[0-9]')}) or {is_(MASS)}) as mass, {is_(TIMES)} as times, {is_('(^|links|rechts|naar )(links|rechts|linksaf|rechtsaf)$')} as arrow, text = '' and {is_('^G(I|II|III|IV|V|VI|VII)([ab]|$)', 'bordcode')} or {is_('unreadable|onleesbaar')} as unread
        from near_ where regexp_matches(bordcode, '^(G|M[0-9]|XX)')""")
    con.execute("""create or replace temp table beside_ as select id_aanzicht, string_agg(concat_ws(' ', bordcode, nullif(text, '')), '; ' order by bordcode, UUID) as others,
        string_agg(text, '; ' order by UUID) filter (lets_through) as exceptions, string_agg(text, '; ' order by UUID) filter (times and not lets_through) as conditions,
        bool_or(mass) as mass, bool_or(distance) as distance, bool_or(arrow) as arrow, bool_or(unread) as unread from plates_ group by 1""")
    con.execute("create or replace temp table main_ as select id_aanzicht, count(*) as signs_on_post from near_ where regexp_matches(bordcode, '^Z?[A-F][0-9]') group by 1")
    con.execute(f"""create or replace temp view raw as select {lit(area)} as area, s.* exclude (code), s.code, v.* exclude (id_aanzicht, FID), split_part(s.FID, '.', 3) as feature, others, exceptions, conditions, coalesce(distance, false) as distance, coalesce(arrow, false) as arrow, coalesce(mass, false) as number_on_plate,
        coalesce(unread, false) as plate_not_read, coalesce(signs_on_post, 1) as signs_on_post, s.UUID || case when count(*) over (partition by s.UUID) > 1 then ':' || s.id_aanzicht else '' end as record_id, {number('said')} as number_read,
        ((datum_laatste_controle_op_terrein::timestamptz) at time zone 'Europe/Brussels')::date as checked_on, {day('wijzigingsdatum')} as changed_on, {day('datum_plaatsing')} as put_up_on, coalesce(checked_on, changed_on) as seen_on
        from limits_ s join {pages('views')} v using (id_aanzicht) left join beside_ using (id_aanzicht) left join main_ using (id_aanzicht) where v.status = 'ACTUEEL'""")
