"""One reading of the tables in which countries report their major roads for the noise directive (2002/49/EC, DF1_5: roads with more than 3 million vehicles a year). `converter: rst.noise_report`.

The table is the same everywhere, but its columns are spelled differently in each round and country (annualTrafficFlow, ANNUALTRAFFICFLOW, ANUALTFLOW, annualTraf). `read` in the config gives the
publisher's columns as they are, or all of them in one JSON column `properties` (pages of an ArcGIS service), and the road as `line`. This adds to the view `raw`:
  report_id, national_code, local_name, european_code    text; the format's marks for "no value" become null
  reported_length_m                                      the length in the report
  vehicles_per_year                                      the flow, a number for the YEAR: the config divides by 365
  at_threshold                                           the flow is the 3 (or 6) million from which a road has to be reported, or at most 300 more, on two rows or more: "above the threshold", no volume
A table without one of the first or the flow, or with two columns that could be it, stops with an error. How the flows were made is in no column of the format: that is for the config to say."""
import re

NAMES = {"report_id": ("roadididentifier", "unroadid"), "national_code": ("roadnationalcode", "nroadid"), "local_name": ("roadnamelocalname", "nroadname"), "european_code": ("euroadid",),
         "reported_length_m": ("roadlength", "length"), "vehicles_per_year": ("annualtrafficflow", "anualtrafficflow", "anualtflow", "annualtraf", "antrafflow")}
NEEDED, NUMBERS = ("report_id", "vehicles_per_year"), ("reported_length_m", "vehicles_per_year")
NOTHING = ("", "-", "- *", "-1", "-2")  # -1: does not apply, -2: not known
THRESHOLDS, ABOVE, ROWS = (3_000_000, 6_000_000), 300, 2


def columns_of(names):
    """{ours: the publisher's column} for the columns of a table."""
    found = {}
    for ours, spellings in NAMES.items():
        there = [n for n in names if re.sub(r"[^a-z0-9]", "", n.lower()) in spellings]
        if len(there) > 1 or not there and ours in NEEDED:
            raise ValueError(f"{ours}: {'more than one column could be it: ' + ', '.join(there) if there else 'no column of the table is it, these are there: ' + ', '.join(names)}")
        if there:
            found[ours] = there[0]
    return found


def prepare(con, cfg, area, pages):
    con.execute("drop view if exists as_reported; alter view raw rename to as_reported")
    names = [r[0] for r in con.execute("describe as_reported").fetchall()]
    packed = "properties" in names
    if packed:
        names = [r[0] for r in con.execute("select distinct unnest(json_keys(properties)) as k from as_reported order by k").fetchall()]
    found = columns_of(names)

    def text(name):
        value = "(properties->>'" + name.replace("'", "''") + "')" if packed else '("' + name.replace('"', '""') + '"::varchar)'
        return f"case when trim({value}) not in {NOTHING} then trim({value}) end"
    made = [f"{f'({text(found[n])})::double' if n in NUMBERS else text(found[n])} as {n}" if n in found else f"null::{'double' if n in NUMBERS else 'varchar'} as {n}" for n in NAMES]
    near = " or ".join(f"vehicles_per_year between {t} and {t + ABOVE}" for t in THRESHOLDS)
    con.execute(f"""create or replace temp view raw as select *, coalesce(({near}) and count(*) over (partition by vehicles_per_year) >= {ROWS}, false) as at_threshold
        from (select * {'exclude (properties)' if packed else ''}, {', '.join(made)} from as_reported)""")
