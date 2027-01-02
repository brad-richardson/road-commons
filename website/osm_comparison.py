"""Writes website/osm_comparison.json: on how many km of road the speed limit is in agency data, in OpenStreetMap, in both or in neither, and how often the two agree.

uv run --no-project --with duckdb,numpy,pandas,shapely,pyarrow,pmtiles python website/osm_comparison.py    after coverage_map/osm_figures.py; takes a minute

Reads  $COVERAGE_MAP/osm_figures/{tiles14,pairs}, the outlines of Natural Earth ($RST_NATURALEARTH)
The figures are made from OpenStreetMap data and are under the ODbL: they stay in this file of their own, out of our totals, sources and downloads. The fields are explained in the file itself, under `fields`.
"""
import datetime, json, os, pathlib, sys
import duckdb, numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "coverage_map"))
import pyramid as Y  # noqa: E402

FROM = Y.HOME / "osm_figures"
MAIN = 5  # the first classes of points.CLASSES: motorway to tertiary
LEAST_ROADS, LEAST_OURS, LEAST_COMPARED = 500, 100, 100  # km
KEYS = {"GB": "UK", "FI-01": "AX"}  # codes of the areas, as the outlines have them
PARTS = ("both", "only_agency", "only_osm", "neither")
FIELDS = {
    "roads_km": "Road in Overture Maps, motorways down to residential streets, without driveways, parking lots and tracks. Divided roads count once for each side.",
    "both_km": "Beside it lies a road of ours with a limit from an agency, and OpenStreetMap has a limit too.",
    "only_agency_km": "Only we have a limit.",
    "only_osm_km": "Only OpenStreetMap has one. It includes the two osm_beside fields.",
    "neither_km": "No limit in either. It includes only_general_km and only_filled_km.",
    "pct": "Shares of roads_km in whole percent: both, only agency, only OpenStreetMap, neither. Rounded so that they add up to 100.",
    "osm_beside_general_km": "OpenStreetMap has a limit, and we hold only the general limit that the law sets for such roads.",
    "osm_beside_filled_km": "OpenStreetMap has a limit, and ours looks filled in by road class, comes from a model or is doubtful.",
    "only_general_km": "We hold only the general limit, and OpenStreetMap has none. Never counted as only_agency.",
    "only_filled_km": "We hold only a filled-in, modeled or doubtful limit, and OpenStreetMap has none. Never counted as only_agency.",
    "not_told_apart_pct": "Part of our km (both and only agency) where the agency has posted and general limits in one column and does not say which is which.",
    "compared_km": "Part of both_km where two numbers can be compared. Left out: variable limits without a number, and limits that differ by direction where ours does not say for which it is.",
    "same_pct": "Part of compared_km where the two values are the same, after rounding to whole km/h. Missing under %d km compared." % LEAST_COMPARED,
    "within_10_pct": "The same for values at most 10 km/h apart. That takes in a difference of 5 mph.",
}


NOTES = {
    "origin": "In this release every speed limit lies on a road that came from OpenStreetMap. Overture also has 157,000 km of these kinds of road from TomTom, all without a limit. The release names the source of each road, not of each limit.",
    "uncertainty": "Our lines and the roads of Overture are joined by place, so a parallel road can be taken for the right one. With 15 m or 40 m in place of 25 m, the shares of five countries (US, Norway, Netherlands, Japan, Australia) move by at most 2 points for all roads and 3 for main roads, the share with the same value by 1. "
                   "Weak spot: motorways beside other roads. In the Netherlands our source has no value for part of the motorways, and the road next to them was taken instead; there the agreement on motorways looks worse than it is.",
    "wrong_road": "Of 600 random places counted as only from an agency (100 each in the US, Japan, Canada, Australia, Finland and Norway, together 98% of these km), 16 took their limit from another road, mostly at motorway ramps and small side roads: US 6, Japan 6, Australia 2, Finland 1, Norway 1, Canada 0. "
                  "By km that is about 5% (range 3 to 8%). The places were drawn when 1.1 million km counted as only from an agency; the figure has grown since, and no new ones were drawn. A further 4 could not be told.",
    "agreement": "The same value does not prove a limit right, and a different one does not show who is wrong. OpenStreetMap may also have taken values from the same agencies.",
    "volumes": "OpenStreetMap has no traffic volumes to compare: on 22 December 2026 its tag statistics (taginfo.openstreetmap.org) had no use of the keys aadt and traffic_volume, against 22.9 million of maxspeed.",
}


def rounded(km):
    """Three digits, and whole km: 1,237,154 is 1,240,000 and 846.4 is 846."""
    return int(round(km, 2 - int(np.floor(np.log10(km))))) if km >= 1000 else int(round(km))


def whole(shares):
    """Whole percents that add up to 100: the ones with the largest rest are rounded up."""
    s = np.array(shares, float) / sum(shares) * 100; out = np.floor(s).astype(int)
    for i in np.argsort(-(s - out), kind="stable")[:100 - out.sum()]: out[i] += 1
    return out.tolist()


def entry(k, p):
    """k: km by column of tiles14. p: km compared, with the same value, within 10 km/h."""
    ours = k["ours_posted"] + k["ours_mixed"]; both = k["both_posted"] + k["both_mixed"]; four = [both, ours, k["theirs"], k["all"] - both - ours - k["theirs"]]
    out = {"roads_km": rounded(k["all"]), **{f"{n}_km": rounded(v) for n, v in zip(PARTS, four)}, "pct": whole(four), "osm_beside_general_km": rounded(k["theirs_general"]), "osm_beside_filled_km": rounded(k["theirs_filled"]),
           "only_general_km": rounded(k["general"]), "only_filled_km": rounded(k["filled"])}
    if both + ours >= 1: out["not_told_apart_pct"] = round(100 * (k["both_mixed"] + k["ours_mixed"]) / (both + ours))
    out["compared_km"] = rounded(p[0])
    if p[0] >= LEAST_COMPARED: out |= {"same_pct": round(100 * p[1] / p[0]), "within_10_pct": round(100 * p[2] / p[0])}
    return out


def outlines(con):
    """(key, name, polygon) of the countries, and of the states and provinces of the United States, Canada and Australia."""
    lands, states = Y.shapes(con); import shapely
    more = con.execute(f"select iso_3166_2, name, ST_AsWKB(geom) from st_read('{Y.EARTH}/ne_50m_admin_1_states_provinces_lakes/ne_50m_admin_1_states_provinces_lakes.shp') where iso_a2 in ('CA', 'AU')").fetchall()
    return lands, states + [(k, n, shapely.from_wkb(bytes(g))) for k, n, g in more]


def measured():
    """{key: (name, km of all roads, km of main roads, pairs of all, pairs of main)}; km by column, unrounded."""
    con = duckdb.connect(config={"geometry_minimum_shredding_size": -1}); con.execute(f"set threads=3; set memory_limit='1500MB'; set enable_progress_bar=false; set temp_directory='{Y.HOME}/tmp'"); lands, states = outlines(con)
    cols = [r[0] for r in con.execute(f"describe select * exclude (x, y, class) from '{FROM}/tiles14/[0-9]*.parquet'").fetchall()]
    q = ", ".join([f'sum("{c}")::double as "{c}_a", coalesce(sum("{c}") filter (class < {MAIN}), 0)::double as "{c}_m"' for c in cols]); t = con.execute(f"select x::bigint x, y::bigint y, {q} from '{FROM}/tiles14/[0-9]*.parquet' group by all").fetchnumpy()
    p = con.execute(f"""select x::bigint x, y::bigint y, {', '.join(f"coalesce(sum(dm) filter ({a} and {b}), 0)::double as p{i}_{r}" for r, a in (("a", "true"), ("m", f"class < {MAIN}")) for i, b in enumerate(("true", "ours = theirs", "abs(ours::int - theirs::int) <= 10")))}
        from '{FROM}/pairs/[0-9]*.parquet' group by all""").fetchnumpy()
    x, y = np.asarray(t["x"]), np.asarray(t["y"]); names = [f"{c}_{r}" for r in "am" for c in cols]; v = np.column_stack([np.asarray(t[n]) for n in names]); code = x << 14 | y; order = np.argsort(code); at = order[np.searchsorted(code[order], np.asarray(p["x"]) << 14 | np.asarray(p["y"]))]
    pn = [f"p{i}_{r}" for r in "am" for i in range(3)]; w = np.zeros((len(x), 6))
    for i, n in enumerate(pn): w[at, i] = np.asarray(p[n])
    v = np.column_stack([v, w]); by, mine = Y.by_place(x, y, v, lands); some = np.isin(mine, [i for i, r in enumerate(lands) if r[0] in ("US", "CA", "AU")]); sub, _ = Y.by_place(x[some], y[some], v[some], states)
    world = ("World", sum(k for _, k in by.values())); n = len(cols)
    split = lambda k: ({c: k[i] for i, c in enumerate(cols)}, {c: k[n + i] for i, c in enumerate(cols)}, k[2 * n:2 * n + 3], k[2 * n + 3:])
    return {k: (name, *split(km)) for k, (name, km) in {"world": world, **by, **sub}.items() if k}


def ours_in():
    """The countries and states for which a listed source has limits. Without this rule Mexico and Sweden would be in, by the squares on their borders."""
    areas = {a for s in json.loads((HERE / "snapshot.json").read_text(encoding="utf-8"))["sources"].values() if s.get("passes") and not s.get("later") and s["replaced"] != "whole" and "speed_limits" in s["tables"] for a in s["areas"]}
    return {KEYS.get(k, k) for a in areas for k in (a, a.split("-")[0])} | ({"PR"} if "US-PR" in areas else set())


def main():
    found = measured(); places = {}; have = ours_in()
    for key, (name, a, m, pa, pm) in sorted(found.items(), key=lambda q: (q[0] != "world", "-" in q[0], -q[1][1]["all"])):
        ours = a["both_posted"] + a["both_mixed"] + a["ours_posted"] + a["ours_mixed"]
        if key != "world" and (a["all"] < LEAST_ROADS or ours < LEAST_OURS or key not in have): continue
        places[key] = {"name": name, **({"in": key.split("-")[0]} if "-" in key else {}), "all": entry(a, pa), "main": entry(m, pm)}
    out = {"release": Y.RELEASE, "measured_on": datetime.date.fromtimestamp(max(f.stat().st_mtime for f in (FROM / "tiles14").glob("[0-9]*.parquet"))).isoformat(),
           "measured": "A point every 50 m along the roads of Overture Maps. A limit of ours counts where a line of ours runs the same way (within 30 degrees) at most 25 m away, or 40 m for motorways and trunk roads. Roads are not matched one by one.",
           "main_roads": "Motorways down to tertiary roads.", "rule": f"Listed are the world, and countries and states with at least {LEAST_ROADS} km of road for which we have a source of limits, where these lie beside at least {LEAST_OURS} km. The world has all roads.", "credit": "© OpenStreetMap contributors, Overture Maps Foundation", "credit_link": "https://www.openstreetmap.org/copyright", "license": "ODbL-1.0", "license_link": "https://opendatacommons.org/licenses/odbl/1-0/", "notes": NOTES, "fields": FIELDS, "places": places}
    f = HERE / "osm_comparison.json"; f.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"); print(len(places), "places,", round(f.stat().st_size / 1000), "KB"); return found


if __name__ == "__main__": main()
