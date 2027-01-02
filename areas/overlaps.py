"""Which two tables of ours describe the same roads, on how many km, and do they say the same? For the rules `superseded_by` (rst/editions.py).

uv run --no-project --with duckdb,pyyaml,numpy,numba,shapely,pyarrow python areas/overlaps.py LT NL US-CO    these countries or states
    without a name: every place with a table that rst/release_third_batch.csv does not take
Writes areas/overlaps.csv, one row for each pair of tables and attribute, in both directions: a's roads, held against b's.

How: a point every 100 m along a's lines, and b's nearest line within 25 m (40 m on motorways and where a line has one direction) that runs the same way within 30 degrees. Where both know their direction, the other side of the road does not count. Ramps are only held against ramps. Rows that no edition has, such as Missouri's limits of HPMS 2025, are left out (rst/release_known.yaml).
`real` leaves out what map/lines.py and rst/attributes.py call a default, modelled or doubtful, on either side.
Several rows of b on that place (up to 1.5 m farther) count as one, and they agree if one of them does, so the shares are rather too high than too low where a table has rows for both directions.
`near` in the CSV is the share of the km that lie within 10 m: the lower it is, the more of the pairs may be a road beside the road; `equal_near` is the agreement on these alone, and `ratio` the median of b's number over a's there: 2 or 0.5 says that one of them counts one direction.
Surface is compared as paved or not; `other` counts as no value. Widths are compared within 0.5 and 1 m, a class agrees if the width lies in it. Volumes agree within 10%, the second share says within 25%; the volume of one direction is doubled where the other table has both. Limits agree if they are equal, the second share says within 10 km/h."""
import collections, csv, itertools, os, pathlib, sys, time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "areas")]
import attribute_measure as M  # noqa: E402  sets the paths for the next ones
import duckdb, numpy as np, shapely  # noqa: E402
from numba import njit  # noqa: E402
import geo, lines, match  # noqa: E402
import rst  # noqa: E402, F401  GDAL asks no host by itself (rst/offline.py)

FILE = ROOT / "areas" / "overlaps.csv"
TABLES = ("road_attributes", "speed_limits", "traffic")
PAVED = ("asphalt", "concrete", "chipseal", "paving_stones", "sett", "metal", "wood", "paved")
UNPAVED = ("compacted", "gravel", "dirt", "unpaved")
VALUES = {"road_attributes": ("surface", "lanes", "lanes_one_direction", "carriageway_width_m", "paved_width_m", "road_width_m", "width_unspecified_m", "width_class"), "speed_limits": ("limit",), "traffic": ("volume",)}
WIDTHS, LANES = VALUES["road_attributes"][3:], VALUES["road_attributes"][1:3]
HEAD = ["place", "table", "a", "b", "attribute_a", "attribute_b", "km_a", "km_shared", "share_of_a", "near", "equal", "nearly", "equal_near", "ratio", "km_real", "equal_real", "year_a", "year_b", "a_in_edition", "b_in_edition"]
CLOSE, TIE, SLOTS = 10.0, 1.5, 8


@njit(cache=True)
def beside(X, Y, U, V, R, P, Q, ramp_a, ramp_b, sense_a, sense_b, wide_a, wide_b, reach, reach_wide, tie, angle, slots):
    """For each point: metres to b's nearest line that may be the same road (1e12: none), and the rows of b that lie there."""
    far = np.full(len(X), 1e12); rows = np.full((len(X), slots), -1, np.int32)
    if not len(P): return far, rows
    shift, cell, who, slot = geo.grid(Y, P, reach_wide)
    for j in range(len(X)):
        r = R[j]; x, y = float(X[j]), float(Y[j]); u = geo.metres(y); d = geo.turn(float(U[j]), float(V[j])); cx, cy = np.int64(X[j]) >> shift, np.int64(Y[j]) >> shift
        for rnd in range(2):
            n = 0; most = far[j] + tie if rnd else 1e12
            if rnd and far[j] > 1e11: break
            for ay in range(max(0, cy - 1), cy + 2):
                for ax in range(max(0, cx - 1), cx + 2):
                    i = geo.first(cell, slot, ax, ay); c = cell[i] if i >= 0 else np.uint64(0)
                    while 0 <= i < len(cell) and cell[i] == c:
                        p = who[i]; i += 1; o = Q[p]
                        if ramp_a[r] != ramp_b[o]: continue
                        x0, y0, x1, y1 = float(P[p, 0]), float(P[p, 1]), float(P[p, 2]), float(P[p, 3]); m = geo.away(x, y, d, u, x0, y0, x1, y1, angle)
                        if m > (reach_wide if wide_a[r] or wide_b[o] else reach) or m > most: continue
                        if abs(sense_a[r]) == 1 and abs(sense_b[o]) == 1 and (float(U[j]) * (x1 - x0) + float(V[j]) * (y1 - y0)) * sense_a[r] * sense_b[o] < 0: continue
                        if not rnd:
                            if m < far[j]: far[j] = m
                            continue
                        new = n < slots
                        for k in range(n):
                            if rows[j, k] == o: new = False
                        if new: rows[j, n] = o; n += 1
    return far, rows


def reader(con, source, table, files, which="true"):
    """SQL: one row for each stretch, with its values as numbers, whether each is filled in, and its line."""
    src = f"read_parquet({files!r}, union_by_name=true, filename=true)"; cols = {r[0] for r in con.execute(f"describe select * from {src}").fetchall()}; col = lambda c, t="varchar": f"{c}::{t}" if c in cols else f"null::{t}"
    x = lambda k, t="varchar": f"try_cast(json_extract_string(extra, '$.{k}') as {t})" if "extra" in cols else f"null::{t}"
    flag = lambda *names: f"list_has_any(flags, {list(names)!r})"
    if table == "road_attributes":
        both = f"coalesce({col('lanes', 'float')}, {col('lanes_forward', 'float')} + {col('lanes_backward', 'float')})"
        value = {"surface": f"case when {col('surface')} in {PAVED!r} then 1 when {col('surface')} in {UNPAVED!r} then 2 end", "lanes": f"case when not {flag('lanes_directions_not_stated')} then {both} end", "lanes_one_direction": col("lanes_one_direction", "float"), **{w: col(w, "float") for w in WIDTHS[:-1]}, "width_class": x("width_from_m", "float")}
        base = lambda n: n.removesuffix("_m"); filled = {n: flag(f"{base(n)}_one_value", f"{base(n)}_suspected_default", f"{base(n)}_doubtful") for n in value}
        filled["lanes"] = flag("lanes_one_value", "lanes_suspected_default", "lanes_doubtful", "lanes_forward_one_value", "lanes_backward_one_value")
    elif table == "speed_limits":
        value = {"limit": f"case when speed_limit_unit = 'mph' then speed_limit * 1.609344 else speed_limit_kmh end"}; filled = {"limit": f"({lines.kind(source)}) > 2 or " + flag("may_be_general_limit")}
    else: value = {"volume": "aadt"}; filled = {"volume": f"coalesce(basis, '') in ('modelled', 'estimated', 'estimate') or {flag('given_to_group', 'suspected_class_default', 'estimated')}"}
    sense = f"case when {col('direction')} = 'forward' then 1 when {col('direction')} = 'backward' then -1 when {col('direction')} = 'one_way' or {col('road_type')} = 'one_way' then 2 else 0 end"
    where = f"({which}) and geometry is not null and ST_GeometryType(geometry)::varchar like '%LINE%' and not list_has_any(flags, {M.NO_ROAD!r}) and coalesce({col('road_type')}, '') not in ('non_inventory_direction', 'unbuilt') and coalesce({col('functional_class')}, '') <> 'walking_and_cycling' and {M.other_side(source)}{lines.stays(source, table)}" + (" and applies_when is null" if "applies_when" in cols else "")
    names = VALUES[table]; tail = ", ".join(f"({value[n]})::float v{i}, ({filled[n]})::boolean f{i}" for i, n in enumerate(names)); top = x("width_to_m", "float") if table == "road_attributes" else "null::float"
    return f"""select * from (select {tail}, coalesce({top}, 1e9)::float top, (coalesce({col('road_type')}, '') = 'ramp' or coalesce({col('functional_class')}, '') = 'ramp') ramp, ({sense})::tinyint sense, coalesce({col('functional_class')}, '') in {M.WIDE!r} wide,
        ({col('direction')} = 'both' or {col('road_type')} = 'two_way') is true whole, {col('year', 'integer')} y, source_record_id id, ST_AsWKB(ST_Simplify(ST_GeomFromWKB(ST_AsWKB(ST_Force2D(geometry))), 0.00002)) g from {src} where {where}) where {' or '.join(f'v{i} is not null' for i in range(len(names)))}"""


def rows(path): return "read_parquet('" + str(path).replace("'", "''") + "')"


def connect():
    con = duckdb.connect(config={"geometry_minimum_shredding_size": -1}); tmp = pathlib.Path(os.environ.get("RST_TMP", lines.DATA.parent / "tmp")); con.execute(f"load spatial; set threads=2; set memory_limit='2GB'; set temp_directory='{tmp}'; set geometry_always_xy=true; set enable_progress_bar=false")
    return con


def load(con, source, table, land):
    files = [f for f in lines.files(source, table) if M.unit(pathlib.Path(f).stem) == land]
    return one(con, source, table, files) if files else None


def one(con, source, table, files, which="true"):
    """The rows of these files that fit `which`, ready to be held against others."""
    try: sql = reader(con, source, table, files if isinstance(files, list) else [str(files)], which); got = con.sql(sql).to_arrow_table()
    except duckdb.BinderException as e:
        if "geometry" not in str(e): raise
        return None  # sections without a line
    if not len(got): return None
    g = shapely.from_wkb(got["g"].to_numpy(zero_copy_only=False)); at = np.flatnonzero(~shapely.is_missing(g) & ~shapely.is_empty(g)); part, own = shapely.get_parts(g[at], return_index=True); own = at[own]
    c, (off,) = shapely.to_ragged_array(part)[1:]; off = off.astype(np.int64); x, y, u, v, m, w, _ = M.walk(c, off, M.STEP); p, q = M.pieces(c, off, own.astype(np.int32), 1000.0)
    key = (((p[:, 1].astype(np.uint64) + p[:, 3]) >> 21) << 12 | ((p[:, 0].astype(np.uint64) + p[:, 2]) >> 21)).astype(np.uint32); order = np.argsort(key, kind="stable"); block = (y >> 23).astype(np.uint32) << 9 | (x >> 23); by = np.argsort(block, kind="stable")
    col = lambda n: got[n].to_numpy(zero_copy_only=False); n = len(VALUES[table]); years = col("y"); years = years[~np.isnan(years.astype(float))] if len(years) else years
    sense = col("sense").astype(np.int8)
    return {"id": got["id"].to_pylist(), "v": np.column_stack([col(f"v{i}").astype(np.float32) for i in range(n)]), "f": np.column_stack([np.asarray([bool(z) for z in col(f"f{i}")]) for i in range(n)]), "top": col("top").astype(np.float32), "ramp": col("ramp").astype(bool), "whole": col("whole").astype(bool), "sense": sense, "wide": col("wide").astype(bool) | (sense != 0),
            "S": (key[order], p[order], q[order]), "points": tuple(z[by] for z in (x, y, u, v, m, own[w].astype(np.int32))), "block": block[by], "year": f"{int(years.min())}-{int(years.max())}" if len(years) and years.min() != years.max() else str(int(years[0])) if len(years) else ""}


def compare(A, B, table):
    """[(attribute of a, of b, km of a with a value, km where both have one, km of these within 10 m, equal, nearly, km real on both sides, equal of these, equal within 10 m, median of b / a within 10 m)]"""
    names = VALUES[table]; s = collections.defaultdict(lambda: np.zeros(7)); q = collections.defaultdict(list); X, Y, U, V, Mt, R = A["points"]; cut = np.flatnonzero(np.r_[True, A["block"][1:] != A["block"][:-1], True])
    for i, j in zip(cut[:-1], cut[1:]):
        while lines.QUIET.exists(): time.sleep(20)
        P, Q = match.strokes_near(B["S"], X[i:j], Y[i:j]); far, rows = beside(X[i:j], Y[i:j], U[i:j], V[i:j], R[i:j], P, Q, A["ramp"], B["ramp"], A["sense"], B["sense"], A["wide"], B["wide"], M.REACH, M.REACH_WIDE, TIE, M.ANGLE, SLOTS)
        k = np.flatnonzero(far < 1e11)
        if not len(k): continue
        r, m, o, close = R[i:j][k], Mt[i:j][k].astype(float), rows[k], far[k] <= CLOSE; there = o >= 0
        for a, b in itertools.product(range(len(names)), repeat=2):
            if a != b and not any(names[a] in k and names[b] in k for k in (WIDTHS, LANES)): continue
            va, vb = A["v"][r, a][:, None], np.where(there, B["v"][o, b], np.nan); has = ~np.isnan(vb); both = ~np.isnan(va[:, 0]) & has.any(1)
            if not both.any(): continue
            ca, cb = names[a] == "width_class", names[b] == "width_class"
            if table == "traffic": va, vb = va * np.where((A["sense"][r] != 0)[:, None] & np.where(there, B["whole"][o], False).any(1)[:, None], 2, 1), vb * np.where(np.where(there, B["sense"][o] != 0, False) & A["whole"][r][:, None], 2, 1)
            if ca and cb: eq = near = has & (np.abs(va - vb) < 0.01)
            elif ca or cb: value, low, high = (vb, va, A["top"][r][:, None]) if ca else (va, vb, np.where(there, B["top"][o], np.nan)); eq, near = has & (value >= low) & (value <= high), has & (value >= low - 0.5) & (value <= high + 0.5)
            else:
                d = np.abs(va - vb); most = np.maximum(np.abs(va), np.abs(vb)); lo, hi = {"road_attributes": (0.5, 1.0) if names[a] in WIDTHS else (0.01, 1.0), "speed_limits": (1.0, 10.5), "traffic": (0.1 * most, 0.25 * most)}[table]; eq, near = has & (d <= lo + 1e-3), has & (d <= hi + 1e-3)
            real = both & ~A["f"][r, a] & (has & ~np.where(there, B["f"][o, b], True)).any(1); eq, near = eq.any(1), near.any(1)
            s[a, b] += [m[both].sum(), m[both & close].sum(), m[both & eq].sum(), m[both & near].sum(), m[real].sum(), m[real & eq].sum(), m[both & close & eq].sum()]
            if not (ca or cb or names[a] == "surface"):
                with np.errstate(all="ignore"): w = np.nanmax(vb, axis=1, initial=-1, where=has) / va[:, 0]
                w = w[both & close & (w > 0)]; q[a, b].append(w[:: max(1, len(w) // 2000)])
    has = lambda a: Mt[~np.isnan(A["v"][R, a])].astype(float).sum()
    mid = lambda k: float(np.median(np.concatenate(q[k]))) if k in q and sum(map(len, q[k])) else None
    return [(names[a], names[b], has(a), *v, mid((a, b))) for (a, b), v in sorted(s.items())]


def edition():
    with open(ROOT / "rst/release_third_batch.csv", newline="", encoding="utf-8") as f: return {r["source"] for r in csv.DictReader(f) if r["take"] == "yes"}


def main(only, all_pairs):
    con = connect(); taken = edition(); years = [set(y.values()) for y in (*lines.hpms_years.SOURCES.values(), lines.hpms_years.ATTRIBUTES)]; here = collections.defaultdict(lambda: collections.defaultdict(set))
    for d in lines.DATA.iterdir():
        if not d.is_dir() or d.name.startswith("."): continue
        for t in TABLES:
            for f in lines.files(d.name, t): here[M.unit(pathlib.Path(f).stem), t][d.name].add(pathlib.Path(f).stem)
    old = []
    if FILE.exists() and only:
        with open(FILE, newline="", encoding="utf-8") as f: old = [r for r in csv.DictReader(f) if r["place"] not in only]
    beside_ = lambda p, q: any(x == y or x.startswith(y + "-") or y.startswith(x + "-") for x in p for y in q)  # DE-BY and DE-BE have no road in common, DE and DE-BY may
    share = lambda x, y: f"{x / y:.3f}" if y else ""
    for (land, t), names in sorted(here.items()):
        pairs = [(a, b) for a, b in itertools.combinations(sorted(names), 2) if (all_pairs or not (a in taken and b in taken)) and beside_(names[a], names[b]) and not any({a, b} <= y for y in years)]  # rst/hpms_years.csv rules the years of HPMS
        if not pairs or only and land not in only: continue
        t0 = time.time(); held = {}
        for a, b in pairs:
            for s in (a, b):
                if s not in held: held[s] = load(con, s, t, land)
            for q in list(held):
                if not any(q in p for p in pairs[pairs.index((a, b)):]): del held[q]
            for p, q in ((a, b), (b, a)):
                if held.get(p) is None or held.get(q) is None: continue
                for x, y, km_a, km, close, eq, near, real, eq_r, eq_c, ratio in compare(held[p], held[q], t):
                    if km < 500: continue
                    old.append(dict(zip(HEAD, [land, t, p, q, x, y, round(km_a / 1000), round(km / 1000, 1), share(km, km_a), share(close, km), share(eq, km), "" if x == "surface" else share(near, km), share(eq_c, close), "" if ratio is None else f"{ratio:.2f}", round(real / 1000, 1), share(eq_r, real), held[p]["year"], held[q]["year"], "yes" if p in taken else "no", "yes" if q in taken else "no"])))
        print(land, t, len(pairs), "pairs", round(time.time() - t0), "s", flush=True)
        with open(FILE, "w", newline="", encoding="utf-8") as f: w = csv.DictWriter(f, HEAD, lineterminator="\n"); w.writeheader(); w.writerows(sorted(old, key=lambda r: (r["place"], r["table"], r["a"], r["b"], r["attribute_a"], r["attribute_b"])))


if __name__ == "__main__": main([a for a in sys.argv[1:] if a != "--all-pairs"], "--all-pairs" in sys.argv)
