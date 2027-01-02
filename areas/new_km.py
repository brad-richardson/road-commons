"""How many km of road a source adds to the ones before it, measured on the lines: writes areas/new_km.csv, from which the figures in areas/coverage.csv and some of areas/agencies.yaml are taken.

uv run --no-project --with duckdb,pyyaml,numpy,numba,shapely,pyarrow python areas/new_km.py             all of LIST
uv run --no-project --with duckdb,pyyaml,numpy,numba,shapely,pyarrow python areas/new_km.py US-KY PL    only these areas; the others keep their rows

How, as in areas/attribute_measure.py, whose functions it uses: a point for every 100 m of every row with a value. Rows of the source on the same line count once together, the two one-way lines of a divided
road half each. A point is new where no source before it has a value beside it: within 25 m and 30 degrees, or 40 m on motorways and trunk roads. A source that draws a divided road once has no line
beside the other side when the median is wide, so the table also has the km if 50 m count as beside; that is the figure to use, unless a town's streets lie closer together than that.
The lines of a source before count also where they are the other side of a road or their value looks filled in: the question is whether the road has a value already."""
import csv, os, pathlib, sys, time

import attribute_measure as A
import duckdb, numpy as np, shapely
import geo, lines, match
import rst  # noqa: E402, F401  GDAL asks no host by itself (rst/offline.py)

FILE = A.ROOT / "areas" / "new_km.csv"
HPMS = {"limits": ("us_fhwa_hpms_2025", "us_fhwa_hpms_2024", "us_fhwa_hpms_2022"), "volumes": ("us_fhwa_hpms_2025", "us_fhwa_hpms_2024_traffic")}
VALUE = {"limits": ("speed_limits", "speed_limit"), "volumes": ("traffic", "aadt")}
HELD = lines.DATA.parent  # two of North Dakota's files were fetched before there were pipelines
ND = {"us_nd_nddot_speed_zones": ("us_speed_limits/nd/speed_zones.gdb.zip", "Speed_Zones", "DAY_SPEED_E", "HIGHWAY"), "us_nd_aadt": ("north_america_traffic/nd/segments.gdb.zip", "Segments", "AADT", "HIGHWAY")}
SIGNED = "regexp_matches(coalesce(road_ref, ''), '^(I|US|[A-Z][A-Z])-')"
FEDERAL = "regexp_matches(coalesce(road_ref, ''), '^[AB] ?[0-9]')"
# Part of a source under a name of its own: (source, theme to read, which rows). A state's own limits that we do not hold: what they can add is the state's signed roads that have a volume in HPMS, and so a line, but no limit
PART = {
    **{s: ("us_fhwa_hpms_2025", "volumes", SIGNED) for s in ("us_ks_kdot_speed_limits", "us_ar_ardot_speed_zones", "us_la_dotd_speed_limits")},
    "de_uba_hauptverkehrsstrassen_2022 (federal roads)": ("de_uba_hauptverkehrsstrassen_2022", "volumes", FEDERAL),
    "de_uba_hauptverkehrsstrassen_2022": ("de_uba_hauptverkehrsstrassen_2022", "volumes", f"not {FEDERAL}"),
}
# (area, theme, source, the sources before it)
LIST = [
    ("US-KY", "limits", "us_ky_kytc_all_roads", HPMS["limits"]),  # the test: measured on every row before, 27 + 15 km beyond HPMS, 1,861 + 452 km on the other side of divided highways
    ("US-KY", "limits", "us_ky_911_centerlines", (*HPMS["limits"], "us_ky_kytc_all_roads")),
    ("US-KY", "volumes", "us_ky_aadt", HPMS["volumes"]),
    ("US-MD", "volumes", "us_md_aadt", HPMS["volumes"]),
    ("US-CO", "limits", "us_co_cdot_highways", HPMS["limits"]),
    ("US-GA", "limits", "us_douglas_county_ga_roads", HPMS["limits"]),
    ("US-ND", "limits", "us_nd_nddot_speed_zones", HPMS["limits"]),
    ("US-ND", "volumes", "us_nd_aadt", HPMS["volumes"]),
    ("US-KS", "limits", "us_ks_kdot_speed_limits", HPMS["limits"]),
    ("US-AR", "limits", "us_ar_ardot_speed_zones", HPMS["limits"]),
    ("US-LA", "limits", "us_la_dotd_speed_limits", HPMS["limits"]),
    *[(area, "limits", "us_fhwa_hpms_2022", HPMS["limits"][:2]) for area in ("US-AZ", "US-LA", "US-NC", "US-OK", "US-WV")],
    ("CH-ZH", "limits", "ch_zh_strassenlaerm_emission", ("ch_zh_signalisierte_geschwindigkeit",)),
    ("NC", "limits", "nc_bdroute", ("nc_dittt_speed_limits",)),
    ("DE", "volumes", "de_uba_hauptverkehrsstrassen_2022", ("de_uba_hauptverkehrsstrassen_2022 (federal roads)", "de_by_svz_2021", "de_nw_verkehrswerte", "de_sn_svz_2021", "de_bb_verkehrsstaerke", "de_be_dtvw_2023", "de_th_svz_2015")),
    ("BE-WAL", "volumes", "be_wal_bruitmroadso_2020", ()),
    ("AT", "volumes", "at_umgebungslaerm_strassen_2025", ()),
    ("MT", "volumes", "mt_era_major_roads_noise_2016", ()),
    ("FR", "volumes", "fr_seine_maritime_classement_sonore", ("fr_tmja_rrn",)),
    ("FR", "volumes", "fr_marne_classement_sonore", ("fr_tmja_rrn",)),
    ("FR", "volumes", "fr_tarn_classement_sonore", ("fr_tmja_rrn",)),
    ("FR", "volumes", "fr_indre_classement_sonore", ("fr_tmja_rrn",)),
    ("FR", "volumes", "fr_meuse_classement_sonore", ("fr_tmja_rrn",)),
    ("FR", "volumes", "fr_loiret_classement_sonore", ("fr_tmja_rrn", "fr_loiret_trafics")),
    ("FR", "limits", "fr_aveyron_vitesse", ("fr_dialog_limitations",)),
    *[("FR", "volumes", s, ("fr_tmja_rrn",)) for s in ("fr_aix_marseille_trafic_2020", "fr_lozere_comptages", "fr_nievre_trafic", "fr_pyrenees_orientales_comptages", "fr_brest_trafics", "fr_seine_maritime_trafics")],
    ("FR", "volumes", "fr_indre_et_loire_trafics", ("fr_tmja_rrn", "fr_indre_et_loire_classement_sonore")),
    ("FR", "volumes", "fr_meuse_trafics", ("fr_tmja_rrn", "fr_meuse_classement_sonore")),
    ("US-NC", "limits", "us_wake_county_nc_streets", HPMS["limits"]),
    ("US-SD", "limits", "us_sd_sioux_falls_streets", HPMS["limits"]),
    ("US-WA", "limits", "us_seattle_streets", HPMS["limits"]),
]


def files(source, table, area):
    """The files of a source that can hold rows of the area: its own, or the country's."""
    return [f for f in lines.files(source, table) if pathlib.Path(f).stem.startswith(area) or area.startswith(pathlib.Path(f).stem)]


def rows(con, source, theme, area, before):
    """The rows with a value: value, on the other side or unbuilt, ramp, direction, wide, name, number, line."""
    if source in ND:
        path, layer, value, ref = ND[source]
        return con.sql(f"""select {value}::double v, false off, false ramp, 0::tinyint sense, {ref} in (29, 94) wide, 0::ubigint name, hash({ref}::varchar)::ubigint ref, false filled,
            ST_AsWKB(ST_Transform(ST_Force2D(Shape), 'EPSG:4269', 'EPSG:4326')) g from ST_Read('/vsizip/{HELD}/{path}', layer='{layer}') where {value} > 0""").to_arrow_table()
    source, theme, which = PART.get(source, (source, theme, "true")); table, value = VALUE[theme]; found = files(source, table, area)
    if not found: raise SystemExit(f"{source}: no file for {area}")
    text = lambda c: f"case when nullif(trim({c}), '') is null then 0 else hash(lower(trim({c}))) end::ubigint"
    return con.sql(f"""select {value}::double v, coalesce(list_has_any(flags, {A.NO_ROAD!r}), false) or coalesce(road_type, '') in ('non_inventory_direction', 'unbuilt') or not ({A.other_side(source)}) off, coalesce(road_type, '') = 'ramp' or coalesce(functional_class, '') = 'ramp' ramp,
        (case direction when 'forward' then 1 when 'backward' then -1 when 'one_way' then 2 else case when road_type = 'one_way' then 2 else 0 end end)::tinyint sense, coalesce(functional_class, '') in {A.WIDE!r} wide, {text('road_name')} name, {text('road_ref')} ref,
        list_has_any(flags, ['suspected_class_default', 'repeated_value', 'may_be_general_limit']) filled, ST_AsWKB(ST_Force2D(geometry)) g from read_parquet({found!r}, union_by_name=true)
        where {value} > 0 and {which} and geometry is not null and ST_GeometryType(geometry)::varchar like '%LINE%'""").to_arrow_table()


def measure(con, area, theme, source, before):
    before = [b for b in before if files(PART.get(b, (b,))[0], VALUE[theme][0], area)]  # HPMS 2024 is only held for the states where it adds something
    T, P, Q, points, n = {}, [], [], [], 0; names = [*before, source]; km = {}
    for i, s in enumerate(names):
        t = rows(con, s, theme, area, before); k = len(t); get = lambda c: t[c].to_numpy(zero_copy_only=False)
        if not k: continue
        for c in ("v", "off", "ramp", "sense", "wide", "name", "ref", "filled"): T.setdefault(c, []).append(get(c))
        T.setdefault("src", []).append(np.full(k, i, np.int16))
        g = shapely.from_wkb(get("g")); at = np.flatnonzero(~shapely.is_missing(g) & ~shapely.is_empty(g)); part, own = shapely.get_parts(g[at], return_index=True); own = at[own]
        c, (off,) = shapely.to_ragged_array(part)[1:]; off = off.astype(np.int64); p, q = A.pieces(c, off, (own + n).astype(np.int32), 1000.0)
        if s == source:  # a piece of an own row that is no road of its own must not halve another
            x, y, u, v, m, w, _ = A.walk(c, off, A.STEP); points.append((x, y, u, v, m, (own[w] + n).astype(np.int32))); keep = ~get("off").astype(bool)[q - n]; p, q = p[keep], q[keep]
        P.append(p); Q.append(q); n += k
    T = {c: np.concatenate(v) for c, v in T.items()}; P, Q = np.concatenate(P), np.concatenate(Q); X, Y, U, V, M, R = points[0]; M = M.astype(float)
    # A road of the sources before counts whatever kind it is there: ramps are only compared with ramps by once(), so theirs are given as both
    key = (((P[:, 1].astype(np.uint64) + P[:, 3]) >> 21) << 12 | ((P[:, 0].astype(np.uint64) + P[:, 2]) >> 21)).astype(np.uint32); order = np.argsort(key, kind="stable"); S = (key[order], P[order], Q[order])
    block = (Y >> 23).astype(np.uint32) << 9 | (X >> 23); order = np.argsort(block, kind="stable"); X, Y, U, V, M, R, block = (z[order] for z in (X, Y, U, V, M, R, block)); cut = np.concatenate(([0], np.flatnonzero(np.diff(block)) + 1, [len(block)]))
    tier = np.where(T["off"], -1, 0).astype(np.int8); tier[T["src"] < len(before)] = 0; tier = tier[:, None]; pairs = np.ones(n, bool); alone = np.where(T["src"] < len(before), -1, tier[:, 0]).astype(np.int8)[:, None]
    new, once = np.zeros((len(X), 2)), np.zeros(len(X)); same = np.zeros(len(X), bool)
    for a, b in zip(cut[:-1], cut[1:]):
        while lines.QUIET.exists(): time.sleep(20)
        p, q = match.strokes_near(S, X[a:b], Y[a:b])
        go = lambda t: A.once(X[a:b], Y[a:b], U[a:b], V[a:b], R[a:b], p, q, T["src"], t, T["ramp"].astype(bool), T["sense"].astype(np.int8), pairs, T["wide"].astype(bool), T["name"].astype(np.uint64), T["ref"].astype(np.uint64), A.REACH, A.REACH_WIDE, A.FAR, A.ON_TOP, A.ANGLE)
        new[a:b] = go(tier)[:, 0]; once[a:b] = go(alone)[:, 0, 0]
    road = tier[R, 0] >= 0; add = lambda w, on=True: float((M * w)[road & on].sum() / 1000); values = T["v"][R]; tops = {}
    for v in np.unique(values): tops[v] = add(new[:, 1], values == v)
    top = sorted(tops.items(), key=lambda x: -x[1])[:4]
    return {"area": area, "theme": theme, "source": source, "before": " ".join(before), "km_with_a_value": round(float(M.sum()) / 1000), "km_each_road_once": round(add(once)), "km_new_25_m": round(add(new[:, 0])), "km_new_50_m": round(add(new[:, 1])),
            "of_which_filled_in": round(add(new[:, 1], T["filled"][R].astype(bool))), "commonest_new_values": "; ".join(f"{v:g} on {100 * k / max(1e-9, sum(tops.values())):.0f}%" for v, k in top) if theme == "limits" and source not in PART else ""}


def main(only):
    con = duckdb.connect(config={"geometry_minimum_shredding_size": -1}); con.execute(f"load spatial; set threads=3; set memory_limit='2GB'; set temp_directory='{os.environ.get('RST_TMP', HELD / 'tmp')}'; set geometry_always_xy=true; set enable_progress_bar=false")
    old = list(csv.DictReader(open(FILE, encoding="utf-8"))) if FILE.exists() else []; done = {}
    for job in LIST:
        if only and job[0] not in only: continue
        t = time.time(); r = done[job[:3]] = measure(con, *job); print(r, round(time.time() - t), "s", flush=True)
    out = [done.get(j[:3]) or next((o for o in old if (o["area"], o["theme"], o["source"]) == j[:3]), None) for j in LIST]; out = [r for r in out if r]
    with open(FILE, "w", newline="", encoding="utf-8") as f: w = csv.DictWriter(f, list(out[0]), lineterminator="\n"); w.writeheader(); w.writerows(out)


if __name__ == "__main__": main(sys.argv[1:])
