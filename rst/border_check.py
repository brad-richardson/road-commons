"""Compare the traffic volumes of two neighbors where a main road crosses their border. A tool for finding errors: it changes no row and sets no flag.

uv run --with shapely,pyarrow python -m rst.border_check                     countries, then US states; writes areas/border_check.csv, worst first
uv run --with shapely,pyarrow python -m rst.border_check --only FR DE NL     only pairs with one of these countries, printed and not written

THE RULES, set down on 2026-12-23 before any result of this tool was seen (ten crossings of Flanders and the Netherlands were known from an earlier check by hand)
 1. Rows: every table out/<source>/traffic with lines, `aadt` above 0 and the unit vehicles/day. Points are left out: nothing shows which road goes on at the other side. Ramps, frontage roads, the
    second direction of HPMS, roads not built and ferries are left out. Between US states only HPMS counts, because that one file has both sides: 2025, and 2024 where 2025 has nothing at that place.
 2. The border: Overture's division boundaries between countries, and between the states of the US. (Changed after the first run: also the parts it calls maritime; without them the bridge of Svinesund was missing.)
 3. Two rows meet if they are of two countries (states), both come within 500 m of the border, are at most 75 m apart there, and run the same way within 30 degrees.
 4. A road that runs along the border (less than 25 degrees to it, the border taken over 1 km) is not a crossing and is left out, and counted.
 5. Meeting rows of the same two sources within 150 m of each other are one crossing. The pair with the smallest gap stands for it (gaps in steps of 25 m), then the one with the same road number, then the larger volumes
    of both sides together. (Changed after the first run: it was the larger of the two, and on a tie the order of the rows decided.)
 6. The value of a side: a section 60 m to each side is laid across the road, 30 m in from the meeting point. A row for both directions, or one that does not say, gives its own value. If the row is for one
    direction, all one-way rows of that source and road number that cross the section are added up (`sum of 2`); if there is only one, the side says `one direction`.
 7. A main road: either side has it in a main class (MAIN below), or the larger of the two values is 5,000 or more.
 8. ratio = value_a / value_b. The table is sorted by the distance of the ratio from 1, half and double being equally far.
 9. Outside 0.5 to 2 somebody has to look: one direction against both, the years, a wrong road matched, a junction between, or an error of the publisher. `hint` is what the program sees; `cause` and `note`
    are what a person or agent found, kept in areas/border_causes.csv.
What it cannot see: a road whose line ends more than 500 m before the border on one side (the A12 and A2 at Swiecko), and countries that give only points (Germany's federal counts, Poland's of 2025).
"""
import argparse, csv, math, pathlib
import duckdb, numpy as np, shapely
from shapely import STRtree

from . import places, safely
from .offline import NO_HTTP, overture

ROOT = pathlib.Path(__file__).resolve().parent.parent
HELD = places.folder("RST_DATA")
OVERTURE = "s3://overturemaps-us-west-2/release/2026-12-16.0/theme=divisions/type=division_boundary/*.parquet"
NEAR, GAP, TURN, ALONG, SAME, ACROSS, IN, MAIN_FROM = 500, 75, 30, 25, 150, 60, 30, 5000
MAIN = {"motorway", "autobahn", "bundesstrasse", "national_road", "state_road", "european", "national", "main", "main_1", "main_2", "a_road_trunk", "a_road_principal", "motorway_trunk", "motorway_principal",
        "interstate", "other_freeway", "freeway", "freeway_expressway", "other_freeway_expressway", "principal_arterial", "other_principal_arterial"}
NOT_THROUGH = ("ramp", "non_mainline", "non_inventory_direction", "unbuilt")
ONE_WAY = ("forward", "backward", "one_way")
FIELDS = ["group", "area_a", "area_b", "road_a", "road_b", "value_a", "value_b", "ratio", "year_a", "year_b", "way_a", "way_b", "basis_a", "basis_b", "source_a", "source_b", "row_a", "row_b", "gap_m", "lon", "lat", "hint", "cause", "note"]


def local(lon, lat):
    """Projection to meters around one place."""
    kx, ky = 111320 * math.cos(math.radians(lat)), 110950
    return lambda g: shapely.transform(shapely.force_2d(g), lambda xy: (xy - [lon, lat]) * [kx, ky])


def part(line, p):
    return line if line.geom_type == "LineString" else min(line.geoms, key=p.distance)


def bearing(line, p, reach):
    """Direction of the line at p, 0 to 180 degrees."""
    line = part(line, p); s = line.project(p); a, b = line.interpolate(max(0, s - reach)), line.interpolate(min(line.length, s + reach))
    return math.degrees(math.atan2(b.y - a.y, b.x - a.x)) % 180


def turn(a, b):
    d = abs(a - b) % 180
    return min(d, 180 - d)


def meet(a, b, border):
    """How two lines meet at the border, in meters around the place: None if they do not (rule 3), "along" (rule 4), or (gap, meeting point)."""
    near = border.buffer(NEAR); a, b = a.intersection(near), b.intersection(near)
    if a.is_empty or b.is_empty or a.length == 0 or b.length == 0: return None
    a, b = (g if g.geom_type in ("LineString", "MultiLineString") else shapely.MultiLineString([x for x in g.geoms if x.geom_type == "LineString"]) for g in (a, b))
    if a.is_empty or b.is_empty or a.distance(b) > GAP: return None
    short = shapely.shortest_line(a, b); pa, pb = shapely.Point(short.coords[0]), shapely.Point(short.coords[-1]); way = bearing(a, pa, 50)
    if turn(way, bearing(b, pb, 50)) > TURN: return None
    if turn(way, bearing(border, border.interpolate(border.project(pa)) if border.geom_type == "LineString" else pa, 500)) < ALONG: return "along"
    return short.length, pa, pb


def side(rows, i, p, border):
    """Value of one side (rule 6). rows: the rows of the same source near the place, each (line in meters, value, one-way or not, road number). Returns value, way."""
    line, value, one, ref = rows[i]
    if not one[0]: return value, one[1]
    whole = part(line, p); s = whole.project(p); ends = [whole.interpolate(x) for x in (max(0, s - IN), min(whole.length, s + IN))]; at = max(ends, key=border.distance)
    w = math.radians(bearing(whole, at, 25)); dx, dy = -math.sin(w) * ACROSS, math.cos(w) * ACROSS; cut = shapely.LineString([(at.x - dx, at.y - dy), (at.x + dx, at.y + dy)])
    got = [r[1] for j, r in enumerate(rows) if j == i or (r[2][0] and (r[3] == ref or not r[3] or not ref) and r[0].intersects(cut) and turn(bearing(r[0], at, 25), math.degrees(w) % 180) <= TURN)]
    return sum(got), f"sum of {len(got)}" if len(got) > 1 else "one direction"


def crossings(rows, borders, group):
    """rows: list of dicts (line in degrees, area, source, ref, name, value, year, direction, road_type, functional_class, basis, id). Returns the table and what was left out."""
    if not rows: return [], {}
    lines = np.array([r["line"] for r in rows]); tree = STRtree(lines); reach = 0.0012; left = {"along the border": 0, "not a main road": 0}; found = {}
    btree = STRtree(borders); i, j = tree.query(shapely.buffer(lines, reach), predicate="intersects")
    for a, b in zip(i, j):
        A, B = rows[a], rows[b]
        if A["area"] >= B["area"]: continue
        c = shapely.shortest_line(lines[a], lines[b]).centroid; to = local(c.x, c.y); k = btree.query(c.buffer(0.03)); k = k[shapely.distance(borders[k], c) < 0.03]
        if not len(k): continue
        near = [to(shapely.clip_by_rect(g, c.x - .05, c.y - .05, c.x + .05, c.y + .05)) for g in borders[k]]
        near = [x for g in near for x in getattr(g, "geoms", [g]) if x.geom_type == "LineString"]
        if not near: continue
        border = shapely.line_merge(shapely.MultiLineString(near)); box = shapely.box(c.x - .02, c.y - .02, c.x + .02, c.y + .02)
        la, lb = to(shapely.intersection(lines[a], box)), to(shapely.intersection(lines[b], box))
        if border.geom_type != "LineString": border = min(border.geoms, key=la.distance)
        if la.is_empty or lb.is_empty: continue
        m = meet(la, lb, border)
        if m is None: continue
        if m == "along": left["along the border"] += 1; continue
        same = bool(A["ref"]) and A["ref"] == B["ref"]
        found.setdefault((A["source"], B["source"], A["area"], B["area"]), []).append((math.ceil(m[0] / 25), not same, -(A["value"] + B["value"]), a, b, m, c, border))
    out = []
    by_source = {}
    for n, r in enumerate(rows): by_source.setdefault((r["source"], r["area"]), []).append(n)
    trees = {k: STRtree(lines[v]) for k, v in by_source.items()}
    for (sa, sb, xa, xb), pairs in found.items():
        kept = []
        for *_, a, b, m, c, border in sorted(pairs, key=lambda p: p[:5]):
            if any(math.hypot((c.x - q.x) * 111320 * math.cos(math.radians(c.y)), (c.y - q.y) * 110950) < SAME for q in kept): continue
            kept.append(c); to = local(c.x, c.y); values = []
            for n, s, p in ((a, sa, m[1]), (b, sb, m[2])):
                key = (s, rows[n]["area"]); around = [by_source[key][x] for x in trees[key].query(c.buffer(0.004))]
                if n not in around: around.append(n)
                r = [(to(lines[x]), rows[x]["value"], one_way(rows[x]), rows[x]["ref"]) for x in around]; values.append(side(r, around.index(n), p, border))
            A, B = rows[a], rows[b]; (va, wa), (vb, wb) = values
            if max(va, vb) < MAIN_FROM and not {A["functional_class"], B["functional_class"]} & MAIN: left["not a main road"] += 1; continue
            hints = [f"one direction in {x} only" for x, w, v in ((xa, wa, wb), (xb, wb, wa)) if w == "one direction" and v != "one direction"]
            if A["year"] and B["year"] and abs(A["year"] - B["year"]) > 5: hints.append("years apart")
            if A["ref"] and B["ref"] and A["ref"] != B["ref"]: hints.append("road numbers differ")
            if "unknown" in (wa, wb): hints.append("direction not said")
            if "estimated" in (A["basis"], B["basis"]): hints.append("estimated")
            out.append({"group": group, "area_a": xa, "area_b": xb, "road_a": A["ref"] or A["name"], "road_b": B["ref"] or B["name"], "value_a": va, "value_b": vb, "ratio": round(va / vb, 2), "year_a": A["year"],
                        "year_b": B["year"], "way_a": wa, "way_b": wb, "basis_a": A["basis"], "basis_b": B["basis"], "source_a": sa, "source_b": sb, "row_a": A["id"], "row_b": B["id"], "gap_m": round(m[0]),
                        "lon": round(c.x, 5), "lat": round(c.y, 5), "hint": "; ".join(hints)})
    return out, left


def one_way(r):
    """(whether the row is for one direction, the word for the table)."""
    return (r["direction"] in ONE_WAY or r["road_type"] == "one_way", r["direction"] if r["direction"] == "both" else "unknown")


def worst_first(table):
    return sorted(table, key=lambda r: (-abs(math.log(max(r["value_a"], 1) / max(r["value_b"], 1))), r["area_a"], r["area_b"], r["row_a"], r["row_b"]))


def only_one_release(table):
    """HPMS: at one place the crossing of 2025 with 2025 goes before one with 2024 on a side."""
    out = []
    for r in sorted(table, key=lambda r: (r["source_a"], r["source_b"]) != ("us_fhwa_hpms_2025",) * 2):
        if not any({r["area_a"], r["area_b"]} == {q["area_a"], q["area_b"]} and math.hypot((r["lon"] - q["lon"]) * math.cos(math.radians(r["lat"])), r["lat"] - q["lat"]) * 110950 < SAME for q in out): out.append(r)
    return out


def boundaries(con):
    path = HELD / "borders" / "overture_boundary_lines.parquet"
    if not path.exists():
        with overture(con): safely.table(con, f"select id, subtype, country, region, is_disputed, geometry from read_parquet('{OVERTURE}') where subtype in ('country', 'region')", path, "format parquet", once=True)
    read = lambda where: shapely.from_wkb([bytes(x[0]) for x in con.execute(f"select ST_AsWKB(geometry) from '{path}' where {where}").fetchall()])
    return read("subtype = 'country'"), read("subtype = 'region' and country = 'US'")


def load(con, files, borders):
    """Rows near the border. files: [(source, area, path)]."""
    pieces = []
    for g in borders:
        for l in getattr(g, "geoms", [g]):
            x = shapely.get_coordinates(shapely.segmentize(l, 0.02)); pieces += [(min(a[0], b[0]) - .008 / max(.2, math.cos(math.radians(a[1]))), min(a[1], b[1]) - .008, max(a[0], b[0]) + .008 / max(.2, math.cos(math.radians(a[1]))), max(a[1], b[1]) + .008) for a, b in zip(x, x[1:])]
    import pyarrow as pa
    boxes = pa.table(dict(zip(("x0", "y0", "x1", "y1"), map(list, zip(*pieces))))); con.register("boxes", boxes); con.execute("create or replace temp table band as select ST_MakeEnvelope(x0, y0, x1, y1) as g from boxes")
    out = []
    for source, area, path in files:
        cols = {c[0] for c in con.execute(f"describe select * from read_parquet('{path}')").fetchall()}
        if "geometry" not in cols: continue
        c = lambda k: k if k in cols else f"null as {k}"
        got = con.execute(f"""with t as (select row_number() over () as n, * from read_parquet('{path}')), near as (select distinct t.n from t join band on ST_Intersects(t.geometry::geometry, band.g))
            select ST_AsWKB(geometry::geometry), aadt, year, {c('road_ref')}, {c('road_name')}, direction, {c('road_type')}, {c('functional_class')}, basis, source_record_id from t semi join near using (n)
            where aadt > 0 and aadt_unit = 'vehicles/day' and ST_GeometryType(geometry::geometry)::varchar like '%LINESTRING' and coalesce(road_type, '') not in {NOT_THROUGH} and not list_contains(flags, 'ferry')
            order by source_record_id, 1, aadt, direction""").fetchall()  # a conversion may write equal rows in another order; the choice between two equally near must not hang on it
        for g, v, y, ref, name, d, t, f, b, i in got:
            out.append({"line": shapely.from_wkb(bytes(g)), "area": area, "source": source, "ref": (ref or "").replace(" ", ""), "name": name or "", "value": int(v), "year": y, "direction": d, "road_type": t, "functional_class": f, "basis": b, "id": i})
    return out


def main():
    p = argparse.ArgumentParser(); p.add_argument("--only", nargs="*"); a = p.parse_args()
    con = duckdb.connect(config={"geometry_minimum_shredding_size": -1}); con.execute(NO_HTTP + "load spatial; set threads=3; set memory_limit='4GB'; set geometry_always_xy=true"); countries, states = boundaries(con)
    files = [(f.parent.parent.name, f.stem, f) for f in sorted((HELD / "out").glob("*/traffic/*.parquet")) if not f.name.startswith("._")]
    table = []
    for group in ("country", "US state"):
        if group == "country": use, lines = [(s, x.split("-")[0], f) for s, x, f in files], countries
        else: use, lines = [(s, x, f) for s, x, f in files if s in ("us_fhwa_hpms_2025", "us_fhwa_hpms_2024", "us_fhwa_hpms_2024_traffic") and x.startswith("US-")], states
        if a.only and group == "US state": continue
        rows = load(con, use, lines); got, left = crossings(rows, lines, group); got = only_one_release(got) if group == "US state" else got
        if a.only: got = [r for r in got if {r["area_a"], r["area_b"]} & set(a.only)]
        print(f"{group}: {len(rows):,} rows near a border, {len(got):,} crossings, {sum(r['ratio'] < .5 or r['ratio'] > 2 for r in got)} outside 0.5 to 2; left out: {left}", flush=True); table += got
    known = ROOT / "areas/border_causes.csv"; causes = {(r["source_a"], r["row_a"], r["source_b"], r["row_b"]): r for r in csv.DictReader(open(known, encoding="utf-8"))} if known.exists() else {}
    for r in table: r.update({k: causes.get((r["source_a"], r["row_a"], r["source_b"], r["row_b"]), {}).get(k, "") for k in ("cause", "note")})
    table = worst_first(table)
    if a.only:
        for r in table[:60]: print(*[r[k] for k in FIELDS], sep=" | ")
        return
    with open(ROOT / "areas/border_check.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, FIELDS, lineterminator="\n"); w.writeheader(); w.writerows(table)


if __name__ == "__main__": main()
