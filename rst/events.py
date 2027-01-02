"""Converter for a road network with event tables: attributes that hold between two measures (metres) along an element.

The config's `read` gives one row per speed limit, with `event_id`, `element`, `lo` and `hi`. Each entry of `events`
adds a column with the values found on that stretch:
  keep: longest  the value on most of it (default); where it varies, <name>_parts lists [from, to, value] in measures
  keep: all      every value, for things that can overlap, such as route numbers
  keep: parts    [from, to, value] for things that cover only a piece, such as bridges
"""
from . import checked
from .convert import place

JOIN = """select k, v, lo, hi, hi - lo m from (select b.event_id k, v, greatest(b.lo, e.lo) lo, least(b.hi, e.hi) hi,
    e.hi - e.lo whole from base b join event e using (element)) where hi - lo > least(0.5, 0.5 * whole)"""
PARTS = "list(json_array(round(lo, 1), round(hi, 1), v) order by lo, hi, v::varchar)"
KEEP = {
    "longest": f"""select k, arg_max(v, (m, v::varchar)) as "{{0}}", case when count(*) > 1 then min(parts) end as "{{0}}_parts"
        from (select k, v, sum(m order by m) m from o group by all) join (select k, {PARTS} parts from o group by k) using (k) group by k""",
    "all": """select k, list(v order by m desc, v::varchar) as "{0}" from (select k, v, sum(m order by m) m from o group by all) group by k""",
    "parts": f"""select k, {PARTS} as "{{0}}" from o group by k"""}


def prepare(con, cfg, area, folder):
    con.execute("create or replace temp table base as select * from raw")
    names = []
    for name, e in cfg["events"].items():
        checked.name(name, f"{cfg.get('id')}: a name under events")
        checked.one_of(e.get("keep", "longest"), KEEP, f"{cfg.get('id')}, event {name}: keep")
        con.execute(f"""create or replace temp table event as select {e['element']}::varchar element, least(f, t) lo,
            greatest(f, t) hi, v from (select *, ({e['from']})::double f, ({e['to']})::double t, {e['value']} v
            from ({place(e['read'], cfg, area, folder)}) where {e.get('where', 'true')}) where v is not null""")
        con.execute(f"create or replace temp table event_{name} as with o as ({JOIN}) {KEEP[e.get('keep', 'longest')].format(name)}")
        names.append(name)
    joins = " ".join(f"left join event_{n} on event_{n}.k = base.event_id" for n in names)
    con.execute(f"create or replace temp table with_events as select base.*, "
                f"{', '.join(f'event_{n}.* exclude k' for n in names)} from base {joins}")
    con.execute("create or replace temp view raw as select * from with_events")
    for t in ("base", "event", *(f"event_{n}" for n in names)):
        con.execute(f"drop table {t}")
