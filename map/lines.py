"""Step 1 of the map: one light set of lines from every converted source that may be published.

uv run --no-project --with duckdb,pyyaml python map/lines.py          all sources
uv run --no-project --with duckdb,pyyaml python map/lines.py us_dc_ddot_roadway_block

Reads  $RST_DATA/out/<source>/{speed_limits,traffic}/*.parquet
Writes $RST_MAP/geometry/<theme>/<source>.parquet and $RST_MAP/geometry/sources.json (what is in, what is out and why)

A source is left out when COVERAGE.md does not count it as converted (its pipeline is marked PREPARED: it waits for a download by hand or a decision),
when it has a hold, is share-alike, has no source.json yet (its conversion is not finished), has no record or pipeline in this checkout (nobody has
checked it here), or has no lines.
"""
import datetime, functools, glob, json, os, pathlib, sys, time
import duckdb, yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "areas")]
import coverage
from rst import editions, general_limits, hpms_years, places, safely
from rst.overture_form import NOT_SET_HERE

DATA = places.folder("RST_OUT")
MAP = places.folder("RST_MAP")
QUIET = places.folder("RST_QUIET")
THEMES = {"limits": "speed_limits", "volumes": "traffic"}

# Kinds of a limit. 1 and 2 are real limits and get a colour, the others lie under them in grey, as COVERAGE.md counts them.
KINDS = {1: "posted", 2: "real, posted and legal default not told apart", 3: "legal default", 4: "modelled", 5: "suspected default",
         6: "doubtful"}
# Kinds of a volume: 1 counted, 2 not said, 3 estimated, 4 given to a group of roads (rst/grouped.py), which goes under the others in grey, as COVERAGE.md does not count it as official.
# Rows that would draw a road twice, or are no road for cars now.
SKIP = ["unbuilt", "ferry", "other_vehicles_only", "non_inventory_direction", "conditional_limit", "restricted"]
# Of the two HPMS releases each stretch is drawn from one year, limits and volumes alike, by the rule in rst/hpms_years.csv; the year that is wrong in a state is not drawn there at all.
# Rows flagged `source_error_likely` are doubtful (HPMS 2025 has some in California and North Carolina). In Puerto Rico the motorways are flagged, and nothing confirms the other roads.
DOUBTFUL = {"us_fhwa_hpms_2025": "US-PR.parquet"}
# "estimated" means the publisher worked the limit out. In Flanders that is from a sign with a number, so COVERAGE.md counts it as real.
FROM_SIGNS = {"be_vlg_afgeleide_snelheidsregimes"}

DOUBTED = [f for f, why in NOT_SET_HERE.items() if why == "doubtful"]  # flags with which a release leaves the limit out of `speed_limits` as probably wrong or old
KIND = """case when filename like '%/{bad}' or list_has_any(flags, """ + repr(DOUBTED) + """) then 6 when list_contains(flags, 'suspected_class_default') then 5 when basis = 'statutory_default' or list_has_any(flags, {general}) then 3
  when list_contains(flags, 'differs_from_hpms') then 6 when basis = 'estimated' then {est} when basis = 'posted' then 1 else 2 end"""


def kind(source):
    """SQL for the kind of a limit of this source. The one rule for what is a real limit (1 and 2), for this map, the coverage map and the comparison with OpenStreetMap."""
    general = ["general_limit_likely"] + ["may_be_general_limit"] * (not general_limits.counts(source))
    return KIND.format(est=2 if source in FROM_SIGNS else 4, bad=DOUBTFUL.get(source, "-"), general=general)


# upper bounds of the classes: 20, 30, 45 and 60 mph fall together with 30, 50, 70 and 90 km/h
LIMIT_CLASS = "case when speed_limit_kmh < 33 then 0 when speed_limit_kmh < 51 then 1 when speed_limit_kmh < 73 then 2 when speed_limit_kmh < 97 then 3 else 4 end"
VOLUME_CLASS = "case when aadt < 1000 then 0 when aadt < 5000 then 1 when aadt < 20000 then 2 when aadt < 50000 then 3 else 4 end"


def catalogue():
    return {r["id"]: r for p in ROOT.glob("sources/*.yaml") for r in yaml.safe_load(p.read_text()) or []}


cached_catalogue = functools.cache(catalogue)
BESIDE = set()  # records that are drawn too; strokes.py and osm_figures.py fill it. Without them no rows give way to a newer source


def waiting():
    """The pipelines marked PREPARED, for the count on the page."""
    return sorted(p.stem for p in (ROOT / "pipelines").glob("*.yaml") if not coverage.converted(p.stem))


def why_not(source, cat):
    """Reason to leave a source out, or None."""
    p = DATA / source / "source.json"
    if not p.exists(): return "conversion not finished: no source.json yet"
    if source not in cat and not (ROOT / "pipelines" / f"{source}.yaml").exists(): return "not in the catalogue of this checkout yet"
    if not coverage.converted(source): return "not converted: its pipeline is marked PREPARED, or it has none"
    for lic in (json.loads(p.read_text())["licence_block"], cat.get(source, {}).get("license") or {}):
        if lic.get("hold"): return "on hold: " + str(lic["hold"]).split(". ")[0][:200]
        r = lic.get("redistribute")
        if r == "share_alike": return "share-alike: may only go out as a separate dataset"
        if lic and r != "yes": return f"redistribution: {r}"


def files(source, table):
    return [f for f in glob.glob(str(DATA / source / table / "*.parquet")) if not os.path.basename(f).startswith(".")]


def hpms_rows(con, cat, table="speed_limits"):
    """Makes the table that says which row of the HPMS releases to draw (rst/hpms_years.csv), and gives its name. None if 2024 or 2025 is not on the map."""
    there = {y: s for y, s in hpms_years.SOURCES[table].items() if not why_not(s, cat) and files(s, table)}
    if not {"2024", "2025"} <= set(there): return None
    hpms_years.rows_to_use(con, [f for s in there.values() for f in files(s, table) if pathlib.Path(f).stem in hpms_years.states(table)], table)
    return f"hpms_use_{table}"


def give_way(source, table):
    """The rules of `superseded_by` by which this table gives way to a source that is drawn beside it."""
    rules = cached_catalogue().get(source, {}).get("superseded_by") or []
    return [r for r in (rules if isinstance(rules, list) else [rules]) if r["id"] in BESIDE and editions.rules({"superseded_by": r}, (r.get("areas") or [None])[0], table)]


def spared(source, table, r):
    """SQL for the rows that a rule leaves as they are: those outside its areas, those of `keep`, and those that rst/kept_rows/ lists for `keep_rows`."""
    out = [f"coalesce(({r['keep']}), false)"] if r.get("keep") else []
    if r.get("areas"): out.append(f"not coalesce(area in ({', '.join(repr(a) for a in r['areas'])}), false)")
    if r.get("keep_rows"):
        ids = f"select k.area, k.source_record_id from read_csv({str(ROOT / editions.KEPT / f'{source}.csv')!r}, header = true, all_varchar = true) k where k.instead = {r['id']!r} and k.\"table\" = {table!r}"
        out.append(f"coalesce((area, source_record_id::varchar) in ({ids}), false)")
    return f"({' or '.join(out) or 'false'})"


def gives_up(source):
    """{column of road_attributes: SQL for the rows that keep their value}, for rules that take only some attributes."""
    out = {}
    for r in give_way(source, "road_attributes"):
        for c in r.get("columns") or (): out.setdefault(c, []).append(spared(source, "road_attributes", r))
    return {c: " and ".join(sql) for c, sql in out.items()}


def stays(source, table):
    """SQL for the rows that a release has, by `leave_out` in rst/release_known.yaml, and by `superseded_by` where the newer source is beside this one: a row stays if every rule lets it."""
    rules = [k for k in yaml.safe_load((ROOT / "rst/release_known.yaml").read_text())["leave_out"] if (k["source"], k["theme"]) == (source, table)]
    out = "".join(f" and not coalesce(area = '{k['area']}' and ({k.get('rows') or 'true'}), false)" for k in rules)
    return out + "".join(f" and {spared(source, table, r)}" for r in give_way(source, table) if not r.get("columns"))


def build(con, source, theme, table, years=None):
    src = f"read_parquet({files(source, table)!r}, union_by_name=true, filename=true)"
    cols = {r[0] for r in con.execute(f"describe select * from {src}").fetchall()}
    if years: src = f"(select t.*, u.part from {src} t left join {years} u using (source_id, area, source_record_id))"
    value = "speed_limit_kmh" if theme == "limits" else "aadt"
    if "geometry" not in cols: return "has no geometry"
    kinds = con.execute(f"select ST_GeometryType(geometry)::varchar t, count(*) from {src} where geometry is not null group by 1").fetchall()
    if not any("LINE" in t for t, _ in kinds): return "has " + ("points" if kinds else "places but no lines")
    if theme == "limits":
        some = con.execute(f"select any_value(speed_limit_unit) from {src}").fetchone()[0]  # looked up once: the query below is run twice and has to give the same
        cells = f"speed_limit::double as v, {safely.lit(some) if some else 'null::varchar'} as unit, {kind(source)}::utinyint as kind, {LIMIT_CLASS}::utinyint as class"
    else:
        cells = f"aadt::double as v, aadt_unit as unit, (case when list_contains(flags, 'given_to_group') then 4 when basis = 'counted' then 1 when basis = 'estimated' then 3 else 2 end)::utinyint as kind, {VOLUME_CLASS}::utinyint as class"
    where = f"{value} is not null and geometry is not null and not list_has_any(flags, {SKIP!r})" + (" and applies_when is null" if "applies_when" in cols else "") + (" and coalesce(part, 'used') = 'used'" if years else "") + stays(source, table)
    out = MAP / "geometry" / theme / f"{source}.parquet"; out.parent.mkdir(parents=True, exist_ok=True)
    safely.table(con, f"""select * from (select {cells}, length_m::float as length_m,
        ST_Simplify(ST_GeomFromWKB(ST_AsWKB(ST_Force2D(geometry))), 0.00002) as geometry from {src} where {where}
        and ST_GeometryType(geometry)::varchar like '%LINE%') where not ST_IsEmpty(geometry)""", out, "format parquet, compression zstd")
    n, km = con.execute(f"select count(*), sum(length_m) / 1000 from '{out}'").fetchone()
    by = con.execute(f"select kind, count(*), sum(length_m) / 1000 from '{out}' group by 1 order by 1").fetchall()
    unit = con.execute(f"select mode(unit) from '{out}'").fetchone()[0]
    return dict(rows=n, km=round(km or 0), unit=unit, km_by_kind={int(k): round(x or 0) for k, _, x in by})


def main(only):
    con = duckdb.connect(config={"geometry_minimum_shredding_size": -1})
    con.execute(f"load spatial; set threads=3; set memory_limit='4GB'; set preserve_insertion_order=false; set temp_directory='{MAP}/tmp'; set geometry_always_xy=true")
    cat, p = catalogue(), MAP / "geometry" / "sources.json"
    res = json.loads(p.read_text()) if only and p.exists() else {"drawn": {}, "left_out": {}}
    for source in only or sorted(d.name for d in DATA.iterdir() if d.is_dir() and not d.name.startswith(".")):
        while QUIET.exists(): time.sleep(20)
        for theme, table in THEMES.items():
            key = f"{theme}/{source}"; res["drawn"].pop(key, None); res["left_out"].pop(key, None)
            if not files(source, table): continue
            years = hpms_rows(con, cat, table) if source in hpms_years.SOURCES[table].values() else None
            r = why_not(source, cat) or build(con, source, theme, table, years)
            if isinstance(r, str):
                res["left_out"][key] = r; (MAP / "geometry" / theme / f"{source}.parquet").unlink(missing_ok=True)
            else:
                s = json.loads((DATA / source / "source.json").read_text())
                res["drawn"][key] = r | dict(title=s["title"], publisher=s["publisher"], credit=s["attribution"], licence=s["licence_name"], licence_url=s["licence_url"], page=s["landing_url"], retrieved=str(s.get("retrieved_at") or "")[:10])
            print(key, r, flush=True)
            res["waiting"] = waiting(); res["made_on"] = str(datetime.date.today()); p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps(res, indent=1, ensure_ascii=False))


if __name__ == "__main__": main(sys.argv[1:])
