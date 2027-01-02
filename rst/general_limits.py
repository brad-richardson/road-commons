"""Which limits of the USA may be the general one: the value that a state's law gives such a road where nobody set another. No year of HPMS says which roads have an order or a sign.

uv run python -m rst.general_limits           checks that us_general_limits.csv is what this makes of defaults/speed_limits.csv
uv run python -m rst.general_limits --write   writes it

The table has a row for each state, value and kind of road, with the paragraph of the law, the address and the day it was read. Laws, words and addresses come from defaults/speed_limits.csv; what is
decided here is which roads of HPMS a rule can be about, in the facts that HPMS has. A rule is ruled out by a fact alone, never by a gap: where a file does not name the owner of a road, a county's rule can hold on it.
  classes   functional classes (f_system) the rule can be about
  owner     state: ruled out on roads of counties, towns and private owners, and where no owner is named by a county's or town's sign. local: ruled out on roads of the state and on roads with an Interstate, US or state sign
  place     outside, inside: of an urbanized area of 50,000 people, as some laws put it. Other kinds of town cannot be told in HPMS, so a rule for districts holds on any road of the classes 3 to 7
  divided, lanes, surface   as the law asks
  counties  where the rule holds in some counties only (New York City)
  from, until   for laws that changed since 2022, by the year of the row
Left out: limits for a time of the night, for some vehicles, for places that a file cannot show (a named road, a park, a school, Boston, Seattle, Minneapolis and Saint Paul), highest values that need a sign.
Puerto Rico is not in defaults/, so nothing is flagged there."""
import csv, functools, io, json, pathlib, sys

import yaml

from .checked import lit

# THE SWITCH for HPMS 2025 and 2024, whose limits are public already. One word; everything that depends on it reads it here. HPMS 2022 has the flag whatever it says.
#   off        no flag in their tables; tables, papers, COVERAGE.md and site as if this did not exist
#   beside     the flag stands in the tables, the figures stay, and one sentence says how many km of them have it
#   left_out   the flag stands in the tables, and these km count as filled in, not as real limits
# After a change: convert, stamp and describe both sources again, areas/coverage.py --write, website/snapshot.py (handback/general-flag.md has the commands).
LIVE = "beside"
MODES = ("off", "beside", "left_out")

HERE = pathlib.Path(__file__).resolve().parent
FILE, LAWS = HERE / "us_general_limits.csv", HERE.parent / "defaults" / "speed_limits.csv"
COLUMNS = ["state", "limit", "unit", "roads", "classes", "owner", "place", "divided", "lanes", "surface", "counties", "from", "until", "law", "section", "url", "read_on", "status"]
ALL, NO_INTERSTATE, NO_MOTORWAY, STREETS = "1 2 3 4 5 6 7", "2 3 4 5 6 7", "3 4 5 6 7", "3 4 5 6 7"
KINDS = {  # what a word of defaults/vocabulary.csv says in the facts of HPMS, where the state has no line of its own in OWN
    "general": {"classes": ALL}, "rural": {"classes": ALL}, "business_district": {"classes": STREETS}, "residence_district": {"classes": STREETS}, "built_up": {"classes": STREETS}, "built_up_other": {"classes": STREETS},
    "built_up_divided": {"classes": NO_INTERSTATE, "divided": "yes"}, "undivided_any": {"classes": NO_MOTORWAY, "divided": "no", "lanes": "2"}, "divided_any": {"classes": NO_INTERSTATE, "divided": "yes"},
    "multilane_any": {"classes": NO_INTERSTATE, "lanes": "4"}, "rural_divided": {"classes": NO_INTERSTATE, "divided": "yes"}, "rural_undivided": {"classes": NO_MOTORWAY, "divided": "no"},
    "motorway": {"classes": "1 2"}, "motorway_rural": {"classes": "1 2", "place": "outside"}, "motorway_urban": {"classes": "1 2", "place": "inside"}, "expressway": {"classes": "2 3", "divided": "yes"},
    "state_highway": {"classes": NO_INTERSTATE, "owner": "state"}, "county_road": {"classes": NO_MOTORWAY, "owner": "local"}, "unpaved": {"classes": "5 6 7", "surface": "unpaved"}}
INTERSTATE, FREEWAY, OUT = {"classes": "1"}, {"classes": "2"}, None
ELSE = {"classes": NO_INTERSTATE}  # a fallback beside a number for Interstates alone
OWN = {  # (state, word, limit): what differs there, or OUT with the reason beside it
    ("US-AL", "general", "55"): ELSE | {"owner": "state"}, ("US-AL", "motorway", "70"): INTERSTATE,
    ("US-AZ", "motorway_rural", "65"): INTERSTATE,
    ("US-CA", "undivided_any", "55"): {"classes": NO_INTERSTATE},
    ("US-CO", "general", "75"): OUT,  # the highest value, and no default: the section has a number for each kind of road
    ("US-CO", "general", "55"): ELSE, ("US-CO", "other", "40"): {"classes": NO_MOTORWAY},  # open mountain highways; no file says which those are
    ("US-DE", "divided_any", "55"): {"classes": ALL}, ("US-DE", "multilane_any", "55"): {"classes": ALL},  # the law has no number for motorways
    ("US-HI", "general", "25"): OUT, ("US-HI", "other", "10"): OUT,  # small boat harbors
    ("US-IA", "motorway", "70"): INTERSTATE, ("US-IA", "motorway", "65"): FREEWAY, ("US-IA", "general", "60"): ELSE, ("US-IA", "other", "45"): OUT, ("US-IA", "other", "15"): OUT,  # roads of institutions; dead ends
    ("US-ID", "motorway", "75"): INTERSTATE, ("US-ID", "general", "55"): {"classes": NO_MOTORWAY, "owner": "local"},
    ("US-IL", "motorway", "70"): INTERSTATE, ("US-IL", "rural", "55"): ELSE, ("US-IL", "rural_divided", "65"): {"classes": "2 3"},
    ("US-IN", "motorway_rural", "70"): INTERSTATE, ("US-IN", "motorway", "65"): FREEWAY, ("US-IN", "general", "55"): ELSE, ("US-IN", "rural_divided", "60"): {"lanes": "4", "place": "outside"},
    ("US-KS", "general", "65"): {"owner": "state"},
    ("US-LA", "general", "55"): ELSE,
    ("US-MA", "rural_divided", "50"): {"classes": ALL}, ("US-MA", "rural", "40"): {"classes": NO_MOTORWAY, "divided": "no"},
    ("US-MD", "rural_divided", "55"): {"classes": ALL},
    ("US-MI", "state_highway", "55"): {"classes": ALL},
    ("US-MN", "general", "55"): ELSE, ("US-MN", "motorway", "65"): FREEWAY, ("US-MN", "motorway_rural", "70"): INTERSTATE, ("US-MN", "motorway_urban", "65"): INTERSTATE,
    ("US-MO", "rural", "60"): {"classes": NO_INTERSTATE, "owner": "state", "place": "outside"}, ("US-MO", "rural_divided", "65"): {"classes": "2 3", "place": "outside"}, ("US-MO", "undivided_any", "55"): {"owner": "state"},
    ("US-MS", "undivided_any", "55"): {"owner": "state"}, ("US-MS", "general", "65"): {"owner": "state"},
    ("US-MT", "motorway_rural", "80"): INTERSTATE, ("US-MT", "motorway_urban", "65"): INTERSTATE, ("US-MT", "general", "70"): ELSE,
    ("US-NC", "built_up", "35"): {"classes": NO_INTERSTATE},  # inside the limits of a town, whatever the road
    ("US-ND", "other", "20"): OUT, ("US-NJ", "other", "25"): OUT, ("US-OH", "other", "35"): OUT, ("US-VA", "other", "35"): OUT,  # a short view ahead; passing a horse; an island; rustic roads, which 35 in towns and on gravel has too
    ("US-ND", "undivided_any", "55"): {"owner": "local"}, ("US-ND", "motorway", "80"): INTERSTATE,
    ("US-NE", "divided_any", "65"): {"owner": "local", "lanes": "4"}, ("US-NE", "state_highway", "65"): {"classes": NO_MOTORWAY}, ("US-NE", "expressway", "70"): {"owner": "state"}, ("US-NE", "motorway", "70"): FREEWAY, ("US-NE", "motorway", "75"): INTERSTATE,
    ("US-NH", "general", "55"): {"classes": NO_INTERSTATE, "owner": "state"}, ("US-NH", "rural_undivided", "45"): {"classes": "5 6 7"},
    ("US-NM", "general", "75"): {"owner": "state"},
    ("US-OH", "rural", "55"): ELSE, ("US-OH", "rural_divided", "60"): {"place": "outside"}, ("US-OH", "expressway", "60"): {"place": "outside"}, ("US-OH", "expressway", "65"): {"place": "outside"},
    ("US-OH", "built_up_other", "35"): {"owner": "state"}, ("US-OH", "built_up_other", "50"): {"owner": "state"},
    ("US-OR", "general", "55"): ELSE, ("US-OR", "motorway", "65"): INTERSTATE,
    ("US-SD", "general", "65"): ELSE, ("US-SD", "motorway", "80"): INTERSTATE,
    ("US-TX", "state_highway", "70"): {"classes": ALL},  # numbered roads; Interstates have no number of their own
    ("US-WA", "state_highway", "60"): {"classes": ALL},
    ("US-WI", "general", "25"): OUT,  # roads in state parks and forests
    ("US-WY", "motorway", "75"): INTERSTATE, ("US-WY", "general", "65"): {"classes": NO_MOTORWAY, "owner": "local"}}
BEFORE = {  # laws that changed after the years that HPMS is about: (state, word, limit) -> the number before and its last day, both from the notes of the row in defaults/
    ("US-IA", "general", "60"): ("55", "2026-06-30"), ("US-IA", "county_road", "60"): ("55", "2026-06-30"), ("US-MO", "motorway_rural", "75"): ("70", "2026-08-27")}
COUNTIES = {("US-NY", "New York City"): "36005 36047 36061 36081 36085"}
PLACES = {"alley", "school_zone", "park", "work_zone", "playground_zone", "stopped_vehicle", "railway_crossing", "obstructed_junction", "beach", "narrow_road", "parking", "toll_booth", "living_street", "bridge", "curve_or_crest", "zone_30",
          "beach_road", "overtaking", "no_centerline"}  # what no file of HPMS shows


def rows():
    with open(LAWS, newline="", encoding="utf-8") as f:
        laws = [r for r in csv.DictReader(f) if r["country"] == "US" and r["applies"] == "without_sign" and r["vehicle"] in ("all", "car") and r["limit"] and r["conditions"] in ("any", "day")
                and not r["weight_over_t"] and not r["weight_to_t"] and r["situation"] not in PLACES]
    out, asked = [], set()
    for r in laws:
        key = (r["division"], r["situation"], r["limit"])
        counties = COUNTIES.get((r["division"], r["city"]), "")
        if r["city"] and not counties: continue
        asked.add(key)
        if key in OWN and OWN[key] is OUT: continue
        facts = (OWN[key] if r["situation"] not in KINDS else KINDS[r["situation"]] | OWN.get(key, {})) | {"counties": counties}
        row = {"state": r["division"], "limit": r["limit"], "unit": r["unit"], "roads": r["situation_law"], "law": r["statute"], "section": r["section"], "url": r["url"], "read_on": r["read_on"], "status": r["status"], **facts}
        since = r["in_force_since"] if r["in_force_since"] >= "2022" else ""
        out.append({c: row.get(c, "") for c in COLUMNS} | {"from": since})
        if key in BEFORE:
            out.append({c: row.get(c, "") for c in COLUMNS} | {"limit": BEFORE[key][0], "until": BEFORE[key][1]})
    if left := (set(OWN) | set(BEFORE)) - asked: raise SystemExit(f"no such law in {LAWS.name}: {sorted(left)}")
    return sorted(out, key=lambda r: (r["state"], int(r["limit"]), r["classes"]))


def text():
    w = csv.DictWriter(s := io.StringIO(), COLUMNS, lineterminator="\n")
    w.writeheader()
    w.writerows(rows())
    return s.getvalue()


# What rules a law out, in the columns of HPMS; a gap rules nothing out. Owners: 1 state highway agency, 21 other state agency, 31 state toll authority; 2 county, 3 town, 4 city, 12 local park, 25 other local agency, 26 private,
# 32 local toll authority. Signs: 2 Interstate, 3 US, 4 state; 6 county, 7 township, 8 municipal. Median: 1 none. Surface: 1 unpaved. Urban areas: 99999 rural, 99998 small.
OUT_BY = """coalesce(not list_contains(string_split(g.classes, ' '), r.f_system), false)
    or coalesce(g.owner = 'state' and (r.ownership in ('2', '3', '4', '12', '25', '26', '32') or r.ownership is null and r.route_signing in ('6', '7', '8')), false)
    or coalesce(g.owner = 'local' and (r.ownership in ('1', '21', '31') or r.route_signing in ('2', '3', '4')), false)
    or coalesce(g.place = 'outside' and try_cast(r.urban_id as double) between 1 and 99997, false) or coalesce(g.place = 'inside' and try_cast(r.urban_id as double) >= 99998, false)
    or coalesce(g.divided = 'yes' and r.median_type = '1', false) or coalesce(g.divided = 'no' and r.median_type::double between 2 and 7, false)
    or coalesce(g.lanes = '4' and try_cast(r.through_lanes as double) between 1 and 3, false) or coalesce(g.lanes = '2' and try_cast(r.through_lanes as double) > 3, false)
    or coalesce(g.surface = 'unpaved' and r.surface_type <> '1', false)
    or coalesce(g.counties is not null and not list_contains(string_split(g.counties, ' '), lpad(split_part(r.stateid, '.', 1), 2, '0') || lpad(split_part(r.county_id, '.', 1), 3, '0')), false)
    or coalesce(try_cast(r.year_record as int) < try_cast(g."from"[:4] as int), false) or coalesce(try_cast(r.year_record as int) > try_cast(g."until"[:4] as int), false)"""
FACTS = ("f_system", "ownership", "route_signing", "urban_id", "median_type", "through_lanes", "surface_type", "stateid", "county_id", "year_record", "speed_limit")


def general(area, row="r"):
    """SQL: does a row of HPMS as published, which needs all of FACTS (null where unknown), have a value that the law may have given it?"""
    return f"""exists (select 1 from read_csv('{str(FILE).replace("'", "''")}', all_varchar=true) g where g.state = {lit(area)} and g."limit"::double = try_cast({row}.speed_limit as double) and not ({OUT_BY.replace('r.', row + '.')}))"""


def live():
    """Whether the switch is on."""
    if LIVE not in MODES: raise ValueError(f"LIVE in {pathlib.Path(__file__).name} is {LIVE!r}, not one of {MODES}")
    return LIVE != "off"


@functools.cache
def counts(source):
    """Whether a limit of this source with the flag may_be_general_limit stays among the real ones. Only where the switch put the flag there (`general_flag` in the pipeline: HPMS 2025 and 2024), and unless it says left_out."""
    p = HERE.parent / "pipelines" / f"{source}.yaml"
    return LIVE != "left_out" and p.exists() and "general_flag" in yaml.safe_load(p.read_text())


def switched(cfg):
    """The config of a source as the switch has it. `general_flag: {facts_from: <source>}` in a config stands for a second converter and a flag on its limits; with the switch off nothing of it is left."""
    asked = cfg.pop("general_flag", None)
    if asked and live():
        before = cfg.get("converter") or []
        limits = cfg["tables"]["speed_limits"]
        cfg |= {"converter": [*([before] if isinstance(before, str) else before), "rst.general_limits"], "general_facts": asked["facts_from"],
                "tables": cfg["tables"] | {"speed_limits": limits | {"flags": (limits.get("flags") or {}) | {"may_be_general_limit": "may_be_general"}}}}
    return cfg


IN_FILES, ON_MAP = " of lines in the files", " of road"


def sentence(km, of=""):
    """The one sentence for the README of an edition, FIELDS.md and the site; empty with the switch off. km: a number, or the words of the page for it.
    of: what the km are, as the two figures differ: IN_FILES for the lines of the tables, ON_MAP for roads, each once."""
    if not live() or not km: return ""
    km = km if isinstance(km, str) else f"{round(km, -3 if km >= 1000 else 0):,.0f}"
    return f"Of the US limits, about {km} km{of} may be only the state's general rule for that kind of road; the data does not say which ones are posted."


def as_it_is(text):
    """The text of rst/README.md on the flag, with the switch on: then it is not HPMS 2022 alone that has it."""
    if not live(): return text
    for old, new in ((" (HPMS 2022, by state, value and kind of road)", " (HPMS, by state, value and kind of road)"), (" HPMS 2025 and 2024 have such values too, but not this flag.", "")):
        if old not in text: raise ValueError(f"not in the text on may_be_general_limit any more: {old!r}")
        text = text.replace(old, new)
    return text


REPLACED = ("US-ME", "US-WI")  # there HPMS 2024 takes the place of 2025, and areas/coverage.csv counts its km in the country's line for 2025


def effect():
    """{(source, state): (km with the flag among the real limits, km of these that another open source of ours has too)}, as measured by areas/general_limits_effect.py and under the source where areas/coverage.csv
    counts the km. HPMS 2024 only where it fills a gap or takes the place of 2025."""
    out = {}
    with open(HERE.parent / "areas/general_limits_effect.csv", newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            key = ("us_fhwa_hpms_2025" if r["state"] in REPLACED else r["source"], r["state"])
            km, elsewhere = out.get(key, (0, 0))
            out[key] = (km + int(r["km_general"]), elsewhere + int(r["km_known_elsewhere"]))
    return out


def facts_file(cfg, area, pages):
    """The downloaded pages of the source that has the other facts of these roads (owner, urban area, median, lanes, surface), or None where that source does not have the state."""
    from . import provenance
    other = provenance.config(HERE.parent / "pipelines" / f"{cfg['general_facts']}.yaml")
    if area not in other["areas"]: return None
    folder = pathlib.Path(pages[0]).parents[2] / other["id"] / area
    state = json.loads((folder / "state.json").read_text()) if (folder / "state.json").exists() else {}
    if not state.get("done"): raise SystemExit(f"{area}: {other['id']} is not fully fetched, and the flag may_be_general_limit needs it")
    return [str(folder / f"p{i:05}.csv.gz") for i in range(1, state["pages"] + 1)]


def prepare(con, cfg, area, pages):
    """For `converter: rst.general_limits`: adds the column `may_be_general` to the rows of a state. With `general_facts` in the config, what the rows lack is read from that source, by shapeid."""
    con.execute("drop view if exists before_general; alter view raw rename to before_general")  # a name of its own, because rst.grouped may have made this `raw` from its `as_published`
    have, rows = {c for c, *_ in con.execute("describe before_general").fetchall()}, "before_general p"
    where = {c: "p" for c in FACTS if c in have}
    if cfg.get("general_facts") and (files := facts_file(cfg, area, pages)):
        con.execute(f"create or replace temp table general_facts as select * from read_csv({files}, header=true, all_varchar=true, nullstr='', union_by_name=true)")
        more = [c for c, *_ in con.execute("describe general_facts").fetchall() if c in FACTS and c not in have]
        if twice := con.execute("select count(*) - count(distinct shapeid) from general_facts").fetchone()[0]: raise ValueError(f"{area}: {twice} rows of {cfg['general_facts']} repeat a shapeid")
        rows, where = "before_general p left join general_facts f on f.shapeid = p.shapeid", where | {c: "f" for c in more}
    facts = ", ".join(f"{where[c]}.{c}" if c in where else f"null::varchar as {c}" for c in FACTS)
    con.execute(f"""create or replace temp table general_kinds as select r.*, {general(area)} as may_be_general from (select distinct {facts} from {rows}) r""")
    con.execute(f"create or replace temp view raw as select p.*, g.may_be_general from {rows} left join general_kinds g on " + " and ".join(f"g.{c} is not distinct from {where[c]}.{c}" for c in FACTS if c in where))


if __name__ == "__main__":
    if "--write" in sys.argv: FILE.write_text(text(), encoding="utf-8")
    print(f"{FILE.name}: {len(rows())} rules of {len({r['state'] for r in rows()})} states" + ("" if FILE.exists() and FILE.read_text(encoding="utf-8") == text() else "; NOT CURRENT, run with --write"))
