"""Reader for the traffic regulation files of the Japanese police (拡張版標準フォーマット k_2.1): one zipped cp932 CSV per
prefecture with every kind of regulation. Takes the maximum speed rows. Codes: annex 2 (共通コード表) of
https://www.jartic.or.jp/d/opendata/typeD_kisei_73_k_2.1.pdf"""
import csv, io, math, os, pathlib, re, subprocess, tempfile, unicodedata, zipfile

from . import safely
from .convert import lit

SECTION, VARIABLE, ZONE = "112", "113", "114"
AREA_SHAPE = "3"  # 点・線・面コード: 2 line, 3 closed outline
VARIABLE_LIMITS = {"1": ("法", "50"), "2": ("法", "40"), "3": ("法", "30"), "4": ("60", "50"), "5": ("50", "40"), "6": ("50", "30"),
                   "7": ("50", "60"), "8": ("40", "50"), "9": ("30", "40")}  # in hours 1, in hours 2; 法 = the statutory limit
DAYS = {"1": "Saturdays and Sundays", "2": "Saturdays, Sundays and holidays", "3": "Sundays and holidays", "4": "Saturdays",
        "5": "Sundays", "6": "holidays", "99": "other days, see condition"}
VEHICLES = {  # category: names by digit, from the right
    "A": "all_vehicles motor_vehicles passenger_vehicles passenger_cars ordinary_vehicles medium_passenger medium specified_medium_passenger "
         "specified_medium light semi_medium_passenger semi_medium taxi marked_elderly_driver without_tyre_chains",
    "B": "large large_passenger large_and_similar large_bus bus microbus route_bus",
    "C": "goods ordinary_goods specified_medium_goods medium_goods large_goods_and_similar large_goods semi_medium_goods small_special "
         "large_special towing",
    "D": "two_wheeled motorcycle bicycle moped small_motorcycle light_non_motor pedestrian remote_controlled_small mobility_scooter "
         "specified_small_moped special_specified_small_moped - - - other"}
CARS = {"all_vehicles", "motor_vehicles", "passenger_vehicles", "passenger_cars", "ordinary_vehicles"}
FIELDS = ("kind id value_text part geometry geometry_flags longest_gap_m vehicles for_cars applies rule_name decision_number branch "
          "decided_on revised_on updated_on condition excluded_part length_m area_m2 sides road_type zone_type boundary_roads police_station").split()


def rows(folder):
    """Every row of the prefecture's file as a dict."""
    csv.field_size_limit(1 << 30)
    [path] = [p for p in pathlib.Path(folder).glob("typeD_*.zip") if not p.name.startswith(".")]
    with zipfile.ZipFile(path) as z:
        [name] = [n for n in z.namelist() if n.lower().endswith(".csv")]
        with io.TextIOWrapper(z.open(name), "cp932", newline="") as fh:
            yield from csv.DictReader(fh)


def vehicles(row, side, n):
    """Names of the vehicle classes in condition n; side is 対象 (applies to) or 除外 (except)."""
    out = []
    for cat, names in VEHICLES.items():
        text = row[f"{side}車両コード{n}_{cat}"].strip()
        digits = str(int(float(text)))[::-1] if text else ""  # one file has a code as 1E+11
        out += [name for name, digit in zip(names.split(), digits) if digit != "0"]
    return out


def hhmm(text):
    text = text.strip().zfill(4)
    return f"{text[:2]}:{text[2:]}"


def when(row, n, side="対象"):
    """Condition n in words, or None when it holds all day, every day of the year."""
    kind = {"対象": "規制", "除外": "除外"}[side]
    get = lambda name: row[name].strip()
    start, end = get(f"{kind}時間{n}_開始"), get(f"{kind}時間{n}_終了")
    first, last = get(f"{side}期間{n}_開始").zfill(4), get(f"{side}期間{n}_終了").zfill(4)
    out = []
    if end and int(end) and not (int(start or 0) == 0 and int(end) >= 2400):  # 0 to 0 is an empty slot
        out.append(f"{hhmm(start)}-{hhmm(end)}")
    if get(f"{kind}曜日コード{n}") in DAYS:  # Aichi writes 9, which the code list does not have, on every row
        out.append("on " + DAYS[get(f"{kind}曜日コード{n}")])
    if int(last) and (first, last) != ("0101", "1231"):
        out.append(f"from {first[:2]}-{first[2:]} to {last[:2]}-{last[2:]}")
    return " ".join(out) or None


def applies(row, part=None):
    """Hours, days and months the limit is for. part 1 or 2: one of the two limits of a variable section."""
    if part:
        own, other = when(row, part), when(row, 3 - part)
        text = own or (f"outside {other}" if other else f"{'first' if part == 1 else 'second'} of two periods; not given")
        excluded = when(row, part, "除外")
    else:
        text = "; ".join(filter(None, (when(row, n) for n in range(1, 6))))
        excluded = "; ".join(filter(None, (when(row, n, "除外") for n in range(1, 6))))
        if not text and not excluded and "時から" in row["規制条件"]:
            text = "hours given only in words, see condition"
    return "; ".join(filter(None, [text, excluded and f"not {excluded}"])) or None


def two_periods(row):
    """The two periods of a variable limit when the condition text spells them out ("period; period"), in the order of the
    two limits; else None. Then every period has its own record, whose coded hours say which one it is."""
    parts = [re.sub(r"\s", "", p) for p in unicodedata.normalize("NFKC", row["規制条件"]).split(";")]
    hour = lambda half, h: f"{int(h) + (12 if half == '後' else 0):02}:00"
    out = []
    for p in parts:
        span = re.search(r"午(前|後)(\d+)時から午(前|後)(\d+)時まで", p)
        if not span:
            return None
        hours = f"{hour(*span.groups()[:2])}-{hour(*span.groups()[2:])}"
        if "終日(日曜及び休日に限る" in p:
            out.append(f"all day on Sundays and holidays; {hours} on other days")
        elif "終日(" in p:
            out.append(f"outside {hours}")
        else:
            out.append(hours + ("; not on Sundays and holidays" if "日曜及び休日を除く" in p else ""))
    return out if len(out) == 2 and sum(p[0].isdigit() for p in out) == 1 else None


def metres(a, b):
    return math.hypot((a[0] - b[0]) * math.cos(math.radians(a[1])), a[1] - b[1]) * 111195


def shape(text, area):
    """'lon lat;lon lat/...' -> (WKT, flags, longest gap between two points in metres)."""
    parts = [[tuple(map(float, p.split())) for p in part.split(";") if p.strip()] for part in text.split("/")]
    flags = []
    if area:
        if any(p[0] != p[-1] for p in parts if p):
            flags.append("outline_not_closed")
            parts = [p if not p or p[0] == p[-1] else [*p, p[0]] for p in parts]
        good = [p for p in parts if len(p) >= 4]
    else:
        good = [p for p in parts if len(set(p)) >= 2]
    if len(good) < len(parts):
        flags.append("part_without_shape")
    if not good:
        return None, flags, None
    rings = ["(" + ", ".join(f"{x!r} {y!r}" for x, y in p) + ")" for p in good]
    if area:
        wkt = f"MULTIPOLYGON ({', '.join(f'({r})' for r in rings)})" if len(rings) > 1 else f"POLYGON ({rings[0]})"
    else:
        wkt = f"MULTILINESTRING ({', '.join(rings)})" if len(rings) > 1 else f"LINESTRING {rings[0]}"
    return wkt, flags, max(metres(a, b) for p in good for a, b in zip(p, p[1:]))


def limits(row):
    """One or two output rows for a regulation; none if it is not a maximum speed."""
    code = row["共通規制種別コード"].strip()
    if code not in (SECTION, VARIABLE, ZONE):
        return
    area = row["点・線・面コード"].strip() == AREA_SHAPE
    wkt, flags, gap = shape(row["規制場所の経度緯度"], area)
    sets = [(vehicles(row, "対象", n), vehicles(row, "除外", n)) for n in range(1, 6)]
    named = {v for f, _ in sets for v in f}
    text = lambda name: row[name].strip() or None
    # 2025/7/9 or 2025/07/09 0:00:00 -> 2025-07-09. Impossible years such as 2117 are the publisher's.
    day = lambda name: "-".join(part.zfill(2) for part in row[name].split(" ")[0].split("/")) if row[name].strip() else None
    common = {
        "kind": "area" if area else "line", "geometry": wkt, "geometry_flags": ",".join(flags), "longest_gap_m": gap and round(gap, 1),
        "vehicles": "; ".join(" ".join(f or ["not_stated"]) + (f" except {' '.join(e)}" if e else "") for f, e in sets if f or e) or None,
        "for_cars": "yes" if not named or named & CARS else "unclear" if "other" in named else "no",
        "rule_name": text("県別規制種別名称"), "decision_number": text("意思決定番号"), "branch": text("枝番号"),
        "decided_on": day("意思決定日(新規)"), "revised_on": day("意思決定改正日"), "updated_on": day("データ更新日"),
        "condition": text("規制条件"), "excluded_part": text("除外区間及び区域"), "length_m": text("距離・延長"), "area_m2": text("面積"),
        "sides": text("片側・両側コード"), "road_type": text("道路種別コード"), "zone_type": text("ゾーン30・ゾーン30プラス指定コード"),
        "boundary_roads": text("面規制の外周道路有無コード"), "police_station": text("警察署コード")}
    key = row["ユニークキー"].strip()
    if code == VARIABLE:
        values, periods = VARIABLE_LIMITS.get(row["最高速度可変区分コード"].strip(), (None, None)), two_periods(row)
        for n in (1, 2):
            if periods and periods[n - 1][0].isdigit() != bool(row["規制時間1_開始"].strip()):
                continue  # the other record of the pair has this period
            yield {**common, "id": f"{key}:{n}", "value_text": values[n - 1], "part": n,
                   "applies": periods[n - 1] if periods else applies(row, n)}
    else:
        yield {**common, "id": key, "value_text": text("速度"), "part": None, "applies": applies(row)}


def prepare(con, cfg, area, folder):
    fd, tmp = tempfile.mkstemp(".csv", "jartic_", con.execute("select current_setting('temp_directory')").fetchone()[0] or None)
    try:
        with open(fd, "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, FIELDS)
            w.writeheader()
            for row in rows(folder):
                w.writerows(limits(row))
        con.execute(f"""create or replace temp table limits as select * exclude (geometry, fixed), {lit(area)} as area,
            case when not ST_IsEmpty(fixed) then fixed end as geometry from (select * exclude geometry, ST_IsValid(shape) as valid,
            case when kind = 'area' and not ST_IsValid(shape) then ST_CollectionExtract(ST_MakeValid(shape), 3) else shape end as fixed,
            geometry from (select *, ST_GeomFromText(geometry) as shape from read_csv({lit(tmp)}, header=true, all_varchar=true, nullstr='',
            quote='"', escape='"', delim=',', max_line_size=100000000)))""")
    finally:
        os.unlink(tmp)
    con.execute("create or replace temp view raw as select * from limits")


def check_table(con, cfg, areas, raw, tmp):
    """Table `publisher`: the same rows read another way (unzip, iconv and DuckDB's own CSV reader), for the row counts and
    the sample. There is no second copy of this data to compare with."""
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
        safely.table(con, f"""select "ユニークキー" id, "共通規制種別コード" code, "点・線・面コード" shape, "速度" original, "規制場所の経度緯度" points, "規制条件" condition
            from read_csv({lit(text)}, header=true, all_varchar=true, nullstr='', quote='"', escape='"', delim=',', max_line_size=100000000)
            where "共通規制種別コード" in ('112', '113', '114')""", out, "format parquet")
        text.unlink()
    con.execute(f"create or replace temp view publisher as select * from read_parquet({files})")
