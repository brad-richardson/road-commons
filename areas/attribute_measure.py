"""Km of road with surface, lanes and width, every road counted once: writes areas/attributes.csv, which areas/coverage.py puts into COVERAGE.md.

uv run --no-project --with duckdb,pyyaml,numpy,numba,shapely,pyarrow python areas/attribute_measure.py            all countries
uv run --no-project --with duckdb,pyyaml,numpy,numba,shapely,pyarrow python areas/attribute_measure.py US-MA NL          only these; the others keep their rows

Reads $RST_DATA/out of every converted source. Run it again when a table was converted again. The United States are measured state by state, the others whole.

How: a point for every 100 m of every row that has one of the values, each standing for its share of the row's length (the publisher's section length, or the drawn line). A point counts for nothing where a
source further up has the same attribute beside it: within 25 m and 30 degrees, or 40 m for one-way lines and motorways, as on the coverage map (coverage_map/match.py). Sources in order: open before the
others, a real value before a filled-in one, then those that tell the direction of a line (so that the two sides of a divided road are known), then the longer source; a year of HPMS that only fills gaps comes after those that do not. Share-alike and held sources count what they add to the open real values, each kind on its own.
A value with the flag `<attribute>_doubtful` counts as none. Within a source, rows drawn on the same line count once together, and the two one-way lines of a divided road count half each. Ramps are apart and only compared with ramps.
What is real or filled in, and which columns and `extra` fields count, comes from coverage_map/attributes.py, so that the map and the table follow the same rules."""
import collections, csv, os, pathlib, sys, time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path[:] = [str(ROOT), str(ROOT / "coverage_map"), str(ROOT / "map"), *(p for p in sys.path if p != str(ROOT / "areas"))]
import duckdb, numpy as np, shapely  # noqa: E402
from numba import njit  # noqa: E402  before the next ones: numba looks for a module named coverage, which areas/coverage.py would hide
import geo  # noqa: E402
import attributes as A, coverage, lines, match, yaml  # noqa: E402
from rst import hpms_years  # noqa: E402

FILE = ROOT / "areas" / "attributes.csv"
THEMES = ("surface", "lanes", "width")
# As in coverage_map/attributes.py, from the branch that adds the table road_attributes to the map
OF_ROAD = getattr(A, "OF_ROAD", {"lanes": ("lanes", "lanes_one_direction", "lanes_forward"), "surface": ("surface",), "width": ("carriageway_width_m", "paved_width_m", "road_width_m", "width_unspecified_m")})
# The same data under another id, where road_attributes says which values are filled in and the other tables' `extra` does not. `<id>_attributes` is found by itself
SAME_DATA = {"ca_on_orn_speed_limit": "ca_on_orn_attributes", "fi_digiroad_nopeusrajoitus": "fi_digiroad_attributes", "nz_rca_carriageway_volumes": "nz_rca_carriageway_attributes", "africa_wb_aicd_roads": "africa_wb_aicd_road_attributes"}
TRACKS_ONLY = {"cz_cuzk_zabaged_roads"}  # sources that have a value only for tracks and minor roads outside the road network: class "track" and in no share, or it would look as if the country's roads had it
# Sources left out where a better one has the same roads: drawn too coarsely for a search within 25 m to see that (Benin: 5% of the old lines are within 25 m of the new, 79% within 1 km, 93% within 5 km)
DRAWN_COARSELY = {"africa_wb_aicd_road_attributes": ("BJ",)}
NO_ROAD = ["unbuilt", "ferry", "second_side", "other_vehicles_only", "non_inventory_direction", "restricted"]  # the first three as NO_ROAD and ONCE in rst/release.py
OFF_ROAD = ("walking_and_cycling", "farm_or_forest_way")
WIDE = ("interstate", "other_freeway_expressway", "freeway", "expressway_highway", "motorway", "autobahn", "trunk", "main_1", "main", "european", "importance_1", "transnational")
STEP, REACH, REACH_WIDE, FAR, ON_TOP, ANGLE = 100.0, match.NEAR, match.WIDE, 50.0, 5.0, int(round(match.ANGLE / 180 * 256))
OPEN_REAL, OPEN_FILLED, APART, HELD, OPEN_CLASS = range(5)  # the last: a width that is only known as a class
ROWS_AT_ONCE = 2_500_000
# A table of sections without lines: what it has, and SQL for the rows of the country's other sources that lie on its roads
NO_LINES = {"de_bast_svz_2021": ("lanes", "regexp_matches(coalesce(road_ref, ''), '^[AB] ?[0-9]')")}  # every motorway and federal road


@njit(cache=True)
def walk(c, off, step):
    """Points along each line, one for every `step` metres: x, y, direction of drawing (dx, dy), metres it stands for, line; and the length of every line."""
    lengths = np.zeros(len(off) - 1); n = 0
    for k in range(len(off) - 1):
        for i in range(off[k], off[k + 1] - 1):
            x0, y0 = geo.merc(c[i, 0], c[i, 1]); x1, y1 = geo.merc(c[i + 1, 0], c[i + 1, 1]); lengths[k] += np.hypot(x1 - x0, y1 - y0) * geo.metres((y0 + y1) / 2)
        if lengths[k] > 0: n += max(1, int(lengths[k] / step + 0.5))
    X, Y = np.empty(n, np.uint32), np.empty(n, np.uint32); U, V, M, K = np.empty(n, np.float32), np.empty(n, np.float32), np.empty(n, np.float32), np.empty(n, np.int32); j = 0
    for k in range(len(off) - 1):
        if not lengths[k] > 0: continue
        m = max(1, int(lengths[k] / step + 0.5)); part = lengths[k] / m; done = 0.0; q = 0
        for i in range(off[k], off[k + 1] - 1):
            x0, y0 = geo.merc(c[i, 0], c[i, 1]); x1, y1 = geo.merc(c[i + 1, 0], c[i + 1, 1]); L = np.hypot(x1 - x0, y1 - y0) * geo.metres((y0 + y1) / 2)
            while q < m and L > 0 and ((q + 0.5) * part <= done + L or i == off[k + 1] - 2):
                f = min(1.0, max(0.0, ((q + 0.5) * part - done) / L)); X[j], Y[j] = np.uint32(x0 + f * (x1 - x0)), np.uint32(y0 + f * (y1 - y0)); U[j], V[j], M[j], K[j] = x1 - x0, y1 - y0, part, k; j += 1; q += 1
            done += L
    return X[:j], Y[:j], U[:j], V[:j], M[:j], K[:j], lengths


@njit(cache=True)
def pieces(c, off, row, longest):
    """The straight pieces of lines, none longer than `longest` metres, with the row they belong to."""
    n = 0
    for rnd in range(2):
        if rnd: out, who = np.empty((n, 4), np.uint32), np.empty(n, np.int32); n = 0
        for k in range(len(off) - 1):
            for i in range(off[k], off[k + 1] - 1):
                x0, y0 = geo.merc(c[i, 0], c[i, 1]); x1, y1 = geo.merc(c[i + 1, 0], c[i + 1, 1]); L = np.hypot(x1 - x0, y1 - y0) * geo.metres((y0 + y1) / 2)
                if not L > 0 or abs(x1 - x0) > 2**30: continue
                m = int(L / longest) + 1
                for q in range(m):
                    if rnd:
                        out[n, 0], out[n, 1] = np.uint32(x0 + q / m * (x1 - x0)), np.uint32(y0 + q / m * (y1 - y0)); out[n, 2], out[n, 3] = np.uint32(x0 + (q + 1) / m * (x1 - x0)), np.uint32(y0 + (q + 1) / m * (y1 - y0)); who[n] = k if len(row) == 0 else row[k]
                    n += 1
    return out, who


@njit(cache=True)
def same_road(a, b, name, ref):
    """Whether the names of two rows allow that they are one road: 2 they say so, 1 they say nothing, 0 they differ."""
    if (name[a] and name[a] == name[b]) or (ref[a] and ref[a] == ref[b]): return 2
    return 0 if (name[a] and name[b]) or (ref[a] and ref[b]) else 1


@njit(cache=True)
def once(X, Y, U, V, R, P, Q, src, tier, ramp, sense, pairs, wide, name, ref, reach, reach_wide, far_reach, on_top, angle):
    """For each point, attribute and one of two reaches (the usual, and far_reach for everything): the share of it that counts, 0 to 1. R and Q: the row of each point and piece. src is also the order of the sources."""
    out = np.ones((len(X), tier.shape[1], 2), np.float32)
    if not len(P): return out
    shift, cell, who, slot = geo.grid(Y, P, far_reach); mine = np.empty(24, np.int32)
    for j in range(len(X)):
        r = R[j]; x, y = float(X[j]), float(Y[j]); u = geo.metres(y); d = geo.turn(float(U[j]), float(V[j])); cx, cy = np.int64(X[j]) >> shift, np.int64(Y[j]) >> shift; n = 0
        half = np.zeros(tier.shape[1], np.bool_)
        for a in range(tier.shape[1]):
            if tier[r, a] < 0: out[j, a, :] = 0
        for ay in range(max(0, cy - 1), cy + 2):
            for ax in range(max(0, cx - 1), cx + 2):
                i = geo.first(cell, slot, ax, ay); c = cell[i] if i >= 0 else np.uint64(0)
                while 0 <= i < len(cell) and cell[i] == c:
                    p = who[i]; i += 1; o = Q[p]
                    if o == r or ramp[o] != ramp[r]: continue
                    x0, y0, x1, y1 = float(P[p, 0]), float(P[p, 1]), float(P[p, 2]), float(P[p, 3]); m = geo.away(x, y, d, u, x0, y0, x1, y1, angle)
                    if m > far_reach: continue
                    if src[o] != src[r]:
                        near = m <= (reach_wide if wide[o] or wide[r] else reach)
                        for a in range(tier.shape[1]):
                            s, t = tier[r, a], tier[o, a]
                            if s < 0 or t < 0 or not ((t == s and src[o] < src[r]) or (t == 0 and s > 0)): continue
                            out[j, a, 1] = 0
                            if near: out[j, a, 0] = 0
                        continue
                    dx, dy = x1 - x0, y1 - y0; q = dx * dx + dy * dy; f = ((x - x0) * dx + (y - y0) * dy) / q if q > 0 else 0.0
                    if m <= on_top and 0 < f < 1:
                        new = n < len(mine)
                        for k in range(n):
                            if mine[k] == o: new = False
                        if new: mine[n] = o; n += 1
                    elif pairs[r] and m <= reach_wide and sense[r] != 0 and sense[o] != 0:
                        named = same_road(r, o, name, ref); known = abs(sense[r]) == 1 and abs(sense[o]) == 1
                        if named == 2 and not known or named and known and (float(U[j]) * dx + float(V[j]) * dy) * sense[r] * sense[o] < 0:
                            for a in range(tier.shape[1]):
                                s, t = tier[r, a], tier[o, a]
                                if s < 0 or t < 0: continue
                                if t == s: half[a] = True
                                elif t < s: out[j, a, :] = 0
        for a in range(tier.shape[1]):
            if tier[r, a] < 0: continue
            same = 1
            for k in range(n):
                t = tier[mine[k], a]
                if t == tier[r, a]: same += 1
                elif 0 <= t < tier[r, a]: out[j, a, :] = 0
            out[j, a, :] /= same
            if half[a] and same == 1: out[j, a, :] /= 2
    return out


PLACES = {"au_ga_national_roads_attributes": "'AU-' || county"}  # one file for the country, and SQL for the state of a row


def country(area):
    return {"GB": "UK"}.get(area[:2], area[:2])


def unit(area):
    """What is measured in one go: a country, or a state of the United States, whose sources all have a file for each state."""
    return area if country(area) == "US" else country(area)


def sources():
    """{source: (tables, state)} of everything converted that has one of the attributes, or may have it in `extra`. `extra` does not count where the source has a table of attributes, also if that one is not in this folder:
    the site measures only what its page lists, and a table that a person left out would come back unchecked from the other table's `extra`."""
    cat, blocked, out = lines.catalogue(), coverage.access_blocked(), {}
    for d in sorted(p for p in lines.DATA.iterdir() if p.is_dir() and not p.name.startswith(".")):
        s = d.name
        if s not in cat or not coverage.converted(s) or not (d / "source.json").exists(): continue
        state = coverage.state(cat[s], blocked)
        if state not in ("open", "apart", "held"): continue
        own = lines.files(s, "road_attributes"); twin = SAME_DATA.get(s, f"{s}_attributes")
        if own: out[s] = (["road_attributes"], state)
        elif not (twin in cat and (coverage.converted(twin) or lines.files(twin, "road_attributes"))): out[s] = ([t for t in ("speed_limits", "traffic") if lines.files(s, t)], state)
    return out


def places(source, table):
    return sorted({pathlib.Path(f).stem for f in lines.files(source, table)})


def other_side(source):
    return " and ".join(f"not coalesce({k['rows']}, false)" for k in yaml.safe_load((ROOT / "rst/release_known.yaml").read_text())["other_side"] if k["source"] == source) or "true"


def road_per_line(source):
    """SQL: half for a row that holds both carriageways of a divided road. Pairs of one-way lines are found by once()."""
    return " * ".join(f"if(coalesce({k['rows']}, false), {float(k['share'])}, 1)" for k in yaml.safe_load((ROOT / "rst/release_known.yaml").read_text()).get("drawn_twice", []) if k["source"] == source and "rows" in k) or "1"


def select(con, source, table, files, taken=()):
    """SQL for the rows that count, with 1 (real), 2 (filled in) or 3 (only a class, for widths) for each attribute; None if the table has none of them. taken: (attribute, SQL) for rows that have it from another table."""
    src = f"read_parquet({files!r}, union_by_name=true)"; cols = {r[0] for r in con.execute(f"describe select * from {src}").fetchall()}; col = lambda c, t="varchar": f"{c}::{t}" if c in cols else f"null::{t}"
    codes = {}
    if table == "road_attributes":
        for name in THEMES:
            there = lambda c: f"({c} is not null and not list_contains(flags, '{name}_doubtful')" + (" and surface <> 'other')" if c == "surface" else ")"); base = lambda c: c.removesuffix("_m"); own = [c for c in OF_ROAD[name] if c in cols]
            real, some = (" or ".join(f"({there(c)}{more(base(c))})" for c in own) or "false" for more in (lambda b: f" and not list_has_any(flags, ['{b}_one_value', '{b}_suspected_default'])", lambda b: ""))
            only_class = f"when {A.WIDTH_CLASS} is not null and {A.WIDTH_CLASS} <> 'unknown' then 3 " if name == "width" and "extra" in cols else ""
            codes[name] = f"case when {real} then 1 {only_class}when {some} then 2 else 0 end"
    elif "extra" in cols:
        value = {n: f"(case when lower({e}) in {A.NOT_KNOWN} then null else {e} end)" for n, e in (("surface", A.SURFACE), ("lanes", A.LANES), ("width", A.WIDTH))}
        got = con.execute(f"select {', '.join(f'count({v})' for v in value.values())} from {src}").fetchone()
        for (n, v), k in zip(value.items(), got):
            top = con.execute(f"select max(m) / nullif(sum(m), 0) from (select {v} v, sum(length_m) m from {src} where {v} is not null group by 1)").fetchone()[0] if k else None
            codes[n] = f"case when {v} is null then 0 else {2 if top is not None and top >= A.ONE_VALUE else 1} end" if k else "0"
        kind = f"(case when lower({A.WIDTH_CLASS}) in {A.NOT_KNOWN} then null else {A.WIDTH_CLASS} end)"
        if con.execute(f"select count({kind}) from {src}").fetchone()[0]: codes["width"] = f"case when ({codes['width']}) = 1 then 1 when {kind} is not null then 3 else {codes['width']} end"
    for n, sql in taken:
        if codes.get(n, "0") != "0": codes[n] = f"case when coalesce({sql}, false) then 0 else {codes[n]} end"
    if not codes or all(c == "0" for c in codes.values()): return None
    long = f"coalesce({col('length_source_m', 'double')}, {col('length_m', 'double')}, 0)" if table == "road_attributes" else f"coalesce({col('length_m', 'double')}, {col('length_source_m', 'double')}, 0)"
    if (part := road_per_line(source)) != "1" and table == "road_attributes": long = f"{long} * {part}"
    where = f"not list_has_any(flags, {NO_ROAD!r}) and coalesce({col('road_type')}, '') not in ('non_inventory_direction', 'unbuilt') and coalesce({col('functional_class')}, '') not in {OFF_ROAD!r} and {other_side(source)}{lines.stays(source, table)}"
    where += " and applies_when is null" if "applies_when" in cols else ""
    line = "case when geometry is not null and ST_GeometryType(geometry)::varchar like '%LINE%' then ST_AsWKB(ST_Simplify(ST_GeomFromWKB(ST_AsWKB(ST_Force2D(geometry))), 0.00002)) end" if "geometry" in cols else "null::blob"
    one_way = f"case when {col('direction')} = 'forward' then 1 when {col('direction')} = 'backward' then -1 when {col('direction')} = 'one_way' or {col('road_type')} = 'one_way' then 2 when coalesce({col('direction')}, 'unknown') = 'unknown' and coalesce({col('road_type')}, '') <> 'two_way' then 3 else 0 end"
    text = lambda c: f"case when nullif(trim({col(c)}), '') is null then 0 else hash(lower(trim({col(c)}))) end"
    return f"""select * from (select {PLACES.get(source, "area")} area, ({long})::float m, {', '.join(f'({codes[n]})::tinyint {n}' for n in THEMES)}, (coalesce({col('road_type')}, '') in ('ramp') or coalesce({col('functional_class')}, '') = 'ramp') ramp, ({one_way})::tinyint sense,
        coalesce({col('functional_class')}, '') in {WIDE!r} wide, {text('road_name')}::ubigint name_, {text('road_ref')}::ubigint ref_, {line} g, {"ST_XMin(geometry), ST_XMax(geometry)" if "geometry" in cols else "null::double, null::double"}, from {src} where {where}) t(area, m, {', '.join(THEMES)}, ramp, sense, wide, name_, ref_, g, x0, x1) where surface + lanes + width > 0"""


def measure(con, land, found):
    """Rows for areas/attributes.csv of one unit. found: {source: (tables, state)}."""
    size, on, count = {}, [(s, *has) for s, has in NO_LINES.items() if s in found], {}
    for s, (tables, state) in found.items():
        if land in DRAWN_COARSELY.get(s, ()): continue
        for t in tables:
            files = [f for f in lines.files(s, t) if unit(pathlib.Path(f).stem) == land]; sql = files and select(con, s, t, files, [(n, q) for o, n, q in on if o != s])
            if sql: *size[s, t], count[s, t] = *con.execute(f"select coalesce(sum(m), 0), coalesce(sum(m) filter (sense <> 3) / nullif(sum(m), 0), 0) >= 0.5 from ({sql})").fetchone(), sql, con.execute(f"select count(*) from ({sql})").fetchone()[0]
    for s, (tables, _) in found.items():  # limits and traffic of the same sections, and no line to see it by (Japan's road census): the longer table only
        both = sorted((k for k in size if k[0] == s), key=lambda k: -size[k][0])
        if len(both) > 1 and not any(con.execute(f"select count(g) from ({size[k][2]})").fetchone()[0] for k in both):
            for k in both[1:]: del size[k]
    names = sorted((k for k in size if size[k][0] > 0), key=lambda k: ({"open": 0}.get(found[k[0]][1], 1), not size[k][1], k[0] in hpms_years.FILLS, k[0] == hpms_years.ATTRIBUTES["2016"], -size[k][0])); km, was, drawn = {}, {}, set()
    if not names: return []
    marked = {k: con.execute(f"select count(*) from read_parquet({[f for f in lines.files(*k) if unit(pathlib.Path(f).stem) == land]!r}, union_by_name=true) where list_contains(flags, 'non_inventory_direction')").fetchone()[0] > 0 or other_side(k[0]) != "true" for k in names}
    strips = max(1, round(sum(count[k] for k in names) / ROWS_AT_ONCE)); big = max(names, key=count.get)  # strips from west to east, so that a large country fits into the memory
    cuts = con.execute(f"select quantile_cont(x0, {[i / strips for i in range(1, strips)]!r}) from ({size[big][2]})").fetchone()[0] if strips > 1 else []
    for west, east in zip([-1000.0, *cuts], [*cuts, 1000.0]): strip(con, names, size, found, marked, west, east, km, was, drawn)
    out = []
    for i, (s, t) in enumerate(names):
        for spot in sorted({k[1] for k in was if k[0] == i}):
            for a, theme in enumerate(THEMES):
                alone = len({k[0] for k in was if k[2] == a}) == 1; line = (i, spot) in drawn
                for kind, keys in (("mixed", [(q, 0) for q in (OPEN_REAL, APART, HELD)]), ("default", [(OPEN_FILLED, 0)]), ("class", [(OPEN_CLASS, 0)]), ("ramp", [(q, 1) for q in range(5)])):
                    full = sum(was.get((i, spot, a, *q), 0) for q in keys) / 1000; got, less = (sum(km[i, spot, a, *q][e] for q in keys if (i, spot, a, *q) in km) / 1000 for e in range(2))
                    if round(full) == 0: continue
                    note = [f"{full:,.0f} km with a value"] + [f"{less:,.0f} if 50 m counted as beside"] * (round(less) != round(got)) + [f"from `extra` of {t}"] * (t != "road_attributes") + ["sections without a line"] * (not line) + [f"without the roads of `{o}`" for o, n, _ in on if o != s and n == theme]
                    out.append({"country": country(spot), "area": spot, "theme": theme, "class": "track" if s in TRACKS_ONLY and kind == "mixed" else kind, "source": s, "km": round(got), "basis": "measured", "overlap": "none" if alone else "subtracted" if line or s in NO_LINES else "unknown", "note": "; ".join(note)})
    return out


def strip(con, names, size, found, marked, west, east, km, was, seen):
    """Adds the metres between two longitudes to was {(source, area, attribute, order, ramp): with a value} and km {the same: [that count, that count if 50 m are beside]}."""
    rows, P, Q, points, n, spots = collections.defaultdict(list), [], [], [], 0, {}
    edge = [geo.merc(min(180.0, max(-180.0, float(v))), 0.0)[0] for v in (west, east)]
    for i, (s, t) in enumerate(names):
        state = found[s][1]; tier_of = np.array([-1, OPEN_REAL, OPEN_FILLED, OPEN_CLASS] if state == "open" else [-1, own := APART if state == "apart" else HELD, -1, own], np.int8)
        for d in con.cursor().sql(f"select * from ({size[s, t][2]}) where {'g is null or' if west == -1000 else 'g is not null and'} (x1 >= {west - 0.002} and x0 < {east + 0.002})").to_arrow_reader(200_000):
            k = len(d)
            if not k: continue
            get = lambda c: d[c].to_numpy(zero_copy_only=False)
            here = np.array([spots.setdefault(a, len(spots)) for a in d["area"].to_pylist()], np.int16)
            for c, v in (("src", np.full(k, i, np.int16)), ("tier", np.column_stack([tier_of[get(a)] for a in THEMES])), ("ramp", get("ramp").astype(bool)), ("sense", get("sense")), ("pairs", np.full(k, not marked[s, t])), ("wide", get("wide").astype(bool) | np.isin(get("sense"), (1, -1, 2))),
                         ("name", get("name_")), ("ref", get("ref_")), ("area", here), ("m", get("m"))): rows[c].append(v)
            g = shapely.from_wkb(get("g")); at = np.flatnonzero(~shapely.is_missing(g) & ~shapely.is_empty(g)); drawn = np.zeros(k)
            if len(at):
                part, own = shapely.get_parts(g[at], return_index=True); own = at[own]; c, (off,) = shapely.to_ragged_array(part)[1:]; off = off.astype(np.int64)
                x, y, u, v, m, w, lengths = walk(c, off, STEP); drawn = np.bincount(own, weights=lengths, minlength=k); r = own[w]; m = (m * get("m")[r] / drawn[r]).astype(np.float32)
                keep = (x >= edge[0]) & (x < edge[1]); points.append(tuple(z[keep] for z in (x, y, u, v, m, (r + n).astype(np.int32)))); p, q = pieces(c, off, (own + n).astype(np.int32), 1000.0); P.append(p); Q.append(q)
            rows["drawn"].append(drawn > 0); n += k
    if not n: return
    T = {c: np.concatenate(v) for c, v in rows.items()}; rows.clear(); spot = {v: k for k, v in spots.items()}; shape = (len(names), len(spots), 5, 2)
    seen |= {(int(a), spot[b]) for a, b in {*zip(T["src"][T["drawn"]].tolist(), T["area"][T["drawn"]].tolist())}}
    def add(r, m, w):
        for a in range(len(THEMES)):
            on = np.flatnonzero(T["tier"][r, a] >= 0); k = r[on]; at = np.ravel_multi_index((T["src"][k], T["area"][k], T["tier"][k, a], T["ramp"][k].astype(int)), shape)
            full, *got = (np.bincount(at, weights=z, minlength=np.prod(shape)) for z in (m[on], m[on] * w[on, a, 0], m[on] * w[on, a, 1]))
            for j in np.flatnonzero(full):
                i, b, q, e = (int(z) for z in np.unravel_index(j, shape)); key = (i, spot[b], a, q, e); was[key] = was.get(key, 0) + full[j]; km[key] = km.get(key, np.zeros(2)) + [got[0][j], got[1][j]]
    none = np.flatnonzero(~T["drawn"]); add(none, T["m"][none].astype(float), np.ones((len(none), len(THEMES), 2)))  # sections without a line: counted whole
    if not points: return
    P, Q = np.concatenate(P), np.concatenate(Q); key = (((P[:, 1].astype(np.uint64) + P[:, 3]) >> 21) << 12 | ((P[:, 0].astype(np.uint64) + P[:, 2]) >> 21)).astype(np.uint32); order = np.argsort(key, kind="stable"); S = (key[order], P[order], Q[order]); del P, Q, key, order
    X, Y, U, V, M, R = (np.concatenate(z) for z in zip(*points)); points.clear(); block = ((Y >> 23).astype(np.uint32) << 9 | (X >> 23)); order = np.argsort(block, kind="stable"); X, Y, U, V, M, R, block = (z[order] for z in (X, Y, U, V, M, R, block)); cut = np.flatnonzero(np.r_[True, block[1:] != block[:-1], True])
    for a, b in zip(cut[:-1], cut[1:]):
        while lines.QUIET.exists(): time.sleep(20)
        p, q = match.strokes_near(S, X[a:b], Y[a:b])
        add(R[a:b], M[a:b].astype(float), once(X[a:b], Y[a:b], U[a:b], V[a:b], R[a:b], p, q, T["src"], T["tier"], T["ramp"], T["sense"], T["pairs"], T["wide"], T["name"], T["ref"], REACH, REACH_WIDE, FAR, ON_TOP, ANGLE))


def main(only):
    con = duckdb.connect(config={"geometry_minimum_shredding_size": -1}); tmp = pathlib.Path(os.environ.get("RST_TMP", lines.DATA.parent / "tmp")); found = sources()
    con.execute(f"load spatial; set threads=2; set memory_limit='1500MB'; set preserve_insertion_order=false; set temp_directory='{tmp}'; set geometry_always_xy=true; set enable_progress_bar=false")
    lands = sorted({unit(a) for s, (tables, _) in found.items() for t in tables for a in places(s, t)}); rows = [r for r in coverage.rows(FILE.name) if r["country"] not in only and r["area"] not in only] if only and FILE.exists() else []
    for land in [x for x in lands if not only or x in only or country(x) in only]:
        while lines.QUIET.exists(): time.sleep(20)
        t = time.time(); got = measure(con, land, {s: v for s, v in found.items() if any(unit(a) == land for x in v[0] for a in places(s, x))}); rows += got
        if got: print(land, ", ".join(f"{th} {c} {n:,}" for th in THEMES for c in ("mixed", "class", "track", "default", "ramp") if (n := sum(r["km"] for r in got if (r["theme"], r["class"]) == (th, c)))), round(time.time() - t), "s", flush=True)
        write(rows)
    print(len(rows), "rows in", FILE)


def write(rows):
    with open(FILE.with_suffix(".part"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(coverage.rows("coverage.csv")[0]), lineterminator="\n"); w.writeheader()
        w.writerows(sorted(rows, key=lambda r: (r["country"], r["area"], r["theme"], r["class"] == "ramp", r["class"], -int(r["km"]), r["source"])))
    FILE.with_suffix(".part").replace(FILE)


if __name__ == "__main__": main(sys.argv[1:])
