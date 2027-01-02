"""Compare the converted tables with the publisher's own totals and the catalogue; write stats.json and stats_by_area.csv."""
import csv, gzip, importlib, json, math, random, re, urllib.parse

from . import attributes, checked, robots, safely
from .convert import OWN, account_problems, connect, converters, lit, pieces_beside, place, unpacked
from .fetch import download, get
from .provenance import catalogue

VALUE = {"speed_limits": "speed_limit", "speed_limit_areas": "speed_limit", "traffic": "aadt", "observed_speeds": "mean_speed"}


def table_stats(con, path, value, length, drawn=True):
    """One table of one area. km uses the column `length`: the publisher's section length, or the drawn line's when there
    are no publisher totals to compare with. geom_km always uses the drawn line."""
    geometry = """count(*) filter (ST_GeometryType(geometry)::varchar <> 'LINESTRING') as not_linestring,
        count(*) filter (geometry is null or ST_IsEmpty(geometry) or not ST_IsValid(geometry)) as bad_geometry,
        min(ST_XMin(geometry)) as xmin, min(ST_YMin(geometry)) as ymin,
        max(ST_XMax(geometry)) as xmax, max(ST_YMax(geometry)) as ymax""" if drawn else "0 as bad_geometry"
    q = f"""select count(*) as rows_all, count(distinct source_record_id) as distinct_ids, count({value}) as ok_rows,
        coalesce(sum({length}) filter ({value} is not null), 0) / 1000 as ok_km,
        coalesce(sum(length_m) filter ({value} is not null), 0) / 1000 as ok_geom_km,
        coalesce(sum({length}) filter ({value} is not null and len(list_intersect(flags,
            ['suspected_class_default', 'source_error_likely', 'repeated_value', 'non_inventory_direction', 'unbuilt'])) = 0), 0) / 1000 as ok_km_not_suspect,
        {geometry} from read_parquet({lit(path)})"""
    cur = con.execute(q)
    s = dict(zip([d[0] for d in cur.description], cur.fetchone()))
    s["flags"] = {f: {"rows": n, "km": round(km or 0, 1)} for f, n, km in con.execute(
        f"""select unnest(flags) f, count(*), sum({length}) / 1000 from read_parquet({lit(path)})
            group by 1 order by 1""").fetchall()}
    s["top_values"] = {}
    for cls, v, km in con.execute(f"""select functional_class, {value}, sum({length}) / 1000 km
            from read_parquet({lit(path)}) where {value} is not null group by 1, 2
            qualify row_number() over (partition by functional_class order by round(km, 6) desc, {value}) <= 3 order by 1, round(km, 6) desc, 2""").fetchall():
        s["top_values"].setdefault(cls or "none", []).append([v, round(km or 0, 1)])
    return s


def check_table(con, cfg, areas, raw, tmp):
    """Lets the source's converter set up what `expected` and `sample` read, if it has something for that."""
    for module in converters(cfg):
        if hasattr(module, "check_table"):
            module.check_table(con, cfg, areas, raw, tmp)


def km_once(con, src, value):
    """Km of the lines that have a value, each stretch counted once."""
    pieces_beside(con, f"select source_record_id id, {value} as value, geometry from {src}")
    km = con.execute("""select coalesce(sum(m / (1 + coalesce(n, 0))), 0) / 1000 from line_pieces
        left join (select s, count(*) n from line_others where along and a <> b group by s) o on o.s = line_pieces.rowid where y >= -91 and y < 91""").fetchone()[0]
    con.execute("drop table line_pieces; drop table line_others")
    return km


def file_stats(con, cfg, raw, path, table, tmp, length="length_m"):
    """For a source without publisher totals: splits by basis, direction and condition, and the length counted once."""
    value, src = VALUE[table], f"read_parquet({lit(path)})"
    s = {}
    for col in ("basis", "direction", *(["applies_when"] if cfg["tables"][table].get("applies_when") else [])):
        s[f"by_{col}"] = {k or "none": {"rows": n, "ok_rows": ok, "ok_km": round(km or 0, 1)} for k, n, ok, km in con.execute(
            f"""select {col}, count(*), count({value}), sum({length}) filter ({value} is not null) / 1000 km
                from {src} group by 1 order by km desc nulls last limit 30""").fetchall()}
    s["ok_km_by_value"] = dict(con.execute(f"""select {value}, round(sum({length}) / 1000, 1) from {src}
        where {value} is not null group by 1 order by 1""").fetchall())
    s["extra_rows"] = dict(con.execute(f"""select k, count(*) from (select unnest(json_keys(extra)) k from {src})
        group by 1 order by 2 desc""").fetchall())
    if cfg.get("geometry") == "none":
        pass  # without lines there is no telling which sections share a road
    elif table == "speed_limit_areas":
        s["ok_km_once"] = 0
        s["ok_km2_once"] = con.execute(f"""select coalesce(ST_Area_Spheroid(ST_Union_Agg(geometry)), 0) / 1e6 from {src}
            where {value} is not null""").fetchone()[0]
    else:
        s["ok_km_once"] = km_once(con, src, value)
    check_table(con, cfg, [path.stem], raw.parent, tmp)
    s["expected_rows"] = con.execute(place(cfg["expected"][table]["rows"], cfg, path.stem, raw)).fetchone()[0]
    return s


def validate(cfg, raw, out, areas, tmp, repo):
    con = connect(tmp, cfg)
    totals = json.loads((raw / "totals.json").read_text()) if cfg["fetch"].get("totals") else None
    unit_km = cfg["fetch"]["totals"]["length_unit_m"] / 1000 if totals else None
    records = catalogue(repo)
    by_area, problems, rows_csv = {}, [], []
    for area in areas:
        entry, line = {}, {"area": area}
        by_area[area] = entry
        rows_csv.append(line)
        if not totals:
            for table, t in cfg["tables"].items():
                path, where = out / table / f"{area}.parquet", f"{area} {table}"
                if table == "road_attributes":
                    s = entry[table] = attributes.stats(con, path, t["attributes"], attributes.length_of(cfg), cfg.get("geometry") != "none", each_once=True)
                    check_table(con, cfg, [area], raw, tmp)
                    count = lambda sql: con.execute(place(sql, cfg, area, raw / area)).fetchone()[0]
                    e = cfg["expected"][table]
                    s["expected"] = {"rows": count(e["rows"]), "values": {n: count(sql) for n, sql in (e.get("values") or {}).items()}}
                    problems += attributes.file_problems(where, s, s["expected"])
                    line.update({f"{n}_{k}": round(v, 1) for n, a in s["attributes"].items() for k, v in a.items()})
                    continue
                if table in OWN:
                    s = entry[table] = OWN[table].stats(con, path, table, **({"drawn": False} if cfg.get("geometry") == "none" else {}))
                    check_table(con, cfg, [area], raw, tmp)
                    s["expected_rows"] = con.execute(place(cfg["expected"][table]["rows"], cfg, area, raw / area)).fetchone()[0]
                    problems += OWN[table].problems(where, s, s["expected_rows"], no_place(cfg["expected"][table], area))
                    line.update({f"{table}_{k.replace(' ', '_')}": v["rows"] for k, v in s["kinds"].items()})
                    continue
                length = "length_source_m" if cfg.get("geometry") == "none" else "length_m"
                s = entry[table] = table_stats(con, path, VALUE[table], length, cfg.get("geometry") != "none") | file_stats(con, cfg, raw / area, path, table, tmp, length)
                if s["rows_all"] != s["expected_rows"]: problems.append(f"{where}: {s['rows_all']} rows, expected {s['expected_rows']}")
                if s["distinct_ids"] != s["rows_all"]: problems.append(f"{where}: record ids repeat")
                if s["bad_geometry"]: problems.append(f"{where}: {s['bad_geometry']} missing or invalid geometries")
                line.update({f"{table}_{k}": round(s[k], 1) for k in ("rows_all", "ok_rows", "ok_km", "ok_km_once") if k in s})
                line.update({f"{table}_{f}_rows": v["rows"] for f, v in s["flags"].items()})
            continue
        api = [r for r in totals["rows"] if r["area"] == area]
        total = {k: sum(r[k] for r in api) for k in cfg["fetch"]["totals"]["select"]}
        entry.update(network_rows=int(total["rows"]), network_km=total["length"] * unit_km)
        line.update(network_rows=int(total["rows"]), network_km=round(entry["network_km"], 1))
        for table, t in cfg["tables"].items():
            if table == "road_attributes":
                s = entry[table] = attributes.stats(con, out / table / f"{area}.parquet", t["attributes"])
                problems += attributes.problems(f"{area} {table}", s, t, total, unit_km)
                line.update({f"{n}_{k}": round(v, 1) for n, a in s["attributes"].items() for k, v in a.items()})
                continue
            s = table_stats(con, out / table / f"{area}.parquet", VALUE[table], "length_source_m")
            s["api_rows_all"], s["api_ok_rows"] = int(total[f"{table}_rows"]), int(total[f"{table}_ok_rows"])
            s["api_ok_km"] = total[f"{table}_ok_length"] * unit_km
            s["ok_pct_of_network_km"] = 100 * s["ok_km"] / entry["network_km"]
            e = (cfg.get("expected") or {}).get(table) or {}
            pct = (records.get(e.get("catalogue_id"), {}).get(e.get("pct_field")) or {}).get(area[-2:])
            s["catalogue_pct"] = pct.get("all_roads") if isinstance(pct, dict) else pct
            where = f"{area} {table}"
            if s["rows_all"] != s["api_rows_all"]: problems.append(f"{where}: {s['rows_all']} rows, API says {s['api_rows_all']}")
            if s["ok_rows"] != s["api_ok_rows"]: problems.append(f"{where}: {s['ok_rows']} usable rows, API says {s['api_ok_rows']}")
            if abs(s["ok_km"] - s["api_ok_km"]) > 0.1: problems.append(f"{where}: {s['ok_km']:.1f} km, API says {s['api_ok_km']:.1f}")
            if s["distinct_ids"] != s["rows_all"]: problems.append(f"{where}: record ids repeat")
            if s["not_linestring"] or s["bad_geometry"]:
                problems.append(f"{where}: {s['not_linestring']} not linestrings, {s['bad_geometry']} bad geometries")
            if s["catalogue_pct"] is not None and abs(s["ok_pct_of_network_km"] - s["catalogue_pct"]) > 0.06:
                problems.append(f"{where}: {s['ok_pct_of_network_km']:.2f}% of km, catalogue says {s['catalogue_pct']}%")
            entry[table] = s
            line.update({f"{table}_{k}": round(s[k], 1) for k in (
                "rows_all", "ok_rows", "ok_km", "ok_km_not_suspect", "ok_geom_km", "ok_pct_of_network_km")})
            line[f"{table}_catalogue_pct"] = s["catalogue_pct"]
            line.update({f"{table}_{f}_rows": v["rows"] for f, v in s["flags"].items()})
    nation = {"network_rows": sum(a["network_rows"] for a in by_area.values()),
              "network_km": sum(a["network_km"] for a in by_area.values())} if totals else {}
    for table in cfg["tables"]:
        if table == "road_attributes":
            nation[table] = attributes.add_up([a[table] for a in by_area.values()])
            continue
        if table in OWN:
            nation[table] = OWN[table].add_up([a[table] for a in by_area.values()])
            continue
        flags = {}
        for a in by_area.values():
            for f, v in a[table]["flags"].items():
                t = flags.setdefault(f, {"rows": 0, "km": 0})
                t["rows"] += v["rows"]
                t["km"] = round(t["km"] + v["km"], 1)
        nation[table] = {k: sum(a[table][k] for a in by_area.values()) for k in (
            "rows_all", "ok_rows", "ok_km", *(["ok_km_not_suspect"] if totals else ["ok_km_once"] if cfg.get("geometry") != "none" else []), "ok_geom_km",
            *(["ok_km2_once"] if table == "speed_limit_areas" else []))} | {"flags": flags}
        e = (cfg.get("expected") or {}).get(table) if totals else None
        if e and set(areas) == set(cfg["areas"]):
            nation[table]["catalogue"] = {k: e[k] for k in ("ok_rows", "ok_km")}
            if nation[table]["ok_rows"] != e["ok_rows"] or abs(nation[table]["ok_km"] - e["ok_km"]) > 1:
                problems.append(f"all areas {table}: {nation[table]['ok_rows']} rows {nation[table]['ok_km']:.0f} km, "
                                f"catalogue {e['ok_rows']} rows {e['ok_km']} km")
    accounts = json.loads((out / "rows.json").read_text()) if (out / "rows.json").exists() else {}  # none for a table made before 23 December 2026
    if set(areas) == set(cfg["areas"]):
        problems += account_problems(cfg, accounts, lambda sql: con.execute(place(sql, cfg, areas[0], raw)).fetchone()[0])
    stats = {"source_id": cfg["id"], "source_modified": totals["source_modified"] if totals else
             json.loads((raw / areas[0] / "state.json").read_text())["source_modified"], "areas": len(areas),
             "total": nation, "problems": problems, "by_area": by_area}
    safely.data(out / "stats.json", json.dumps(stats, indent=1, default=str).encode())
    names = list(dict.fromkeys(k for r in rows_csv for k in r))
    with open(out / "stats_by_area.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, names, restval=0)
        w.writeheader()
        w.writerows(rows_csv)
    print(json.dumps(nation, indent=1, default=str))
    print("\n".join(problems) or "no problems")
    return problems


def max_offset_m(a, b, by_shape=False):
    """Largest distance between corresponding points of two GeoJSON lines, in metres; None if they do not correspond.
    by_shape: when they do not, or are drawn the other way, the largest distance from a point of either line to the other line."""
    def points(g):
        def flat(c):
            return [c] if isinstance(c[0], (int, float)) else [p for part in c for p in flat(part)]
        return flat(json.loads(g)["coordinates"])
    a, b = points(a), points(b)
    pairs = None if len(a) != len(b) else max(
        math.hypot((p[0] - q[0]) * math.cos(math.radians(p[1])), p[1] - q[1]) * 111195 for p, q in zip(a, b))
    if not by_shape or len(a) == 1 or len(b) == 1 or (pairs is not None and pairs < 1):
        return pairs
    shape = max(to_line_m(p, y) for x, y in ((a, b), (b, a)) for p in x)
    return shape if pairs is None else min(pairs, shape)


def to_line_m(p, line):
    """Distance in metres from a point to the nearest place on a line of lon/lat points."""
    k = math.cos(math.radians(p[1]))
    xy = [((q[0] - p[0]) * k * 111195, (q[1] - p[1]) * 111195) for q in line]
    best = math.inf
    for (x0, y0), (x1, y1) in zip(xy, xy[1:]):
        dx, dy = x1 - x0, y1 - y0
        t = min(1, max(0, -(x0 * dx + y0 * dy) / (dx * dx + dy * dy))) if dx or dy else 0
        best = min(best, math.hypot(x0 + t * dx, y0 + t * dy))
    return best


def no_place(expected, area):
    """`no_place` in the config: how many rows of an area are meant to have no place; one number, or {area: number}."""
    n = expected.get("no_place", 0)
    return n.get(area, 0) if isinstance(n, dict) else n


def check_file_sample(cfg, raw, out, areas, tmp, n=30, seed=None):
    """Random converted rows against another copy of the publisher's data (`sample` in the config): SQL that returns id,
    original value and EPSG:4326 line. {ids} are the sampled ids, {file} the reply to `url` if there is one. `requests` is
    for several of them: {name: {url, params, headers, key: column}}, where {ids} in params are the sampled rows' `key` and {name}
    in the SQL is the reply. {unpacked} is the folder with the contents of the zips under `unpack`, for a source with one area."""
    if "{unpacked}" in str(cfg["sample"]["sql"]):
        if len(cfg["areas"]) > 1 or not cfg.get("unpack"): raise ValueError(f"{cfg['id']}: {{unpacked}} in `sample` needs `unpack` and one area")
        with unpacked(cfg, raw / areas[0], tmp) as c:
            return check_file_sample(c, raw, out, areas, tmp, n, seed)
    con, c = connect(tmp, cfg), cfg["sample"]
    robots.decided(cfg, raw)
    seed = random.randrange(10**6) if seed is None else seed
    report = {"seed": seed, "against": c["against"]}
    for table in cfg["tables"]:
        value = attributes.originals(cfg["tables"][table]) if table == "road_attributes" else OWN[table].original(table) if table in OWN else f"{VALUE[table]}_original"
        files = [str(out / table / f"{a}.parquet") for a in areas]
        con.execute(f"""create or replace temp table mine as select source_record_id id, {value} original, *
            from read_parquet({files}) where {'true' if cfg.get('geometry') == 'none' else 'geometry is not null'} and {c.get('where', 'true')}
            order by hash(source_record_id || '{seed}') limit {n}""")
        if cfg.get("geometry") == "none":
            con.execute("alter table mine add column geometry geometry")
        ids = [r[0] for r in con.execute("select id from mine order by id").fetchall()]
        used = [r[0] for r in con.execute("select distinct area from mine order by 1").fetchall()]
        check_table(con, cfg, used, raw, tmp)
        sql = " union all ".join(dict.fromkeys(place(c["sql"][table] if isinstance(c["sql"], dict) else c["sql"], cfg, a, raw / a) for a in used))
        sql = sql.replace("{ids}", ", ".join(map(lit, ids)))
        for name, r in (c.get("requests") or ({"file": c} if c.get("url") else {})).items():
            keys = [r_[0] for r_ in con.execute(f"select {r['key']} from mine order by id").fetchall()] if r.get("key") else ids
            keys = ",".join(dict.fromkeys(k.split(":")[0] for k in keys))
            body, _ = get(r["url"], {k: str(v).replace("{ids}", keys) for k, v in r["params"].items()}, r.get("headers"))
            reply = tmp / f"{cfg['id']}_sample_{name}"
            reply.write_bytes(gzip.decompress(body))
            sql = sql.replace(f"{{{name}}}", checked.inner(reply))
        for n_, url in enumerate(sorted({re.match(r".*?\.(?:zip|kmz)(?=/)|.*", u).group(0) for u in re.findall(r"/vsicurl/(https?://[^\s'\"]+)", sql)})):
            there = f"{cfg['id']}_sample_{n_}_{urllib.parse.unquote(url).rpartition('/')[2]}"  # GDAL would ask by itself, unseen by hosts.py, so the file is fetched whole first
            download(tmp, there, url)
            sql = sql.replace(f"/vsicurl/{url}", checked.inner(tmp / there))
        con.execute(f"create or replace temp table theirs as select * from ({sql}) t(id, original, geometry)")
        result = []
        for rid, there, a, b, ga, gb in con.execute("""select id, t.id is not null, m.original, t.original, ST_AsGeoJSON(m.geometry),
                ST_AsGeoJSON(t.geometry) from mine m left join theirs t using (id) order by id""").fetchall():
            if cfg.get("geometry") == "none":
                result.append({"id": rid, "original": a, "theirs": b, "mismatch": ["not in the other copy"] if not there else ["value"] if a != b else []})
                continue
            metres = None if gb is None else max_offset_m(ga, gb, c.get("by_shape", False))
            bad = ["not in the other copy"] if gb is None else (["value"] if a != b else []) + (
                ["geometry"] if metres is None or metres > c["max_offset_m"] else [])
            result.append({"id": rid, "original": a, "theirs": b, "max_offset_m": metres, "mismatch": bad})
        report[table] = {"checked": len(result), "matching": sum(not r["mismatch"] for r in result), "rows": result}
        print(table, f"{report[table]['matching']}/{len(result)} match {c['against']}; largest offset "
              f"{max((r.get('max_offset_m') or 0 for r in result), default=0):.3f} m")
    safely.data(out / "sample_check.json", json.dumps(report, indent=1).encode())


def check_sample(cfg, raw, out, areas, tmp, n=30, seed=None):
    """Random converted rows against the live API, by record id: value, area, length and every coordinate."""
    con, f = connect(tmp), cfg["fetch"]
    robots.decided(cfg, raw)
    seed = random.randrange(10**6) if seed is None else seed
    report = {"seed": seed}
    for table, t in cfg["tables"].items():
        files = [str(out / table / f"{a}.parquet") for a in areas]
        if table == "road_attributes":
            result = attributes.sample(con, cfg, t, files, seed, n, get)
            report[table] = {"checked": len(result), "matching": sum(not r["mismatch"] for r in result), "rows": result}
            print(table, f"{report[table]['matching']}/{len(result)} match the live API")
            continue
        rows = con.execute(f"""select source_record_id, area, {t['value']}_original, {VALUE[table]}, length_source_m,
            ST_AsText(geometry) from (select * from read_parquet({files})
            order by hash(source_record_id || '{seed}') limit {n})""").fetchall()
        body, _ = get(f["url"] + ".csv", {"$select": f"{f['key']},{f['area_column']},{t['value']},sectionlength,line",
                                          "$where": f"{f['key']} in ({','.join(r[0] for r in rows)})"})
        live = {r[f["key"]]: r for r in csv.DictReader(gzip.decompress(body).decode().splitlines())}
        result = []
        for rid, area, original, value, length, wkt in rows:
            r, bad = live.get(rid), []
            if r is None:
                bad = ["not in the live API"]
            else:
                if r[t["value"]] != original: bad.append(f"value {r[t['value']]} != {original}")
                lo, hi = t["valid_range"]
                want = float(original) if lo <= float(original) <= hi else None
                if value != want: bad.append(f"normalised {value} != {want}")
                if str(cfg["areas"][area]) != r[f["area_column"]]: bad.append("area")
                if abs(float(r["sectionlength"]) * f["totals"]["length_unit_m"] - length) > 1e-6: bad.append("length")
                a, b = ([[float(x) for x in p.split()] for p in w[w.index("(") + 1:-1].split(",")] for w in (r["line"], wkt))
                if len(a) != len(b) or any(abs(x - y) > 1e-9 for p, q in zip(a, b) for x, y in zip(p, q)): bad.append("geometry")
            result.append({"id": rid, "area": area, "original": original, "value": value, "mismatch": bad})
        report[table] = {"checked": len(result), "matching": sum(not r["mismatch"] for r in result), "rows": result}
        print(table, f"{report[table]['matching']}/{len(result)} match the live API")
    safely.data(out / "sample_check.json", json.dumps(report, indent=1).encode())
