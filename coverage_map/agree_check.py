"""How far can "where both have a speed limit, do they agree?" be trusted? A random sample of the places that osm_figures.py compares, with a rule that says whether our line and the road with OpenStreetMap's limit are the same road.
Kept apart like osm_figures.py: OpenStreetMap's values stay in $AGREE_CHECK, nothing enters our totals, sources or downloads. Only counts leave it.

W="duckdb,pyyaml,numpy,numba,pandas,shapely,pyarrow,pmtiles,certifi,protego,pytz,matplotlib"
uv run --no-project --with $W python coverage_map/agree_check.py lines
uv run --no-project --with $W python coverage_map/agree_check.py points tables draw judge     (apart from lines: numba in the new processes would find areas/coverage.py)
uv run --no-project --with $W python coverage_map/agree_check.py sheets                       pictures of the places that need eyes, and of a random part of the others
uv run --no-project --with $W python coverage_map/agree_check.py figures                      after seen.csv is filled in by hand: id, verdict (right, wrong, unclear), note

Reads  $COVERAGE_MAP/{public_ids.json,public_records.json,points,overture_limits}, the tables in $RST_OUT; if there are any, $AGREE_NAMES/<area>_{ov,ways}.parquet, roads with names of a few regions
Writes $AGREE_CHECK/{strokes,rows.parquet,points,squares.parquet,sample.json,verdicts.csv,sheets,figures.json}; reads $AGREE_CHECK/seen.csv, yours

lines    our lines with a limit as in osm_figures.py, each piece with the row of the table that it comes from
points   every point where both have a value that can be compared, up to 40 m on all roads: the nearest line, how far away it is, and the nearest one with another value
tables   the agreement by country, class, kind and distance, over all points
draw     PLACES places in each stratum (the same, up to 10 km/h apart, further apart), by km; half of them by the km of each country, half in equal parts among the countries with most km and the rest
judge    the rule (verdict_of): right, or look for the places that need eyes
figures  the shares with the wrong pairs taken out, with 95% ranges. seen.csv belongs to one draw: a new edition needs new verdicts
"""
import collections, csv, json, math, os, pathlib, re, sys, time, unicodedata
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pyarrow as pa, pyarrow.parquet as pq, shapely
from numba import njit
import geo
import osm_figures as F
from match import ANGLE, DIVIDED, HOME, NEAR, WIDE, strokes_near

OUT = pathlib.Path(os.environ.get("AGREE_CHECK") or HOME / "agree-check")
NAMES = pathlib.Path(os.environ.get("AGREE_NAMES") or HOME.parent / "road-osm-tmp")
SEED, PLACES, MOST = 20261224, 500, 10  # MOST: countries that get an equal part; all others together are one more
STRATA = ("same", "near", "far")
CLASSES = ["motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "residential", "living_street"]


# ---- our lines, with their rows

def lines():
    from strokes import connect, key
    import attributes as A
    from attributes import lines as L
    con, cat, t0 = connect("2GB"), L.catalogue(), time.time(); (OUT / "tmp").mkdir(parents=True, exist_ok=True); con.execute(f"set temp_directory='{OUT}/tmp'")
    L.BESIDE.update(json.loads((HOME / "public_records.json").read_text())); xy, tag, src, own, names, files, rows, n0 = [], [], [], [], [], {}, [], 0
    for source in json.loads((HOME / "public_ids.json").read_text()):
        if (chosen := F.rows_of(con, A, cat, source)) is None: continue
        t, cols, kind, where = chosen; n = 0
        got = con.execute(f"""select least(250, greatest(1, round(case when speed_limit_unit = 'mph' then speed_limit * 1.609344 else speed_limit_kmh end)))::usmallint v, ({kind})::usmallint k,
            {"case direction when 'forward' then 2 when 'backward' then 0 else 1 end" if "direction" in cols else "1"}::usmallint w, filename::varchar f, file_row_number::integer r,
            ST_AsWKB(ST_Simplify(ST_GeomFromWKB(ST_AsWKB(ST_Force2D(geometry))), 0.00002)) g from {t} where {where}""")
        for d in got.to_arrow_reader(50_000):
            g, i = shapely.get_parts(shapely.from_wkb(d["g"].to_numpy(zero_copy_only=False)), return_index=True)
            f = np.array([files.setdefault(x, len(files)) for x in d["f"].to_pylist()], np.uint16); rows.append(pa.table({"file": f, "row": d["r"].to_numpy(), "v": d["v"].to_numpy(), "k": d["k"].to_numpy(), "w": d["w"].to_numpy()})); at = (n0 + i).astype(np.uint32); n0 += len(f)
            if not len(g): continue
            _, c, (off,) = shapely.to_ragged_array(g); off = off.astype(np.int64); p, b = geo.pieces(c, off, (d["v"].to_numpy() << 8 | d["k"].to_numpy() << 2 | d["w"].to_numpy())[i].astype(np.uint16), 1000.0); xy.append(p.copy()); tag.append(b.copy()); n += len(p)
            own.append(geo.pieces(c, off, (at & 65535).astype(np.uint16), 1000.0)[1].astype(np.uint32) | geo.pieces(c, off, (at >> 16).astype(np.uint16), 1000.0)[1].astype(np.uint32) << 16)  # a tag has 16 bits, the number of a row up to 32
        if n: src.append(np.full(n, len(names), np.uint8)); names.append(source); print(source, n, round(time.time() - t0), "s", flush=True)
    con.close(); f = OUT / "strokes"; f.mkdir(parents=True, exist_ok=True); xy = np.concatenate(xy); k = key(xy); order = np.argsort(k, kind="stable"); np.save(f / "key.npy", k[order]); np.save(f / "xy.npy", xy[order]); del xy, k
    for name, parts in (("tag", tag), ("source", src), ("row", own)): np.save(f / f"{name}.npy", np.concatenate(parts)[order])
    pq.write_table(pa.concat_tables(rows), OUT / "rows.parquet", compression="zstd"); (OUT / "sources.json").write_text(json.dumps({"sources": names, "files": list(files)})); print(len(order), "pieces of", n0, "rows", round(time.time() - t0), "s")


# ---- all points that are compared

@njit(cache=True)
def two(X, Y, D, P, value, radius, angle):
    """For each point the nearest piece as in geo.nearest, how far away it is in metres, and the nearest piece with another value and its distance: -1 and a large number for none."""
    out, far1 = np.full((len(X), 2), -1, np.int64), np.full((len(X), 2), 1e9, np.float32)
    if not len(P): return out, far1
    shift, cell, who, slot = geo.grid(Y, P, radius)
    for j in range(len(X)):
        x, y = float(X[j]), float(Y[j]); u = geo.metres(y); cx, cy = np.int64(X[j]) >> shift, np.int64(Y[j]) >> shift
        for rnd in range(2):
            best = radius
            for ay in range(max(0, cy - 1), cy + 2):
                for ax in range(max(0, cx - 1), cx + 2):
                    i = geo.first(cell, slot, ax, ay); c = cell[i] if i >= 0 else np.uint64(0)
                    while 0 <= i < len(cell) and cell[i] == c:
                        p = who[i]; i += 1
                        if rnd and value[p] == value[out[j, 0]]: continue
                        far = geo.away(x, y, D[j], u, float(P[p, 0]), float(P[p, 1]), float(P[p, 2]), float(P[p, 3]), angle)
                        if far < best or (far == best and (out[j, rnd] < 0 or value[p] > value[out[j, rnd]])): best = far; out[j, rnd] = p; far1[j, rnd] = far
            if out[j, 0] < 0: break
    return out, far1


def one_file(name):
    S = [np.load(OUT / "strokes" / f"{n}.npy", mmap_mode="r") for n in ("key", "xy", "tag", "source", "row")]; angle = int(round(ANGLE / 180 * 256)); out, first = [], 0
    points, limits = (pq.ParquetFile(HOME / k / "world" / name) for k in ("points", "overture_limits"))
    for g in range(points.metadata.num_row_groups):
        x, y, d, c, dm = (points.read_row_group(g, use_threads=False)[k].to_numpy() for k in ("x", "y", "turn", "class", "dm")); ahead, back = (limits.read_row_group(g, use_threads=False)[k].to_numpy() for k in ("ahead", "back")); at = first; first += len(x)
        e = np.flatnonzero((ahead | back) > 0)
        if not len(e): continue
        P, tag, src, row = strokes_near(S, x, y); k = tag >> 2 & 7; real = (k == F.POSTED) | (k == F.MIXED); Q, T, Z, R = P[real], tag[real], src[real], row[real]
        i, far = two(x[e], y[e], d[e], Q, (T >> 8).astype(np.int64), WIDE, angle); on = i[:, 0] >= 0; e, i, far = e[on], i[on], far[on]
        if not len(e): continue
        two_ways = F.differ(ahead[e], back[e]); q = Q[i[:, 0]].astype(np.float64); way = np.where(two_ways, F.same_way(F.sense(x, y, c, dm, e), q[:, 2:] - q[:, :2]) * ((T[i[:, 0]] & 3).astype(np.int8) - 1), 0).astype(np.int8)
        theirs = F.compared(ahead[e], back[e], way); there = i[:, 1] >= 0; other = lambda a, none: np.where(there, a[i[:, 1]], none).astype(a.dtype)
        out.append(pa.table({"n": (at + e).astype(np.uint32), "x": x[e], "y": y[e], "turn": d[e], "class": c[e], "dm": dm[e], "ahead": ahead[e], "back": back[e], "way": way, "theirs": theirs, "ours": (T[i[:, 0]] >> 8).astype(np.uint8), "kind": (T[i[:, 0]] >> 2 & 7).astype(np.uint8), "heading": (T[i[:, 0]] & 3).astype(np.uint8),
                             "source": Z[i[:, 0]], "row": R[i[:, 0]], "m": far[:, 0], "ours2": other(T >> 8, 0).astype(np.uint8), "row2": other(R, 0), "m2": far[:, 1]}))
    if out: (OUT / "points").mkdir(parents=True, exist_ok=True); pq.write_table(pa.concat_tables(out), OUT / "points" / name, compression="zstd")
    return name, sum(map(len, out))


def points():
    t = time.time(); names = sorted(p.name for p in (HOME / "points" / "world").glob("[0-9]*.parquet"))
    with ProcessPoolExecutor(3) as ex:
        for i, (name, n) in enumerate(ex.map(one_file, names)):
            if i % 16 == 0: print(name, n, round(time.time() - t), "s", flush=True)


# ---- figures over all points

def connect():
    import duckdb
    con = duckdb.connect(config={"geometry_minimum_shredding_size": -1}); con.execute("set threads=3; set memory_limit='4GB'; set enable_progress_bar=false"); con.execute(f"set temp_directory='{OUT}/tmp'"); return con


def squares(con):
    """The country of each square of zoom 14, as website/osm_comparison.py finds it."""
    if (OUT / "squares.parquet").exists(): return
    import pyramid as Y
    t = con.execute(f"select (x >> 18)::bigint x, (y >> 18)::bigint y, sum(dm)::double d from '{OUT}/points/*.parquet' group by all").fetchnumpy(); x, y = np.asarray(t["x"]), np.asarray(t["y"]); lands, _ = Y.shapes(con); _, mine = Y.by_place(x, y, np.asarray(t["d"])[:, None], lands)
    pq.write_table(pa.table({"tx": x, "ty": y, "c": [lands[i][0] if 0 <= i < len(lands) else "" for i in mine]}), OUT / "squares.parquet")


STRATUM = "case when ours = theirs then 'same' when abs(ours::int - theirs::int) <= 10 then 'near' else 'far' end"


def compared(con):
    """The view `p`: every point whose two values are compared on the site, with its country and stratum; `wide` has those up to 40 m on all roads."""
    squares(con); con.execute(f"create or replace view wide as select p.* exclude (filename), c, {STRATUM} s, p.filename f from read_parquet('{OUT}/points/*.parquet', filename=true) p join '{OUT}/squares.parquet' q on (p.x >> 18) = q.tx and (p.y >> 18) = q.ty where theirs > 0")
    con.execute(f"create or replace view p as select * from wide where m <= case when class < {DIVIDED} then {WIDE} else {NEAR} end")


def tables():
    con = connect(); compared(con); src = json.loads((OUT / "sources.json").read_text())["sources"]; out = {}
    cols = "round(sum(dm) / 1e4) km, " + ", ".join(f"round(100 * coalesce(sum(dm) filter (s = '{s}'), 0) / sum(dm), 2) {s}" for s in STRATA)
    for name, by, view in (("all", "'World'", "p"), ("country", "c", "p"), ("class", "class", "p"), ("kind", "kind", "p"), ("country and kind", "c || ' ' || kind", "p"), ("source", "source", "p"), ("metres apart", "least(35, floor(m / 5) * 5)", "p")):
        out[name] = [[src[r[0]] if name == "source" else CLASSES[r[0]] if name == "class" else r[0], *r[1:]] for r in con.execute(f"select {by} k, {cols} from {view} group by 1 order by {'1' if name in ('class', 'kind', 'metres apart') else 'km desc'}").fetchall()]
    for name, rule in (("15 m", "m <= 15"), ("15 m, motorways and trunk roads 40", f"m <= 15 or class < {DIVIDED}"), ("25 m", "m <= 25"), ("40 m", "true")): out.setdefault("reach", []).append([name, *con.execute(f"select {cols} from wide where {rule}").fetchone()])
    roads = {k: v["all"]["roads_km"] for k, v in json.loads((pathlib.Path(__file__).resolve().parent.parent / "website/osm_comparison.json").read_text(encoding="utf-8"))["places"].items()}
    k = [(r[2] / 100, r[1], roads[r[0]]) for r in out["country"] if r[0] in roads and r[1] >= 2000]; out["countries with 2,000 km compared, by their roads"] = [len(k), round(100 * sum(a * w for a, _, w in k) / sum(w for *_, w in k), 1), "each the same", round(100 * float(np.mean([a for a, *_ in k])), 1)]
    # their two directions differ: compared with our own direction, or not at all. And with the nearer of the two, as closest() once did
    d = con.execute(f"""select sum(dm) filter (way <> 0) / 1e4, sum(dm) filter (way = 0) / 1e4, sum(dm) filter (way <> 0 and (ours = ahead or ours = back)) / 1e4, sum(dm) filter (way <> 0 and ours = theirs) / 1e4, sum(dm) filter (way = 0 and (ours = ahead or ours = back)) / 1e4
        from '{OUT}/points/*.parquet' where ahead > 0 and back > 0 and ahead <> back and ahead <> 255 and back <> 255 and m <= case when class < {DIVIDED} then {WIDE} else {NEAR} end""").fetchone()
    km, same = con.execute("select sum(dm) / 1e4, sum(dm) filter (s = 'same') / 1e4 from p").fetchone(); out["their directions differ"] = {"compared with our direction km": round(d[0], 1), "not compared km": round(d[1], 1), "same pct": round(100 * same / km, 3), "same pct with the nearer of the two": round(100 * (same - d[3] + d[2] + d[4]) / (km + d[1]), 3)}
    o = con.execute("select sum(dm) / 1e4, sum(dm) filter (s = 'same') / 1e4, sum(dm) filter (ours2 = theirs) / 1e4 from p where m2 - m <= 1").fetchone(); out["two of our values within 1 m"] = {"km": round(o[0]), "the one taken is the same km": round(o[1]), "the other one is the same km": round(o[2]), "same pct if the better one were taken": round(100 * (same + o[2]) / km, 2)}
    (OUT / "tables.json").write_text(json.dumps(out, indent=1)); print(json.dumps(out, indent=None)[:3000])


# ---- the sample

def parts(km, places=PLACES, most=MOST):
    """How many places each country gets in a stratum, from its km there and in all: {country: places}; the countries after the first `most` are one, ''."""
    first = sorted(km, key=lambda c: -sum(km[c].values()))[:most]; out = {}
    for s in STRATA:
        t = {c: km[c].get(s, 0) for c in first}; t[""] = sum(km[c].get(s, 0) for c in km if c not in first); all_ = sum(t.values()); some = [c for c in t if t[c] > 0]
        out[s] = {c: round(places * (.5 * t[c] / all_ + .5 / len(some))) for c in some}
    return first, out


def draw():
    con = connect(); compared(con); km = collections.defaultdict(dict)
    for c, s, v in con.execute("select c, s, sum(dm) / 1e4 from p group by all").fetchall(): km[c][s] = v
    first, n = parts(km); rng = np.random.default_rng(SEED); out = []
    con.execute(f"create temp table t as select row_number() over (order by f, n) - 1 i, f, n, dm, case when c in ({', '.join(map(repr, first))}) then c else '' end g, s from p"); t = con.execute("select dm::double dm, g, s from t order by i").fetchnumpy(); g, s = np.asarray(t["g"], object).astype(str), np.asarray(t["s"], object).astype(str); dm = np.asarray(t["dm"], float)
    want = []
    for x in STRATA:
        for c, k in sorted(n[x].items()):
            at = np.flatnonzero((g == c) & (s == x)); run = np.cumsum(dm[at]); want += [(int(at[j]), x, c, run[-1] / 1e4 / k) for j in np.searchsorted(run, rng.random(k) * run[-1])]
    con.register("w", pa.table({"i": [w[0] for w in want], "k": list(range(len(want)))})); got = {r[0]: r[1:] for r in con.execute("select k, p.* exclude (s) from w join t using (i) join p using (f, n)").fetchall()}; names = [d[0] for d in con.description][1:]; order = rng.permutation(len(want))  # the number of a place says nothing about its stratum
    for i, k in enumerate(order): out.append(dict(zip(names, got[int(k)])) | {"id": i, "stratum": want[k][1], "group": want[k][2] or "rest", "weight": want[k][3]})
    around(out); own_rows(con, out); named(con, out); (OUT / "sample.json").write_text(json.dumps(out)); print(len(out), "places", collections.Counter((p["stratum"], p["group"]) for p in out))


REACH = 260.0  # metres around a place that are kept


def roads_near(job):
    """The points of all roads within REACH of the places, from one file: place, order in the file, x, y, class, dm, limits."""
    name, at = job; X, Y = np.array([p[1] for p in at], np.int64), np.array([p[2] for p in at], np.int64); s = 18; cells = collections.defaultdict(list); out = []; first = 0  # cells of zoom 14: over 800 m wide up to 70 degrees north
    for i in range(len(at)):
        for a in (-1, 0, 1):
            for b in (-1, 0, 1): cells[(int(Y[i]) >> s) + b << 20 | (int(X[i]) >> s) + a].append(i)
    keys = np.array(sorted(cells), np.int64); f, l = (pq.ParquetFile(HOME / k / "world" / name) for k in ("points", "overture_limits"))
    for g in range(f.metadata.num_row_groups):
        t = f.read_row_group(g, use_threads=False); x, y = t["x"].to_numpy().astype(np.int64), t["y"].to_numpy().astype(np.int64); k = (y >> s) << 20 | x >> s; j = np.searchsorted(keys, k); hit = np.flatnonzero(keys[np.minimum(j, len(keys) - 1)] == k)
        if len(hit):
            c, dm = t["class"].to_numpy(), t["dm"].to_numpy(); q = l.read_row_group(g, use_threads=False); a, b = q["ahead"].to_numpy(), q["back"].to_numpy()
            for h in hit:
                for i in cells[int(k[h])]:
                    if math.hypot(x[h] - X[i], y[h] - Y[i]) * geo.metres(float(Y[i])) <= REACH: out.append((at[i][0], name, first + int(h), int(x[h]), int(y[h]), int(c[h]), int(dm[h]), int(a[h]), int(b[h])))
        first += len(t)
    return out


def chains(pts):
    """The points of roads around a place as lines: points that follow each other in the file, with the same class and metres and as far apart as these say, are of one road."""
    out = []
    for p in sorted(pts, key=lambda q: (q["file"], q["n"])):
        last = out[-1][-1] if out else None
        if last and (p["file"], p["n"], p["class"], p["dm"]) == (last["file"], last["n"] + 1, last["class"], last["dm"]) and p["dm"] * .05 < math.hypot(p["x"] - last["x"], p["y"] - last["y"]) < p["dm"] * .102 + .5: out[-1].append(p)
        else: out.append([p])
    return out


def around(places):
    """Adds to each place, in metres from it (x to the east, y to the north): `roads`, the roads of Overture, and `lines`, ours."""
    names = sorted(p.name for p in (HOME / "points" / "world").glob("[0-9]*.parquet")); at = [(p["id"], p["x"], p["y"]) for p in places]; near = collections.defaultdict(list)
    with ProcessPoolExecutor(3) as ex:
        for rows in ex.map(roads_near, [(n, at) for n in names]):
            for i, f, n, x, y, c, dm, a, b in rows: near[i].append({"file": f, "n": n, "x": x, "y": y, "class": c, "dm": dm, "limit": [a, b]})
    S = [np.load(OUT / "strokes" / f"{n}.npy", mmap_mode="r") for n in ("key", "xy", "tag", "source", "row")]
    for p in places:
        u = geo.metres(float(p["y"])); me = (os.path.basename(p["f"]), p["n"])
        for q in near[p["id"]]: q["x"], q["y"] = round((q["x"] - p["x"]) * u, 1), round((p["y"] - q["y"]) * u, 1)
        p["roads"] = [{"class": c[0]["class"], "own": any((q["file"], q["n"]) == me for q in c), "limits": sorted({tuple(q["limit"]) for q in c}), "xy": [[q["x"], q["y"]] for q in c]} for c in chains(near[p["id"]])]
        P, tag, src, row = strokes_near(S, np.array([p["x"]], np.uint32), np.array([p["y"]], np.uint32)); Q = (P.astype(np.float64) - [p["x"], p["y"]] * 2) * u * [1, -1, 1, -1]; d = shapely.distance(shapely.linestrings(Q.reshape(-1, 2, 2)), shapely.Point(0, 0)) if len(Q) else np.zeros(0); by = collections.defaultdict(list)
        for i in np.flatnonzero((d < REACH) & np.isin(tag >> 2 & 7, (F.POSTED, F.MIXED))): by[int(row[i])].append(i)
        p["lines"] = [{"row": r, "source": int(src[i[0]]), "limit": int(tag[i[0]] >> 8), "heading": int(tag[i[0]] & 3), "m": round(float(d[i].min()), 1), "own": r == p["row"], "pieces": [[round(float(v), 1) for v in Q[j]] for j in i]} for r, i in by.items()]


FIELDS = ("source_record_id", "area", "road_name", "road_ref", "route_id", "direction", "functional_class", "speed_limit_original", "speed_limit_unit", "speed_limit", "speed_limit_kmh", "basis", "year", "length_m")


def own_rows(con, places):
    """Adds the name, number and so on of each of our lines within 60 m."""
    where = {l["row"] for p in places for l in p["lines"] if l["m"] <= 60}; files = json.loads((OUT / "sources.json").read_text())["files"]; con.register("r", pa.table({"id": sorted(where)})); by = collections.defaultdict(list); told = {}
    for i, f, r in con.execute(f"select r.id, t.file, t.row from (select row_number() over () - 1 id, file, row from read_parquet('{OUT}/rows.parquet')) t join r using (id)").fetchall(): by[f].append((i, r))
    for f, ids in by.items():
        have = {r[0] for r in con.execute(f"describe select * from read_parquet('{files[f]}')").fetchall()}; con.register("q", pa.table({"id": [i for i, _ in ids], "file_row_number": [r for _, r in ids]}))
        for r in con.execute(f"select q.id, {', '.join(c + '::varchar' if c in have else 'null::varchar' for c in FIELDS)} from read_parquet('{files[f]}', file_row_number=true) join q using (file_row_number)").fetchall(): told[r[0]] = dict(zip(FIELDS, r[1:]))
    for p in places:
        for l in p["lines"]:
            if l["row"] in told: l["is"] = told[l["row"]]


# ---- names, where a file with the names of OpenStreetMap's roads is at hand

SAME = {"st": "street", "rd": "road", "ave": "avenue", "av": "avenue", "dr": "drive", "ln": "lane", "blvd": "boulevard", "hwy": "highway", "pkwy": "parkway", "expy": "expressway", "ste": "sainte", "n": "north", "s": "south", "e": "east", "w": "west"}
KIND = set("street road avenue drive lane boulevard court place highway parkway expressway circle terrace north south east west way trail loop rue chemin rang route autoroute montee cote allee de du des la le les l d a au aux et the of nb sb eb wb us i sr state county".split())


def words(s):
    t = {SAME.get(w, w) for w in re.findall(r"[a-z]+|[^\W\d_]+", "".join(c for c in unicodedata.normalize("NFKD", str(s or "").lower()) if not unicodedata.combining(c)))}
    return t - KIND


def numbers(s): return {n.lstrip("0") for n in re.findall(r"\d+", str(s or ""))} - {""}


def same_name(name, ref, their_name, their_ref):
    """True if a number or the words of a name are in common, False if both sides have the same kind of name and nothing is, None if there is nothing to compare."""
    a, b, r, q = words(name), words(their_name), numbers(ref), numbers(their_ref)
    if r & q or a and b and (a <= b or b <= a) or numbers(name) & q and not a: return True
    return False if (r and q) or (a and b) else None


REGIONS = {"US-KY": ["KY"], "US-OH": ["OH"], "US-NY": ["NYC"], "CA-QC": ["QC"], "FI": ["FI"], "NO": ["NO"], "JP-38": ["JP38"], "FR": ["FR29", "FR76"]}


def named(con, places):
    """Adds `way`, the road of OpenStreetMap at a place, where one of $AGREE_NAMES/*_ways.parquet has it: kind, name, number."""
    by = collections.defaultdict(list)
    for p in places:
        area = next((l["is"]["area"] for l in p["lines"] if l["own"] and "is" in l), None) or ""
        for a, names in REGIONS.items():
            if area == a or area.startswith(a + "-"): [by[n].append(p) for n in names]
    lon = lambda x: x / 2**32 * 360 - 180; lat = lambda y: math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / 2**32))))
    for n, ps in by.items():
        f = NAMES / f"{n}_ways.parquet"
        if not f.exists(): continue
        t = pq.read_table(f, columns=["id", "hw", "name", "ref", "oneway", "geometry"]); g = shapely.from_wkb(t["geometry"].combine_chunks().to_numpy(zero_copy_only=False)); tree = shapely.STRtree(g)
        for p in ps:
            x, y = lon(p["x"]), lat(p["y"]); kx, ky = 111320 * math.cos(math.radians(y)), 111132.0; angle = p["turn"] / 256 * math.pi; best = None
            for i in tree.query(shapely.box(x - 12 / kx, y - 12 / ky, x + 12 / kx, y + 12 / ky)):
                q = shapely.transform(g[i], lambda a: (a[:, :2] - [x, y]) * [kx, ky]); d = q.distance(shapely.Point(0, 0)); s = q.project(shapely.Point(0, 0)); a, b = q.interpolate(max(0, s - 5)), q.interpolate(min(q.length, s + 5)); turn = abs((math.atan2(-(b.y - a.y), b.x - a.x) - angle + math.pi / 2) % math.pi - math.pi / 2)
                r = t.slice(int(i), 1).drop(["geometry"]).to_pylist()[0]; kind = (r["hw"] or "").removesuffix("_link"); score = d + 20 * turn + 4 * (kind != CLASSES[p["class"]])
                if d <= 6 and turn < .6 and (best is None or score < best[0]): best = (score, r | {"m": round(d, 1)})
            if best: p["way_there"] = best[1]


# ---- the rule

def across(line, ux, uy, reach=70.0):
    """How far to the left of a place a line passes it, and by how much that changes over 100 m, for a place at 0, 0 on a road that runs along ux, uy. None if the line does not come past it, or runs another way."""
    p = np.asarray(line, float); s, o = p @ [ux, uy], p @ [-uy, ux]
    best = None
    for i in range(len(p) - 1):
        a, b = sorted((s[i], s[i + 1])); ds = s[i + 1] - s[i]
        if a - 30 <= 0 <= b + 30 and abs(ds) > 1e-6 and abs(o[i + 1] - o[i]) <= .6 * abs(ds):
            at = o[i] + (min(b, max(a, 0)) - s[i]) / ds * (o[i + 1] - o[i])
            if abs(at) <= reach and (best is None or abs(at) < abs(best[0])): best = (float(at), abs(float((o[i + 1] - o[i]) / ds * 100)))
    if best is None and len(p) == 1 and abs(s[0]) <= 35 and abs(o[0]) <= reach: return float(o[0]), 0.0
    return best


def section(p):
    """The roads and lines across a place: ours, metres to the left of the place; own, the road; others, (metres from our line, class, change over 100 m) of the other roads."""
    t = p["turn"] / 256 * math.pi; ux, uy = math.cos(t), -math.sin(t); mine = [across(np.asarray(q).reshape(2, 2), ux, uy) for l in p["lines"] if l["own"] for q in l["pieces"]]; mine = [m for m in mine if m]
    ours = min(mine, key=lambda m: abs(m[0])) if mine else None; others = []
    for r in p["roads"]:
        if not r["own"] and (a := across(r["xy"], ux, uy)) and abs(a[0]) > 1: others.append((round(abs(a[0] - (ours[0] if ours else 0)), 1), r["class"], round(a[1], 1), round(a[0], 1)))
    return ours, sorted(others)


def along(p):
    """How far the points of the road within 150 m are from our lines with this value of this source, at most: a line that only crosses, or leaves the road, is soon far away."""
    own = next(l for l in p["lines"] if l["own"]); L = [np.asarray(q).reshape(2, 2) for l in p["lines"] if l["source"] == own["source"] for q in l["pieces"]]; all_ = shapely.multilinestrings(L)
    pts = [q for r in p["roads"] if r["own"] for q in r["xy"] if math.hypot(*q) <= 150]; return max((all_.distance(shapely.Point(q)) for q in pts), default=0.0)


ON, CLEAR = 8.0, 10.0  # metres: a line this near lies on its road; and so much farther has another road to be from the line, to be out of the question


def verdict_of(p, names=True):
    """right or look, and why. Only what is safe gets a verdict; `look` is for eyes. Without names: by the lines alone, to test that part of the rule where names are at hand."""
    own = next(l for l in p["lines"] if l["own"]); way, is_ = p.get("way_there") if names else None, own.get("is") or {}; ours, others = section(p); m, link = p["m"], bool(way and (way["hw"] or "").endswith("_link"))
    said = same_name(is_.get("road_name"), is_.get("road_ref"), way["name"], way["ref"]) if way else None  # not route_id: its many digits would match by chance
    rivals = [o for o in others if o[0] < m + CLEAR]
    if link: return "look", "ramp"
    if said is True: return "right", "name"
    if said is False and m > 4: return "look", "other name"
    if ours is None: return "look", "line ends here"
    if m <= ON and not rivals and along(p) <= 25: return "right", "alone on the road"
    twin = [o for o in rivals if o[1] == p["class"] and o[2] <= 10 and ours[1] <= 10]
    if p["class"] <= 3 and rivals and len(twin) == len(rivals) == 1 and m <= 25 and along(p) <= 40: return "right", "one side of a divided road"
    return "look", "another road beside it" if rivals else "far from the line" if m > ON else "leaves the road"


def judge():
    P = json.loads((OUT / "sample.json").read_text()); out = []
    for p in P: out.append({"id": p["id"], "stratum": p["stratum"], "group": p["group"], "m": round(p["m"], 1), "class": CLASSES[p["class"]], "named": int("way_there" in p), "verdict": (v := verdict_of(p))[0], "why": v[1]})
    with open(OUT / "verdicts.csv", "w", newline="") as f: w = csv.DictWriter(f, list(out[0])); w.writeheader(); w.writerows(out)
    for s in STRATA: print(s, collections.Counter((r["verdict"], r["why"]) for r in out if r["stratum"] == s).most_common())


# ---- pictures for the eye: no limit and no stratum on them, so that the verdict is on the road only

CHECKED, SHOWN = 180, 12  # how many of the places that the rule calls right are looked at all the same; places on a sheet


def sheets():
    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    P = {p["id"]: p for p in json.loads((OUT / "sample.json").read_text())}; V = list(csv.DictReader(open(OUT / "verdicts.csv"))); src = json.loads((OUT / "sources.json").read_text())["sources"]; rng = np.random.default_rng(SEED + 1)
    look = [int(r["id"]) for r in V if r["verdict"] == "look"]; right = [int(r["id"]) for r in V if r["verdict"] == "right"]; ids = rng.permutation(look + sorted(rng.choice(right, min(CHECKED, len(right)), replace=False).tolist())).tolist()
    (OUT / "sheets").mkdir(exist_ok=True); json.dump(ids, open(OUT / "sheets/ids.json", "w"))
    for n in range(0, len(ids), SHOWN):
        fig, ax = plt.subplots(3, 4, figsize=(16, 13.4), dpi=95)
        for a in ax.flat: a.set_axis_off()
        for a, i in zip(ax.flat, ids[n:n + SHOWN]):
            p = P[i]; own = next(l for l in p["lines"] if l["own"]); R = 130; a.set_xlim(-R, R); a.set_ylim(-R, R); a.set_aspect("equal"); a.set_axis_on(); a.set_xticks([]); a.set_yticks([])
            for r in p["roads"]:
                q = np.array(r["xy"]); c = "#1f4fd8" if r["own"] else "#7a2fb0" if r["class"] < 2 else "#1a8f3c" if r["class"] < 4 else "#777777"; a.plot(q[:, 0], q[:, 1], "-o", color=c, lw=3 if r["own"] else 1.5, ms=5 if r["own"] else 3, zorder=2)
                k = np.argmin(np.hypot(*q.T)) if not r["own"] else 0
                if abs(q[k]).max() < R * .95: a.text(*q[k], CLASSES[r["class"]][:3], fontsize=8, color=c, zorder=5)
            for l in p["lines"]:
                for q in l["pieces"]: a.plot([q[0], q[2]], [q[1], q[3]], "-" if l["own"] else ":", color="#e02020" if l["own"] else "#f08a00", lw=2 if l["own"] else 1.6, zorder=3 if l["own"] else 1)
            a.plot(0, 0, "x", color="black", ms=11, mew=2.5, zorder=6); a.add_patch(plt.Circle((0, 0), 25, fill=False, color="black", lw=.6, ls="--")); a.add_patch(plt.Circle((0, 0), 40, fill=False, color="black", lw=.4, ls=":"))
            z, w = own.get("is") or {}, p.get("way_there"); told = lambda *v: " | ".join(str(x) for x in v if x)[:62]
            a.set_title(f"#{i} {p['c']} {CLASSES[p['class']]}, {p['m']:.0f} m\nours: {told(z.get('road_name'), z.get('road_ref'), z.get('route_id'), z.get('functional_class'), z.get('direction'))}\n{src[own['source']][:34]}" + (f"\nOSM: {told(w['hw'], w['name'], w['ref'])}" if w else ""), fontsize=8.5, loc="left", fontfamily=["Helvetica Neue", "Hiragino Sans", "sans-serif"])
        fig.tight_layout(); fig.savefig(OUT / f"sheets/{n // SHOWN:02}.png"); plt.close(fig)
    print(len(ids), "places,", len(look), "of them for the eye alone")


# ---- the corrected figures

def estimate(km, places, slip, rounds=4000, seed=SEED + 2):
    """The shares of the three strata once the wrong pairs are out, and the share of wrong pairs in each, with their 95% ranges. km: {(stratum, group): km}. places: [(stratum, group, verdict)], verdict right, wrong, unclear or, for a place that only the rule has judged, rule.
    slip: {stratum: (looked at, wrong among them)}, the places that the rule called right. Drawn again and again: the places of each cell, and how often the rule is wrong. Unclear places are left out, or taken as wrong, or as right."""
    rng = np.random.default_rng(seed); cells = collections.defaultdict(collections.Counter)
    for s, g, v in places: cells[s, g][v] += 1
    order = sorted(cells); n = np.array([[cells[c][v] for v in ("right", "wrong", "unclear", "rule")] for c in order], float); w = np.array([km[c] for c in order]); at = {s: np.array([c[0] == s for c in order]) for s in STRATA}; out = {}
    def shares(n, err):
        e = np.array([err[c[0]] for c in order]); ok, bad, dim = n[:, 0] + n[:, 3] * (1 - e), n[:, 1] + n[:, 3] * e, n[:, 2]; res = {}
        for how, (a, b) in {"left out": (ok, bad), "as wrong": (ok, bad + dim), "as right": (ok + dim, bad)}.items():
            part = w * a / np.maximum(a + b, 1e-9); good = {s: part[at[s]].sum() for s in STRATA}; t = sum(good.values()); res[how] = [100 * good[s] / t for s in STRATA] + [100 * (1 - good[s] / w[at[s]].sum()) for s in STRATA] + [100 * (1 - t / w.sum())]
        return res
    mid = shares(n, {s: b / a if a else 0.0 for s, (a, b) in slip.items()}); runs = collections.defaultdict(list)
    for _ in range(rounds):
        for how, r in shares(np.array([rng.multinomial(int(k.sum()), k / k.sum()) for k in n], float), {s: rng.beta(b + .5, a - b + .5) for s, (a, b) in slip.items()}).items(): runs[how].append(r)
    for how in mid:
        lo, hi = np.percentile(np.array(runs[how]), [2.5, 97.5], axis=0); out[how] = {k: [round(float(v), 1) for v in (m, a, b)] for k, m, a, b in zip([*STRATA, *(f"{s}: wrong pairs" for s in STRATA), "all: wrong pairs"], mid[how], lo, hi)}
    return out


def figures():
    P = json.loads((OUT / "sample.json").read_text()); V = {int(r["id"]): r for r in csv.DictReader(open(OUT / "verdicts.csv"))}; seen = {int(r["id"]): r["verdict"] for r in csv.DictReader(open(OUT / "seen.csv"))}; km = collections.Counter()
    miss = [i for i, r in V.items() if r["verdict"] == "look" and i not in seen]
    if miss: raise SystemExit(f"no verdict in seen.csv for {len(miss)} places, {miss[:9]}")
    for p in P: km[p["stratum"], p["group"]] += p["weight"]
    told = {p["id"]: seen.get(p["id"], "rule") for p in P}; checked = {s: [i for i in seen if V[i]["verdict"] == "right" and V[i]["stratum"] == s] for s in STRATA}; slip = {s: (len(c), sum(seen[i] == "wrong" for i in c)) for s, c in checked.items()}
    out = {"places": {s: dict(collections.Counter(told[p["id"]] for p in P if p["stratum"] == s)) for s in STRATA}, "the rule's right, looked at and wrong": slip, "world": estimate(km, [(p["stratum"], p["group"], told[p["id"]]) for p in P], slip)}
    for g in sorted({p["group"] for p in P}, key=lambda g: -sum(km[s, g] for s in STRATA)):
        e = estimate({k: v for k, v in km.items() if k[1] == g}, [(p["stratum"], g, told[p["id"]]) for p in P if p["group"] == g], slip, 1000)["left out"]; t = sum(km[s, g] for s in STRATA); out.setdefault("groups", {})[g] = {"km": round(t), "places": sum(p["group"] == g for p in P), "same as published": round(100 * km["same", g] / t, 1), **e}
    (OUT / "figures.json").write_text(json.dumps(out, indent=1)); print(json.dumps(out["places"]), slip)
    for how, e in out["world"].items(): print("unclear", how, e)
    for g, e in out["groups"].items(): print(g, e)


if __name__ == "__main__":
    for step in sys.argv[1:]: globals()[step]()
