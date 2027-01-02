"""Stops (63 一時停止), priority road ahead (62 前方優先道路) and signals (98 信号機) in the traffic regulation files of the Japanese police -> the view `raw`, a row per rule and approach.
Reading of the files, vehicle classes and hours: jartic.py. The format description (typeD_kisei_73_k_2.1.pdf, 3.5.2 and items 24 and 35) says of a stop: the place is the stop line, or in some cases the middle of the junction;
進入方向(座標) is a point in the direction the vehicles come from, several of them where a junction is one record. The heading is worked out from the two points, if they lie at least NEAR metres apart."""
import csv, math, os, re, subprocess, tempfile

from . import jartic, safely
from .convert import lit

KINDS = {"62": "yield", "63": "stop", "98": "signal"}
NEAR = 0.5
FIELDS = "id kind code rule place shape bearing gap_m approaches approach_point vehicles exceptions applies condition junction road decided revised updated geometry".split()


def points(text):
    """The places of a coordinate field, `x y;x y`, each once, in the file's order. One signal of Tokyo has "#VALUE!" there, and so no place."""
    return list(dict.fromkeys(" ".join(p.split()) for p in re.split("[;/]", text) if re.fullmatch(r"\s*[0-9.]+ +[0-9.]+\s*", p)))


def heading(start, end):
    """(degrees from north of the way from one point to another, metres between them); (None, metres) if they are too close to tell."""
    (x, y), (u, v) = (map(float, p.split()) for p in (start, end))
    east, north = (u - x) * math.cos(math.radians(y)) * 111320, (v - y) * 110950
    gap = math.hypot(east, north)
    return (round(math.degrees(math.atan2(east, north)) % 360, 1) % 360 if gap >= NEAR else None), round(gap, 2)


def controls(row):
    """The output rows of a regulation: one per approach where it names them, else one."""
    code = row["共通規制種別コード"].strip()
    if code not in KINDS:
        return []
    get = lambda name: row[name].strip() or None
    day = lambda name: "-".join(p.zfill(2) for p in row[name].split(" ")[0].split("/")) if row[name].strip() else None
    sets = [(jartic.vehicles(row, "対象", n), jartic.vehicles(row, "除外", n)) for n in range(1, 6)]
    spots, comes_from = points(row["規制場所の経度緯度"]), points(row["進入方向(座標)"]) if code == "63" else []
    if code == "62":
        wkt, shape = f"LINESTRING ({', '.join(spots)})" if len(spots) > 1 else None, "line"
    else:
        wkt = f"POINT ({spots[0]})" if len(spots) == 1 else f"MULTIPOINT ({', '.join(f'({s})' for s in spots)})" if spots else None
        shape = "point" if len(spots) == 1 else "points"
    base = {"kind": KINDS[code], "code": code, "rule": get("県別規制種別名称"), "place": ";".join(spots), "shape": shape, "approaches": len(comes_from), "vehicles": "; ".join(" ".join(f) for f, _ in sets if f) or None,
            "exceptions": "; ".join(" ".join(e) for _, e in sets if e) or None, "applies": jartic.applies(row), "condition": get("規制条件"), "junction": get("交差点名称(踏切名含む)"), "road": get("路線名(代表)"),
            "decided": day("意思決定日(新規)"), "revised": day("意思決定改正日"), "updated": day("データ更新日"), "geometry": wkt}
    key, out = f"{code}:{row['ユニークキー'].strip()}", []
    for i, p in enumerate(comes_from or [None], 1):
        bearing, gap = heading(p, spots[0]) if p and len(spots) == 1 else (None, None)  # with several places nobody says which approach belongs to which
        out.append(base | {"id": key + (f":{i}" if len(comes_from) > 1 else ""), "approach_point": p, "bearing": bearing, "gap_m": gap})
    return out


def prepare(con, cfg, area, folder):
    fd, tmp = tempfile.mkstemp(".csv", "jartic_controls_", con.execute("select current_setting('temp_directory')").fetchone()[0] or None)
    try:
        with open(fd, "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, FIELDS)
            w.writeheader()
            for row in jartic.rows(folder):
                w.writerows(controls(row))
        con.execute(f"""create or replace temp table controls_ as select * exclude (geometry, id, bearing, gap_m, approaches), {lit(area)} as area, bearing::double as bearing, gap_m::double as gap_m, approaches::int as approaches,
            {lit(area)} || ':' || id || case when count(*) over (partition by id) > 1 then '#' || row_number() over (partition by id order by geometry, approach_point, rule, applies, decided, revised) else '' end as id,
            ST_GeomFromText(geometry) as geometry from read_csv({lit(tmp)}, header=true, all_varchar=true, nullstr='', quote='"', escape='"', delim=',')""")
    finally:
        os.unlink(tmp)
    con.execute("create or replace temp view raw as select * from controls_")


def check_table(con, cfg, areas, raw, tmp):
    """Table `publisher`: the same rules read another way (unzip, iconv, DuckDB), for the row counts and the sample. There is no second copy of this data."""
    files = []
    for area in areas:
        [path] = [p for p in (raw / area).glob("typeD_*.zip") if not p.name.startswith(".")]
        out, text = tmp / f"{cfg['id']}_check_{area}.parquet", tmp / f"{cfg['id']}_check_{area}.csv"
        files.append(str(out))
        if out.exists() and out.stat().st_mtime > path.stat().st_mtime:
            continue
        with open(text, "wb") as fh:
            unzip = subprocess.Popen(["unzip", "-p", str(path), "*.csv"], stdout=subprocess.PIPE)
            subprocess.run(["iconv", "-f", "CP932", "-t", "UTF-8"], stdin=unzip.stdout, stdout=fh, check=True)
            unzip.stdout.close()
            if unzip.wait():
                raise RuntimeError(f"unzip failed on {path}")
        safely.table(con, f"""select {lit(area)} area, "ユニークキー" as key, "共通規制種別コード" as code, "県別規制種別名称" as rule, "規制場所の経度緯度" as points,
            list_transform(list_filter(string_split(replace(coalesce(case when "共通規制種別コード" = '63' then "進入方向(座標)" end, ''), '/', ';'), ';'), lambda p: trim(p) <> ''), lambda p: trim(p)) as named, list_filter(named, lambda p, i: list_position(named, p) = i) as come_from
            from read_csv({lit(text)}, header=true, all_varchar=true, nullstr='', quote='"', escape='"', delim=',', max_line_size=100000000)
            where "共通規制種別コード" in {tuple(KINDS)}""", out, "format parquet")
        text.unlink()
    con.execute(f"create or replace temp view publisher as select *, greatest(len(come_from), 1) as rows from read_parquet({files})")
