"""Finds volumes that were most likely given to a group of roads, not counted on each. For the two HPMS years, `converter: rst.grouped`.

HPMS does not say how a volume was made; this is inferred from the values and the year of the count. So it is a finding of ours: the rows get the flag `given_to_group`, and their `basis` stays `unknown` (DECISIONS.md, 1). It adds the column `grouped` to the rows of a state. A volume is grouped if
  1. it stands on many roads of its class: on 10 routes and 5% of the km of the class in a county, or on 100 routes and 8% in the state; and it stands out, with 5 times the km of
     the third most common value near it. Without that, small counts rounded to 5 or 10 would be taken for a group's, as on Iowa's local roads; or
  2. it stands on 10 routes of its class in the county, and at least half of the km of that class and count year in the state are grouped by 1.
The other side of divided roads and unbuilt roads have no say, but get the answer of their value, class and year.

What speaks for it, 2026-12-22: the grouped volumes of a state have one year of count, and where rows have other years, 0 to 4% of their km are grouped (West Virginia 10%; South
Carolina has them in many years). Iowa's own file tells estimates from counts, 9% of the local km are estimated: this finds 1%, its largest group, and none of the counts' years. Of 1,721 sites on
Montana's small roads where the state has counted, 7 lie on a grouped row. Without the peak in 1, 115,000 km of Iowa's counts would go; with all other rows of the class and year in 2, 476 of those sites.
Tried with 3 or 10 for the peak, 5 or 20 routes: 347,000 to 371,000 km in 2025, here 360,000."""

ROUTES, SHARE = 10, 0.05  # in a county
STATE_ROUTES, STATE_SHARE = 100, 0.08
PEAK, NEAR = 5, 30  # near: from half to double of the value, and at least 30 vehicles to each side
MOST = 0.5  # of a class and count year


def standing_out(table, place):
    """The values of a table with km that have PEAK times the km of the third most common value near them in the same place."""
    same = " and ".join(f"b.{c} is not distinct from a.{c}" for c in place)
    return f"""select {', '.join('a.' + c for c in place)}, a.v from {table} a left join {table} b on {same} and b.v <> a.v
        and b.v between least(a.v / 2, a.v - {NEAR}) and greatest(a.v * 2, a.v + {NEAR}) where a.common
        group by {', '.join('a.' + c for c in place)}, a.v having min(a.km) >= {PEAK} * coalesce(list_reverse_sort(list(b.km) filter (b.v is not null))[3], 0)"""


def prepare(con, cfg, area, pages):
    con.execute("drop view if exists as_published; alter view raw rename to as_published")
    con.execute("""create or replace temp table volumes as select county_id, f_system, route_id, aadt::double as v, year(try_cast(aadt_d as timestamp)) as counted, sum(sectionlength::decimal(28, 9)) as mi  -- exact, so that the order of the rows cannot tip a share
        from as_published where aadt::double > 0 and coalesce(facility_type, '') not in ('6', '7') group by all""")
    con.execute(f"""create or replace temp table by_county as select county_id, f_system, v, sum(mi)::double as km, count(distinct route_id) >= {ROUTES} as many, many and
        sum(mi)::double >= {SHARE} * (sum(sum(mi)) over (partition by county_id, f_system))::double as common from volumes group by county_id, f_system, v""")
    con.execute(f"""create or replace temp table by_state as select f_system, v, sum(mi)::double as km, count(distinct route_id) >= {STATE_ROUTES} and
        sum(mi)::double >= {STATE_SHARE} * (sum(sum(mi)) over (partition by f_system))::double as common from volumes group by f_system, v""")
    con.execute(f"create or replace temp table repeated as {standing_out('by_county', ['county_id', 'f_system'])}")
    con.execute(f"create or replace temp table repeated_wide as {standing_out('by_state', ['f_system'])}")
    joins = """left join repeated r on r.county_id is not distinct from p.county_id and r.f_system is not distinct from p.f_system and r.v = p.{v}
        left join repeated_wide w on w.f_system is not distinct from p.f_system and w.v = p.{v}"""
    con.execute(f"""create or replace temp table mostly as select p.f_system, p.counted from volumes p {joins.format(v='v')}
        group by all having coalesce(sum(mi) filter (r.v is not null or w.v is not null), 0)::double >= {MOST} * sum(mi)::double""")
    con.execute(f"""create or replace temp view raw as select p.*, r.v is not null or w.v is not null or (m.found is not null and n.v is not null) as grouped
        from as_published p {joins.format(v='aadt::double')}
        left join (from by_county where many) n on n.county_id is not distinct from p.county_id and n.f_system is not distinct from p.f_system and n.v = p.aadt::double
        left join (select *, true as found from mostly) m on m.f_system is not distinct from p.f_system and m.counted is not distinct from year(try_cast(p.aadt_d as timestamp))""")
