"""A check, not data: how many km of our limits with basis unknown carry exactly the general limit of speed_limits.csv for that kind of road.

    uv run --with duckdb defaults/against_sources.py <folder of converted sources>

A kind is used only where the source itself names it; nothing is guessed from the value, the road number or the place. Two tests are compared:
  list   today's: the value is one of the general limits of areas/general_limits.csv, on whatever road (the flag differs_from_general_limit is the reverse)
  kind   the value is the general limit for the kind of road the source names
Km are km of rows, as in the tables: a road with a row for each direction counts twice. Limits for certain hours or for other vehicles are left out.
A value equal to the general limit can still be a set one; a value that differs from it must have been set, if the source names the kind rightly.
"""
import csv
import glob
import pathlib
import sys

import duckdb

HERE = pathlib.Path(__file__).parent
X = "json_extract_string(extra, '$.{}')".format
KIND = "functional_class_original"
# source: (country, division, area in general_limits.csv, [(kind in words, SQL test on the source's own field, situation in speed_limits.csv, words in situation_law)])
SOURCES = {
    "nl_wkd_maximumsnelheden": ("NL", "", "NL", []),
    "se_nvdb_hastighetsgrans": ("SE", "", "SE", []),
    "no_nvdb_fartsgrense": ("NO", "", "NO", []),
    "fi_digiroad_nopeusrajoitus": ("FI", "", "FI", []),
    "uk_nh_srn_speed_limits_2025": ("GB", "GB-ENG", "GB-ENG", [
        ("motorway", f"{KIND} like 'Motorway%'", "motorway", ""),
        ("rural dual carriageway", f"{KIND} like 'Rural all-purpose dual%'", "divided_any", ""),
        ("rural single carriageway", f"{KIND} = 'Rural single carriageway'", "undivided_any", ""),
        ("small town, village, suburb", f"{KIND} like 'S%'", "built_up", "")]),
    "de_hh_hoechstgeschwindigkeiten": ("DE", "", "DE", [
        ("motorway", f"{X('kind_of_way')} like 'BAB%'", "motorway", ""),
        ("home zone", f"{X('zone_type')} like 'Verkehrsberuhigter%'", "living_street", ""),
        ("federal road through the town", f"{X('kind_of_way')} like '%Ortsdurchfahrt%'", "built_up", ""),
        ("federal road, open stretch", f"{X('kind_of_way')} like 'Bundesstraße%Freie Strecke%'", "rural", "")]),
    "it_bologna_citta30": ("IT", "", "IT", [
        ("motorway or ring motorway", f"{KIND} = 'autostrada tangenziale'", "motorway", ""),
        ("main road outside", f"{KIND} = 'Extraurbana Principale'", "expressway", ""),
        ("other road outside", f"{KIND} in ('extraurbana', 'Extraurbana Secondaria', 'Locale Extraurbana')", "rural", ""),
        ("urban street", f"{KIND} is not null", "built_up", "")]),
    "es_zaragoza_jerarquia_viaria": ("ES", "", "ES", [
        ("urban, one level with the pavement", f"{KIND} like '%Urbana%' and {X('single_platform')} = 'true'", "built_up_other", "plataforma única"),
        ("urban, one lane", f"{KIND} like '%Urbana%' and {X('lanes')} = '1'", "built_up_other", "vías urbanas de un único carril"),
        ("urban, two or more lanes", f"{KIND} like '%Urbana%' and regexp_matches({X('lanes')}, '^[2-9](_[2-9])*$')", "built_up_divided", "")]),
    "at_gip_ogd": ("AT", "", "", [("motorway", f"{X('category')} = 'A' and {X('form_of_way')} = '1'", "motorway", "")]),
    "jp_mlit_road_census_2021": ("JP", "", "", [
        ("national expressway", "functional_class = 'national_expressway'", "motorway", "main lanes of a national expressway"),
        ("urban expressway", "functional_class = 'urban_expressway'", "expressway", ""),
        ("ordinary road", "functional_class is not null", "other", "ordinary road with a center line")]),
}


def general(rows, country, division, situation, words):
    """The one general limit for a car; 'walking pace', 'no limit', or an error if the table does not give exactly one."""
    for place in (division, ""):
        hits = [r for r in rows if r["country"] == country and r["division"] == place and r["situation"] == situation and words in r["situation_law"] and r["vehicle"] in ("all", "car")
                and not r["weight_over_t"] and r["conditions"] == "any" and r["applies"] in ("without_sign", "needs_sign") and r["force"] in ("absolute", "none")]
        hits = [r for r in hits if r["vehicle"] == "car"] or hits
        numbers = {"no limit" if r["force"] == "none" else r["kmh"] or "walking pace" for r in hits if not (r["force"] == "absolute" and r["applies"] == "needs_sign" and situation not in ("living_street",))}
        numbers = {n for n in numbers if situation != "motorway" or country != "DE" or n == "no limit"}  # Germany: 80 there is for vehicles over 3.5 t
        if numbers:
            assert len(numbers) == 1, (country, situation, numbers)
            return numbers.pop()
    raise SystemExit(f"no general limit for {country} {situation} {words}")


def main(folder):
    rows = list(csv.DictReader(open(HERE / "speed_limits.csv")))
    lists = {}
    for r in csv.DictReader(open(HERE.parent / "areas/general_limits.csv")):
        lists.setdefault(r["area"], set()).add(round(float(r["limit"]) * (1.609344 if r["unit"] == "mph" else 1)))
    db = duckdb.connect(config={"geometry_minimum_shredding_size": -1})
    db.execute("set threads = 3; set memory_limit = '6GB'")
    print("country | kind the source names | general limit | km | km with exactly it | km with another | of these, in today's list | km with it, not in the list")
    for source, (country, division, area, kinds) in SOURCES.items():
        files = [f for f in glob.glob(f"{folder}/{source}/**/*.parquet", recursive=True) if "/._" not in f and "speed_limits" in f]
        columns = {r[0] for r in db.execute("describe select * from read_parquet(?, union_by_name = true)", [files]).fetchall()}
        plain = "" if "applies_when" not in columns else "and applies_when is null"
        kind = "case " + " ".join(f"when {test} then {i}" for i, (_, test, _, _) in enumerate(kinds)) + " end" if kinds else "null"
        got = db.execute(f"""select {kind} k, round(speed_limit_kmh)::int v, sum(coalesce(nullif(length_m, 0), length_source_m)) / 1000 km from read_parquet(?, union_by_name = true)
            where basis = 'unknown' and speed_limit_kmh is not null {plain} and not list_has_any(flags, ['other_vehicles_only', 'vehicle_class_unclear']) group by all""", [files]).fetchall()
        for i, (name, _, situation, words) in enumerate(kinds):
            limit = general(rows, country, division, situation, words)
            same = {"no limit": set(), "walking pace": {5, 7}}.get(limit) if not limit.replace(".", "").isdigit() else {round(float(limit))}
            mine = [(v, km or 0) for k, v, km in got if k == i]
            yes, no = sum(km for v, km in mine if v in same), [(v, km) for v, km in mine if v not in same]
            known = lists.get(area)
            print(country, name, limit, *(f"{x:,.0f}" for x in (yes + sum(km for _, km in no), yes, sum(km for _, km in no))),
                  f"{sum(km for v, km in no if v in known):,.0f}" if known else "no list", f"{sum(km for v, km in mine if v in same and v not in known):,.0f}" if known else "no list", sep=" | ")
        print(country, "the source does not say", "", f"{sum(km or 0 for k, _, km in got if k is None):,.0f}", "", "", "", "", sep=" | ")


if __name__ == "__main__":
    main(sys.argv[1])
