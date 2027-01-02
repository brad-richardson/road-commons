"""Numbers about every table of an edition, held against the edition before: what is new, what changed much, what cannot be right.

    uv run --with shapely python -m rst.quality <edition folder or its index.csv> [--to <folder>] [--base <folder>] [--only <source> ...] [--no-pairs]
    uv run --with shapely python -m rst.quality --converted [...]        every table in $RST_DATA/out as it stands, before there is an edition

A table is read from the edition's own files where they are at hand, else made from $RST_DATA/out by the same rules as in the release (split, leave_out, superseded_by, years of HPMS), without row_key. Nothing is written
outside --to (default $RST_DATA/quality/<edition>):

    metrics.csv       a row for each table: rows, km, places outside the country, repeated rows, texts that are no word of ours, two columns that say the same, and for each value its share, median, ends
    values.csv        a row for each value of each table, with its most frequent values
    index_check.csv   where the index and the rows do not agree
    pairs.csv         two tables on the same road: how often they agree, and the ratio where they do not (rst/quality_pairs.py)
    changes.csv       what to look at, against metrics.csv and pairs.csv of --base (default rst/quality_base, the last edition that was looked at)

What was measured stays in <to>/cache and is taken again while the table, the rules and the code that measures are the same."""
import argparse, collections, csv, hashlib, inspect, json, os, pathlib, re, sys, time

from . import editions, hpms_years, overture_form, places, provenance, public_names, release, row_key
from .borders import OWN_CODE
from .convert import connect, lit

REPO = pathlib.Path(__file__).resolve().parents[1]
BASE = REPO / "rst/quality_base"
NUM = {"speed_limits": ["speed_limit"], "speed_limit_areas": ["speed_limit"], "observed_speeds": ["mean_speed"],
       "traffic": ["aadt", "aadt_single_unit_trucks", "aadt_combination_trucks", "heavy_share_pct", "k_factor_pct", "directional_factor_pct", "count_year"],
       "road_attributes": ["lane_count", "lane_count_forward", "lane_count_backward", "lane_count_one_direction", "iri_m_per_km", "lane_width_m", "carriageway_width_m", "paved_width_m", "road_width_m", "width_unspecified_m",
                           "road_reserve_width_m", "median_width_m", "shoulder_width_right_m", "shoulder_width_left_m"]}
WORD = {"road_attributes": ["surface", "access_control", "median", "shoulder"]}
ALLOWED = {"direction": "both forward backward one_way unknown", "basis": "posted statutory_default counted estimated unknown", "speed_limit_unit": "km/h mph",
           "surface": "asphalt concrete chipseal paving_stones sett metal wood paved compacted gravel dirt unpaved other", "access_control": "full partial none", "median": "none unprotected curbed barrier",
           "shoulder": "none asphalt concrete stabilized earth combination curb", "functional_class": None, "road_type": None, "aadt_unit": None}
REQUIRED = ["country", "direction", "basis", "speed_limit_unit", "aadt_unit"]
# Between these the median of a whole table should lie; a table outside of them has mostly a wrong unit, or the column of something else.
LIKELY = {"speed_limit": (15, 130), "mean_speed": (10, 130), "aadt": (20, 100000), "heavy_share_pct": (0.5, 50), "k_factor_pct": (5, 20), "directional_factor_pct": (50, 80), "lane_count": (1, 4),
          "lane_count_forward": (1, 3), "lane_count_backward": (1, 3), "lane_count_one_direction": (1, 4), "iri_m_per_km": (0.5, 10), "lane_width_m": (2.4, 4.6), "carriageway_width_m": (2.5, 25), "paved_width_m": (2.5, 30),
          "road_width_m": (2.5, 35), "width_unspecified_m": (2.5, 35), "road_reserve_width_m": (4, 120), "median_width_m": (0.3, 40), "shoulder_width_right_m": (0.2, 4.5), "shoulder_width_left_m": (0.2, 4.5)}
# Rows of a table that ought to be none. Some publishers have a few for ever, so changes.csv names them where they are new or grew.
OUGHT_TO_BE_NONE = {"dup_row_key": "keys that stand on two rows", "dup_exact": "rows that repeat another one", "years_future": "rows of a year that has not come", "null_direction": "rows with a value and no direction",
                    "null_basis": "rows with a value and no basis", "null_country": "rows without a country", "null_speed_limit_unit": "limits without a unit", "null_aadt_unit": "volumes without a unit",
                    "null_id_license": "rows without record id, source, license or day", "length_off": "rows whose length_m is not that of the line", "trucks_above_all": "rows with more trucks than vehicles",
                    "rows_over_100km": "rows longer than 100 km", "rows_outside": "rows outside the country or state"}
SAME_IN_TWO = 0.5      # share of the rows in which two columns say the same number
MANY = 200             # rows from which on one value everywhere is worth a line
CHANGED = {"share": 0.1, "km": 0.1, "median": 0.15, "p99": 0.5, "equal": 0.1}


def key(r):
    return "__".join((r["id"], r["country"], r["state"], r["theme"]))


def part_of(r):
    return r["country"].upper() + ("" if r["state"] == "countrywide" else "-" + r["state"].upper())


def words(d):
    return json.dumps(d, ensure_ascii=False, default=str) if d else ""


def converted(con, repo, data):
    """Rows like those of an index, for every table in out/. No source gives way to another here, and nothing is there to compare the numbers with."""
    cat, out, seen = provenance.catalogue(repo), [], set()
    split = {(k["source"], k["area"]): k for k in release.known_of(repo, "split")}
    for cfg, record_of, _ in release.configs(repo, cat):
        for theme in cfg["tables"]:
            for area in cfg["areas"]:
                table = data / "out" / cfg["id"] / theme / f"{area}.parquet"
                if theme not in NUM or not table.exists() or table in seen:
                    continue
                seen.add(table)
                for part, _ in release.parts_of(con, split.get((cfg["id"], area)), [table], area):
                    country, _, state = part.lower().partition("-")
                    out.append({"id": record_of(area)["id"], "country": country, "state": state or "countrywide", "theme": theme, "group": "out", "shape": "", "edition": time.strftime("%Y-%m"), "bytes": table.stat().st_size})
    return out


class Tables:
    """SQL of the released form of each table that the index names."""
    def __init__(self, con, index, repo, data, root, tmp):
        self.con, self.repo, self.data, self.root, self.tmp, self.used = con, repo, data, root, tmp, set()
        self.cfg = {rec["id"]: (cfg, record_of) for cfg, record_of, records in release.configs(repo, provenance.catalogue(repo)) for rec in records}
        self.goes = {r["id"]: r["group"] for r in index if r["group"] != "out"}  # editions up to release.LAST_ALIKE have two folders, and a source gave way only to one in its own
        known = lambda kind: release.known_of(repo, kind)
        self.split, self.region = {(k["source"], k["area"]): k for k in known("split")}, {(k["source"], k["region"]): k["area"] for k in known("regions")}
        self.leave = known("leave_out")
        code = [pathlib.Path(overture_form.__file__), pathlib.Path(hpms_years.__file__), hpms_years.FILE, repo / "rst/release_known.yaml"]
        how = "".join(map(inspect.getsource, (measure, same_columns, against_index, Outlines))) + repr((NUM, WORD, ALLOWED, REQUIRED, SAME_IN_TWO, MANY))
        self.code = b"".join(p.read_bytes() for p in code if p.exists()) + how.encode()

    def released(self, r):
        """The edition's own file, if it is here."""
        path = self.root / r["path"] if self.root and r.get("path") else None
        return path if path and path.exists() else None

    def found(self, r):
        """(config, area of the config, SQL for the rows of the part, file in out/)."""
        part, (cfg, _) = part_of(r), self.cfg[r["id"]]
        area, where = self.region.get((cfg["id"], part), part), []
        if area not in cfg["areas"] and (s := self.split.get((cfg["id"], r["country"].upper()))):
            area = r["country"].upper()
            where.append(f"({s['by']}) = {lit(part.split('-', 1)[1])}")
        return cfg, area, where, self.data / "out" / cfg["id"] / r["theme"] / f"{area}.parquet"

    def stamp(self, r):
        """Changes when the table, the rules or the code do."""
        path = self.released(r) or self.found(r)[3]
        files = [path] if self.cfg[r["id"]][0]["id"] not in hpms_years.FILLS or self.released(r) else self.years(r["theme"])
        said = [str(p) + str((s := p.stat()).st_size) + str(s.st_mtime_ns) for p in files] + [json.dumps(self.rules(r), sort_keys=True, default=str)] + [str(r.get(k)) for k in ("rows", "km", "flags", "attributes")]
        return hashlib.sha256("|".join(said).encode() + self.code).hexdigest()[:20]

    def years(self, theme):
        return [f for s in hpms_years.sources(theme).values() for a in hpms_years.states(theme) if (f := self.data / "out" / s / theme / f"{a}.parquet").exists()]

    def rules(self, r):
        cfg, area, _, _ = self.found(r)
        return release.rules_of(self.cfg[r["id"]][1](area), area, cfg["tables"], {i for i, group in self.goes.items() if group == r["group"]}).get(r["theme"], []) if r["group"] != "out" else []

    def sql(self, r):
        if path := self.released(r):
            return f"select * from read_parquet({lit(path)})"
        theme, (cfg, area, where, table) = r["theme"], self.found(r)
        if not table.exists():
            raise FileNotFoundError(f"{cfg['id']}/{theme}/{area}.parquet is neither in the edition's folder nor in out/")
        if cfg["id"] in hpms_years.FILLS and r["group"] != "out":
            if theme not in self.used:
                hpms_years.rows_to_use(self.con, self.years(theme), theme)
                self.used.add(theme)
            hpms_years.only_new(self.con, table, theme, new := self.tmp / f"fill.{os.getpid()}.parquet")
            table = new
        rules = self.rules(r)
        if rules and not all(map(editions.simple, rules)):
            editions.apply(self.con, self.repo, cfg["id"], area, theme, table, rules, new := self.tmp / f"rules.{os.getpid()}.parquet")
            table = new
        else:
            where += [f"({x['keep']})" for x in rules]
        where += [f"not coalesce(({k['rows']}), false)" for k in self.leave if (k["source"], k["area"], k["theme"]) == (cfg["id"], area, theme) and k.get("rows")]
        src = f"(select * replace ({lit(part_of(r))} as area) from read_parquet({lit(table)}) where {' and '.join(where) or 'true'})"
        return overture_form.select(self.con, src, r["id"], release.doubtful(cfg["id"], area, theme, []))


class Outlines:
    """The country or state of a table, with the margin of rst/borders.py; none without its file or without shapely."""
    def __init__(self, con, data):
        self.con, self.file, self.last, self.lacks = con, data / "borders/overture_borders.parquet", (None, None, None), ""
        try:
            import shapely  # noqa: F401
        except ImportError:
            self.lacks = "shapely"
        if not self.file.exists():
            self.lacks = str(self.file)

    def of(self, part):
        import shapely
        if self.last[0] != part:
            code = OWN_CODE.get(part)
            for country, state in [(code, None)] * bool(code) + [(part[:2], part)] * ("-" in part) + [(part[:2], None)]:
                if got := self.con.execute("select ST_AsWKB(near) from read_parquet($f) where country = $c and state is not distinct from $s", {"f": str(self.file), "c": country, "s": state}).fetchone():
                    break
            shape = shapely.from_wkb(bytes(got[0])) if got else None
            if shape is not None:
                shapely.prepare(shape)
            self.last = (part, shape, "none" if not got else "state" if state else "country")
        return self.last[1:]

    def outside(self, part):
        """Rows and km of the table `s` that begin outside; one place for each cell of 0.005 degrees is asked."""
        if self.lacks:
            return {}
        import numpy as np, shapely
        got = self.con.execute("select any_value(x0), any_value(y0), count(*), coalesce(sum(m), 0) / 1000 from s where not no_g group by round(x0 / 0.005), round(y0 / 0.005)").fetchall()
        shape, kind = self.of(part)
        if shape is None or not got:
            return {}
        at = np.array(got, dtype=float)
        off = ~shapely.contains_xy(shape, at[:, 0], at[:, 1])
        return {"rows_outside": int(at[off, 2].sum()), "km_outside": round(float(at[off, 3].sum()), 1), "outline": kind}


def measure(con, sql, r, outlines, this_year):
    """{"table": metrics, "values": one for each value, "diff": {what: [the index, the rows]}} of one table in its released form."""
    theme, out = r["theme"], {}
    con.execute("create or replace temp view v as " + sql)
    cols = {c: ty for c, ty, *_ in con.execute("describe v").fetchall()}
    nums, texts_of, drawn, of_road = [c for c in NUM[theme] if c in cols], [c for c in WORD.get(theme, []) if c in cols], "geometry" in cols, theme == "road_attributes"
    texts = [c for c in ALLOWED if c in cols and c not in texts_of]
    value = f"coalesce({', '.join(f'{c}::varchar' for c in (nums + texts_of if of_road else nums[:1]))}{', extra->>$$width_class$$' if of_road and 'extra' in cols else ''}, null) is not null"
    # meters by the ellipsoid's radii at the middle of each line, and not by DuckDB's own function, which made length_m
    mid = "radians((ST_YMin(geometry) + ST_YMax(geometry)) / 2)"
    own = f"case when ST_Dimension(geometry) = 1 then ST_Length(ST_Affine(ST_Force2D(geometry), 111412.84 * cos({mid}) - 93.5 * cos(3 * {mid}), 0, 0, 111132.92 - 559.82 * cos(2 * {mid}), 0, 0)) end"
    shape = (f"{own} as own_m, ST_Dimension(geometry) as dim, ST_XMin(geometry) as x0, ST_XMax(geometry) as x1, ST_YMin(geometry) as y0, ST_YMax(geometry) as y1, geometry is null or ST_IsEmpty(geometry) as no_g, hash(ST_AsWKB(geometry)) as hg"
             if drawn else "null::double as own_m, null::int as dim, null::double as x0, null::double as x1, null::double as y0, null::double as y1, true as no_g, null::ubigint as hg")
    second = "coalesce(list_contains(quality_flags, 'second_side'), false)"
    keep = [c for c in dict.fromkeys((*nums, *texts_of, *texts, "country", "region", "direction", "basis", "year", "length_m", "length_source_m", "quality_flags", "route_id", "route_from", "route_to", "applies_when",
                                      "functional_class_original", "measured_date", "row_key")) if c in cols]
    con.execute(f"""create or replace temp table s as select {', '.join(keep)}, names.primary as name, sources[1].record_id as rid, sources[1].dataset as ds, sources[1].license as lic, sources[1].version as ver,
        {value} as ok, {shape}, case when {second} then 0 else {'length_m' if drawn else 'length_source_m'} end::double as m from v""")
    q = lambda s: con.execute(s).fetchone()
    exact = ", ".join(f"coalesce({c}::varchar, '~')" for c in keep if c not in ("quality_flags", "row_key"))
    place = f"hash(hg, direction{', applies_when' if 'applies_when' in cols else ''}, route_id, route_from, route_to)"
    n, ok, km, own_km, src_km, no_len, long_, far, nog, d_id, d_line, d_full, future, old, no_year, y0, y1, off, lines = q(f"""select count(*), count(*) filter (ok), coalesce(sum(m) filter (ok), 0) / 1000,
        sum(own_m) filter (ok and not {second}) / 1000, sum(length_source_m) filter (ok) / 1000, count(*) filter (dim = 1 and coalesce(length_m, 0) = 0), count(*) filter (length_m > 100000), max(length_m) / 1000,
        count(*) filter (no_g), count(*) - count(distinct rid), count(*) filter (not no_g) - count(distinct {place}) filter (not no_g), count(*) - count(distinct hash({exact}, coalesce(name, '~'), coalesce(hg, 0))),
        count(*) filter (year > {this_year}), count(*) filter (year < 1990), count(*) filter (year is null), min(year), max(year), count(*) filter (own_m > 0 and abs(own_m - length_m) > 1 + 0.01 * own_m), count(*) filter (dim = 1) from s""")
    of = lambda x: round(x / n, 5) if n else ""
    out |= {"rows": n, "rows_with_value": ok, "km": round(km, 1), "km_measured": round(own_km or 0, 1), "km_publisher": round(src_km, 1) if src_km is not None else "", "share_no_length": of(no_len), "rows_over_100km": long_,
            "longest_km": round(far or 0, 1), "share_no_geometry": of(nog), "dup_record_id": d_id, "dup_line_place_direction": d_line, "dup_exact": d_full, "years_future": future, "years_before_1990": old,
            "share_no_year": of(no_year), "year_min": y0, "year_max": y1, "columns": len(cols) + ("row_key" not in cols), "length_off": off}
    if "row_key" in keep:
        out["dup_row_key"] = q("select count(*) - count(distinct row_key) from s")[0]
    out |= {f"null_{c}": q(f"select count(*) from s where ok and {c} is null")[0] for c in REQUIRED if c in cols and not (of_road and c == "basis")}
    out["null_id_license"] = q("select count(*) from s where rid is null or ds is null or lic is null or ver is null")[0]
    out["dataset"], out["license_in_rows"], out["version"] = (";".join(sorted(map(str, x or []))) for x in q("select list(distinct ds), list(distinct lic), list(distinct ver) from s"))
    out["words_not_allowed"] = words({c: dict(bad) for c in texts + texts_of if ALLOWED[c] and (bad := con.execute(
        f"select {c}, count(*) from s where {c} is not null and {c} not in ({', '.join(map(lit, ALLOWED[c].split()))}) group by 1").fetchall())})
    kinds = {c: {k or "none": x for k, x in con.execute(f"select {c}, count(*) from s where ok group by 1 order by 2 desc, 1 limit 25").fetchall()} for c in texts}
    if "aadt" in nums:
        if {"aadt_single_unit_trucks", "aadt_combination_trucks"} <= set(nums):
            out["trucks_above_all"] = q("select count(*) from s where aadt is not null and coalesce(aadt_single_unit_trucks, 0) + coalesce(aadt_combination_trucks, 0) > aadt")[0]
        out["median_aadt_by_class"] = words({k or "none": [x, y] for k, x, y in con.execute("select functional_class, count(*), median(aadt) from s where aadt is not null group by 1 order by 2 desc").fetchall()} if "functional_class" in cols else {})
    values, alone = [], []
    for c in nums + texts_of:
        top = con.execute(f"select {c}, count(*), sum(m) / 1000 from s where {c} is not null group by 1 order by 2 desc, 1 limit 25").fetchall()
        if not top:
            values.append({"column": c, "rows": 0})
            continue
        k, d, length = q(f"select count({c}), count(distinct {c}), sum(m) filter ({c} is not null) / 1000 from s")
        v = {"column": c, "rows": k, "share": round(k / n, 4), "km": round(length or 0, 1), "distinct": d, "mode": top[0][0], "mode_share": round(top[0][1] / k, 4), "top": json.dumps([[x, y, round(z or 0, 1)] for x, y, z in top])}
        if c in nums:
            v |= dict(zip(("min", "p1", "median", "p99", "max", "median_direction_both"), q(f"""select min({c}), quantile_disc({c}, 0.01), quantile_disc({c}, 0.5), quantile_disc({c}, 0.99), max({c}),
                {f"quantile_disc({c}, 0.5) filter (direction = 'both')" if 'direction' in cols else 'null'} from s""")))
        if d == 1 and k >= MANY:
            alone.append(f"{c} = {top[0][0]}")
        values.append(v)
    out["one_value"] = "; ".join(alone)
    out["equal_columns"] = "; ".join(same_columns(con, [v["column"] for v in values if v["rows"] and v["column"] in nums]))
    if drawn:
        out |= outlines.outside(part_of(r))
        box = q("select min(x0), min(y0), max(x1), max(y1) from s")
        out["box"] = " ".join(f"{x:.3f}" for x in box) if box[0] is not None else ""
    flags = dict(con.execute("select f, count(*) from (select unnest(quality_flags) f from s) group by 1 order by 1").fetchall())
    out["flags"] = words(flags)
    diff = against_index(r, out, values, kinds, flags, lines) if "rows" in r else {}
    return {"table": out, "values": values, "diff": diff}


def same_columns(con, columns):
    """["a = b 0.63"]: two columns of numbers with the same number in more than half of the rows that have both; one of them is probably the other's."""
    side = lambda c: re.sub(r"_(left|right|forward|backward|one_direction)", "", c)   # the two sides of a road are mostly alike
    pairs = [(a, b) for i, a in enumerate(columns) for b in columns[i + 1:] if side(a) != side(b) or side(a) == a]
    if not pairs:
        return []
    got = con.execute("select " + ", ".join(f"count(*) filter ({a} <> 0 and {b} is not null), count(*) filter ({a} <> 0 and {a} = {b})" for a, b in pairs) + " from s").fetchone()
    return [f"{a} = {b} {e / n:.2f}" for (a, b), n, e in zip(pairs, got[::2], got[1::2]) if n >= MANY / 2 and e / n > SAME_IN_TWO]


def against_index(r, out, values, kinds, flags, lines):
    diff = {}

    def same(name, x, y, slack=0.0):
        if abs(float(x or 0) - float(y or 0)) > slack:
            diff[name] = [x, y]
    same("rows", r["rows"], out["rows"])
    same("rows_with_value", r["rows_with_value"], out["rows_with_value"])
    same("km", r["km"], out["km"], 0.11)
    same("columns", r["columns"], out["columns"])
    if lines:
        same("km measured here", r["km"], out["km_measured"], 0.5 + 0.005 * float(r["km"]))
    read = lambda c: {k: v["rows"] for k, v in json.loads(r[c] or "{}").items() if c != "flags" or k != "none"}
    for name, mine in (("basis", kinds.get("basis", {})), ("flags", flags), ("attributes", {v["column"]: v["rows"] for v in values if v["rows"]})):
        if (theirs := read(name)) != mine and (theirs or name == "flags"):
            diff[name] = [{k: v for k, v in theirs.items() if mine.get(k) != v}, {k: v for k, v in mine.items() if theirs.get(k) != v}]
    for name, mine in (("id", "dataset"), ("license", "license_in_rows")):
        if out[mine] != r[name]:
            diff[name] = [r[name], out[mine]]
    return diff


# ---- what is new

def number(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def before_of(now, before, place):
    """A function that finds the row of the edition before: the one with the same place(row, name), else that of the same source in a year that is no longer there. name: what a source is called, its id or its family."""
    there, had = {place(r, str) for r in now}, {place(r, str): r for r in before}
    family = {place(r, row_key.family): r for k, r in had.items() if k not in there}
    return lambda r: had.get(place(r, str)) or family.get(place(r, row_key.family))


def off(a, b, much):
    """Whether two numbers differ by more than this share of the smaller one."""
    return a != b and (min(a, b) <= 0 or max(a, b) / min(a, b) > 1 + much)


def compare(now, before):
    """Rows of changes.csv for metrics.csv of two editions. A table whose source has a new year in its name is held against the one of the year before."""
    place = lambda r, name: (name(r["id"]), r["country"], r["state"], r["theme"])
    out, find, met = [], before_of(now, before, place), set()
    say = lambda kind, r, column, a, b, why: out.append({"kind": kind, **{k: r[k] for k in ("id", "country", "state", "theme")}, "column": column, "before": a, "now": b, "why": why})
    for r in now:
        if o := find(r) or {}:
            met.add(place(o, str))
        if r.get("note", "").startswith("Error"):
            say("fault", r, "", "", r["note"], "not measured")
            continue
        if r.get("note"):
            say("fault", r, "", "", r["note"], "see index_check.csv")
        if not o:
            say("new", r, "km", "", r["km"], f"a table that was not there, {r['rows']} rows")
        if r["words_not_allowed"] not in ("", o.get("words_not_allowed", "")):
            say("fault", r, "", o.get("words_not_allowed", ""), r["words_not_allowed"], "a word that FIELDS.md does not know")
        for c, why in OUGHT_TO_BE_NONE.items():
            a, b = number(o.get(c)) or 0, number(r.get(c)) or 0
            if b > a * 1.1 + (10 if a else 0):
                say("fault", r, c, int(a) if o else "", int(b), why)
        for c, why in (("one_value", "one value in every row that has one"), ("equal_columns", "two columns with the same number in most rows")):
            pair = lambda x: x.rsplit(" ", 1)[0] if c == "equal_columns" else x
            old = {pair(x) for x in o.get(c, "").split("; ")}
            for x in filter(None, r.get(c, "").split("; ")):
                if pair(x) not in old:
                    say("fault", r, "", "", x, why)
        if o:
            for c in ("rows_with_value", "km"):
                a, b = number(o[c]), number(r[c])
                if a is not None and b is not None and off(a, b, CHANGED["km"]):
                    say("changed", r, c, o[c], r[c], "by more than a tenth")
        for c in (x.removesuffix(".share") for x in r if x.endswith(".share")):
            get = lambda d, k: number(d.get(f"{c}.{k}"))
            a, b = get(o, "share") or 0, get(r, "share") or 0
            if o and abs(a - b) >= CHANGED["share"]:
                say("changed", r, c, a, b, "share of the rows that have it")
            a, b = get(o, "median"), get(r, "median")
            if b is not None and c in LIKELY and not LIKELY[c][0] <= b <= LIKELY[c][1] and (a is None or LIKELY[c][0] <= a <= LIKELY[c][1]):
                say("fault", r, c, "" if a is None else a, b, f"the median is not between {LIKELY[c][0]} and {LIKELY[c][1]}")
            for k in ("median", "p99"):
                a, b = get(o, k), get(r, k)
                if a is not None and b is not None and off(a, b, CHANGED[k]):
                    say("changed", r, c, a, b, f"{k} of the values")
    for o in before:
        if place(o, str) not in met:
            say("gone", o, "km", o["km"], "", "a table that is not there any more")
    return out


def strange(p):
    """What makes a row of pairs.csv worth a look, or "": the two tables disagree by one and the same factor, or hardly ever agree."""
    if (number(p["compared"]) or 0) < 50:
        return ""
    at = {k.removeprefix("at_"): number(v) for k, v in p.items() if k.startswith("at_") and k != "at_1" and number(v) is not None}
    factor, share = max(at.items(), key=lambda x: x[1], default=("", 0))
    if share >= 0.4:
        return f"{share:.0%} of b are {factor} times a"
    return "they rarely agree" if number(p["equal"]) < 0.3 else ""


def compare_pairs(now, before):
    place = lambda p, name: (p["country"], p["theme"], p["value"], *(name(i) + rest for i, _, rest in (p[x].partition("__") for x in ("a", "b"))))
    find, out = before_of(now, before, place), []
    for p in now:
        o, why = find(p), strange(p)
        a = {"id": p["a"].split("__")[0], "country": p["country"], "state": p["a"].split("__")[2], "theme": p["theme"], "column": p["value"], "before": o["equal"] if o else "", "now": p["equal"]}
        if why and not (o and strange(o)):
            out.append({"kind": "pair"} | a | {"why": f"{why}; b is {p['b'].split('__')[0]}, {p['compared']} places"})
        elif o and min(number(o["compared"]), number(p["compared"])) >= 100 and abs(number(o["equal"]) - number(p["equal"])) >= CHANGED["equal"]:
            out.append({"kind": "changed"} | a | {"why": f"agrees with {p['b'].split('__')[0]} on another share of the places"})
    return out


# ---- the run

def write_csv(path, rows, columns=()):
    cols = list(dict.fromkeys([*columns, *(c for x in rows for c in x)]))
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, cols, restval="", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def read_csv(path):
    csv.field_size_limit(1 << 24)
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def write_metrics(index, results, to):
    rows, values, bad = [], [], []
    for r in index:
        head, d = {k: r[k] for k in ("id", "country", "state", "theme")}, results[key(r)]
        if "error" in d:
            rows.append(head | {"note": d["error"]})
            continue
        main = {f"{v['column']}.{k}": v.get(k, "") for v in d["values"] for k in ("share", "distinct", "mode", "mode_share", "p1", "median", "p99", "max")}
        rows.append(head | {"note": "differs from index: " + ", ".join(d["diff"]) if d["diff"] else ""} | d["table"] | main)
        values += [head | v for v in d["values"]]
        bad += [head | {"what": k, "index": words(v[0])[:600], "rows_say": words(v[1])[:600]} for k, v in d["diff"].items()]
    write_csv(to / "metrics.csv", rows, ("id", "country", "state", "theme", "note"))
    write_csv(to / "values.csv", values)
    write_csv(to / "index_check.csv", bad, ("id", "country", "state", "theme", "what", "index", "rows_say"))
    return read_csv(to / "metrics.csv")  # as texts, like the base


def summary(changes):
    """One line for each finding, with the number of tables, so that fifty states with the same one are one line."""
    order, found = ("fault", "pair", "changed", "new", "gone"), collections.defaultdict(list)
    for c in changes:
        found[c["kind"], c["id"], c["theme"], c["column"], c["why"] if c["kind"] != "new" else ""].append(c)
    for (kind, source, theme, column, why), rows in sorted(found.items(), key=lambda x: (order.index(x[0][0]), -len(x[1]), x[0])):
        r = rows[0]
        yield f"{kind:8}{source} {theme} {column}: {r['before']} -> {str(r['now'])[:100]}  {why}" + (f"  [{r['country']}-{r['state']} and {len(rows) - 1} more]" if len(rows) > 1 else f"  [{r['country']}-{r['state']}]")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("edition", nargs="?", type=pathlib.Path)
    p.add_argument("--converted", action="store_true"); p.add_argument("--to", type=pathlib.Path); p.add_argument("--base", type=pathlib.Path, default=BASE)
    p.add_argument("--only", nargs="*", default=[]); p.add_argument("--no-pairs", action="store_true"); p.add_argument("--repo", type=pathlib.Path, default=REPO, help=argparse.SUPPRESS)
    a = p.parse_args(argv)
    if bool(a.edition) == a.converted:
        p.error("name an edition, or --converted")
    data, file = places.folder("RST_DATA"), a.edition and (a.edition / "index.csv" if a.edition.is_dir() else a.edition)
    con = connect()
    index = public_names.read(file) if file else converted(con, a.repo, data)
    index = [r for r in index if not a.only or r["id"] in a.only]
    if not index:
        raise SystemExit("no table to measure")
    name = index[0]["edition"] if not file else file.resolve().parent.name
    to = a.to or data / "quality" / (name if file else "converted")
    (cache := to / "cache").mkdir(parents=True, exist_ok=True)
    (tmp := to / "tmp").mkdir(exist_ok=True)
    con.execute(f"set temp_directory={lit(tmp)}")
    tables, outlines, results, at = Tables(con, index, a.repo, data, file.resolve().parent.parent if file else None, tmp), Outlines(con, data), {}, time.time()
    if outlines.lacks:
        print(f"no test of places: {outlines.lacks} is not here")
    this_year = max(int(re.match(r"\d{4}", r["edition"])[0]) for r in index)
    fill = lambda r: tables.cfg.get(r["id"], ({"id": ""},))[0]["id"] in hpms_years.FILLS
    for i, r in enumerate(sorted(index, key=lambda r: (fill(r), r["theme"] if fill(r) else "", int(r["bytes"]))), 1):
        kept = cache / f"{key(r)}.json"
        try:
            stamp = tables.stamp(r)
            d = json.loads(kept.read_text()) if kept.exists() else {}
            if d.get("stamp") != stamp:
                d = json.loads(json.dumps(measure(con, tables.sql(r), r, outlines, this_year) | {"stamp": stamp}, default=str))
                kept.write_text(json.dumps(d))
        except Exception as e:  # one broken table must not hide the others
            d = {"error": f"Error {type(e).__name__}: {str(e)[:200]}"}
            print(key(r), d["error"], flush=True)
        results[key(r)] = d
        if i % 100 == 0:
            print(f"{i} of {len(index)} tables, {time.time() - at:.0f} s", flush=True)
    now = write_metrics(index, results, to)
    before = [r for r in read_csv(a.base / "metrics.csv") if not a.only or r["id"] in a.only] if (a.base / "metrics.csv").exists() else []
    found = [c for c in compare(now, before) if before or c["kind"] != "new"]
    if not a.no_pairs:
        from . import quality_pairs
        pairs = quality_pairs.run(con, tables, index, results, cache / "pairs")
        write_csv(to / "pairs.csv", pairs, quality_pairs.COLUMNS)
        old = read_csv(a.base / "pairs.csv") if (a.base / "pairs.csv").exists() else []
        found += compare_pairs(read_csv(to / "pairs.csv"), old)
    write_csv(to / "changes.csv", found, ("kind", "id", "country", "state", "theme", "column", "before", "now", "why"))
    lines = list(summary(found))
    print("\n".join(lines[:60]) + (f"\n... {len(lines) - 60} more" if len(lines) > 60 else ""))
    errors = sum("error" in d for d in results.values())
    print(f"{len(index)} tables, {errors} not measured, {sum(bool(d.get('diff')) for d in results.values())} differ from the index, {len(found)} rows in {to / 'changes.csv'}" + ("" if before else "; nothing to compare with") + f"; {time.time() - at:.0f} s")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
