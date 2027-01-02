"""Limits of trucks in the traffic regulation files of the Japanese police -> the view `raw`, a row per rule. Reading of the files, vehicle classes and hours: jartic.py.

Codes 4 通行止め, 5 車両通行止め and 7 車両通行止め(踏切, level crossing) with a maximum payload (最大積載量) are `payload`; 9 重量制限 is the gross weight of the papers (車両総重量).
The number is in field 135 (制限重量, tonnes, 0 = none) or, mostly, only in the words: 最大積載量3000キログラム以上の貨物自動車, trucks that may carry 3,000 kg OR MORE.
Rules 4, 5 and 7 without a number that name trucks or heavy vehicles and no cars are `ban`. Those that name cars too close a road to traffic and are left out."""
import csv, os, re, subprocess, tempfile, unicodedata

from . import jartic, safely
from .convert import lit

CODES = ("4", "5", "7", "9")
HEAVY = {"large", "large_and_similar", "medium", "specified_medium", "semi_medium", *jartic.VEHICLES["C"].split()[:7]}  # classes that hold trucks; tractors and trailers behind them do not count
AMOUNT = "([0-9][0-9.,、]*)(キログラム|kg|トン|t)以上"
PAYLOAD, GROSS = re.compile("最大積載量" + AMOUNT), re.compile("(?:その他:|車両総重量)" + AMOUNT)
WORDS = re.compile("積載量|積量|総重量|[0-9] ?(トン|t(?![a-z]))")
FIELDS = "id kind original unit value flags place vehicles exceptions applies rule condition road decided revised updated sides geometry longest_gap_m".split()


def amounts(pattern, text):
    """[(tonnes, words, unit, number, odd point)] of a text, the lowest first. "3.000キログラム" is three thousand, with a point for the thousands."""
    found = []
    for m in pattern.finditer(text):
        kilos, plain = m[2] in ("キログラム", "kg"), re.sub("[,、]", "", m[1]) if m[2] in ("キログラム", "kg") else m[1].replace("、", ".")
        odd = kilos and bool(re.fullmatch(r"[0-9]+\.[0-9]{3}", plain))
        value = float(plain.replace(".", "") if odd else plain)
        found.append((value / 1000 if kilos else value, m[0], "kg" if kilos else "t", value, odd))
    return sorted(found)


def place(row):
    text, shape = row["規制場所の経度緯度"], row["点・線・面コード"].strip()
    points = [p for p in re.split("[;/]", text) if p.strip()]
    if shape == "1" or len(set(points)) == 1:
        spots = [" ".join(p.split()) for p in dict.fromkeys(points)]
        return (f"POINT ({spots[0]})" if len(spots) == 1 else f"MULTIPOINT ({', '.join(f'({s})' for s in spots)})" if spots else None), "point", [], None
    wkt, flags, gap = jartic.shape(text, shape == jartic.AREA_SHAPE)
    return wkt, "area" if shape == jartic.AREA_SHAPE else "line", flags, gap


def limit(row):
    """The output row for a regulation, or None."""
    code = row["共通規制種別コード"].strip()
    if code not in CODES:
        return None
    sets = [(jartic.vehicles(row, "対象", n), jartic.vehicles(row, "除外", n)) for n in range(1, 6)]
    named = {v for f, _ in sets for v in f}
    text = unicodedata.normalize("NFKC", " ".join((row["規制条件"], row["規制内容"])))
    number, found = row["制限重量"].strip(), amounts(GROSS if code == "9" else PAYLOAD, text)
    flags, kind, original, unit, value = [], "weight" if code == "9" else "payload", None, "t", None
    if float(number or 0):
        original, value = number, float(number)
        if found and found[0][0] != value:
            flags.append("number_and_text_differ")
    elif found:
        _, original, unit, value, odd = found[0]
        flags += ["value_from_text"] + ["point_for_thousands"] * odd
    elif code != "9":
        if not named & HEAVY or named & jartic.CARS:
            return None
        kind, unit = "ban", None
        if WORDS.search(text + " " + unicodedata.normalize("NFKC", row["県別規制種別名称"])):
            flags.append("weight_in_words")
    if len({f[0] for f in found}) > 1:
        flags.append("several_numbers")
    wkt, where, shape_flags, gap = place(row)
    get = lambda name: row[name].strip() or None
    day = lambda name: "-".join(p.zfill(2) for p in row[name].split(" ")[0].split("/")) if row[name].strip() else None
    return {"id": f"{code}:{row['ユニークキー'].strip()}", "kind": kind, "original": original, "unit": unit, "value": value, "flags": ",".join(flags + shape_flags), "place": where,
            "vehicles": "; ".join(" ".join(f) for f, _ in sets if f) or None, "exceptions": "; ".join(" ".join(e) for _, e in sets if e) or None, "applies": jartic.applies(row), "rule": get("県別規制種別名称"),
            "condition": get("規制条件"), "road": get("路線名(代表)"), "decided": day("意思決定日(新規)"), "revised": day("意思決定改正日"), "updated": day("データ更新日"), "sides": get("片側・両側コード"),
            "geometry": wkt, "longest_gap_m": gap and round(gap, 1)}


def prepare(con, cfg, area, folder):
    fd, tmp = tempfile.mkstemp(".csv", "jartic_limits_", con.execute("select current_setting('temp_directory')").fetchone()[0] or None)
    try:
        with open(fd, "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, FIELDS)
            w.writeheader()
            w.writerows(filter(None, map(limit, jartic.rows(folder))))
        con.execute(f"""create or replace temp table limits_ as select * exclude (geometry, id, value, flags), {lit(area)} as area, value::double as value, string_split(coalesce(flags, ''), ',') as odd,
            {lit(area)} || ':' || id || case when count(*) over (partition by id) > 1 then '#' || row_number() over (partition by id order by geometry, original, applies) else '' end as id,
            case when place = 'area' and not ST_IsValid(g) then ST_CollectionExtract(ST_MakeValid(g), 3) else g end as geometry, coalesce(place = 'area' and not ST_IsValid(g), false) as repaired
            from (select *, ST_GeomFromText(geometry) as g from read_csv({lit(tmp)}, header=true, all_varchar=true, nullstr='', quote='"', escape='"', delim=',', max_line_size=100000000))""")
    finally:
        os.unlink(tmp)
    con.execute("create or replace temp view raw as select * from limits_")


def check_table(con, cfg, areas, raw, tmp):
    """Table `publisher`: the same rules read another way (unzip, iconv, DuckDB) and chosen by other code, for the row counts and the sample. There is no second copy of this data."""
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
        digits = lambda cat: "concat_ws('|', " + ", ".join(f"right(lpad(coalesce(try_cast(\"対象車両コード{n}_{cat}\" as double), 0)::hugeint::varchar, 15, '0'), 15)" for n in range(1, 6)) + ")"
        safely.table(con, f"""select {lit(area)} area, "ユニークキー" as key, "共通規制種別コード" as code, "点・線・面コード" as shape, "制限重量" as number, "規制場所の経度緯度" as points,
            nfc_normalize(translate(concat_ws(' ', "規制条件", "規制内容"), '０１２３４５６７８９．，ｋｇｔ：', '0123456789.,kgt:')) as words, {digits('A')} as a, {digits('B')} as b, {digits('C')} as c
            from read_csv({lit(text)}, header=true, all_varchar=true, nullstr='', quote='"', escape='"', delim=',', max_line_size=100000000)
            where "共通規制種別コード" in {CODES}""", out, "format parquet")
        text.unlink()
    any_ = lambda col, places: " or ".join(f"regexp_matches({col}, '[1-9][0-9]{{{p - 1}}}([|]|$)')" for p in places)
    con.execute(f"""create or replace temp view publisher as select *, case when code = '9' then 'weight' when try_cast(number as double) > 0 or said <> '' then 'payload' when heavy and not cars then 'ban' end as kind
        from (select * replace (replace(words, 'ﾄﾝ', 'トン') as words), regexp_extract(replace(words, 'ﾄﾝ', 'トン'), case when code = '9' then '(?:その他:|車両総重量)([0-9][0-9.,、]*(?:キログラム|kg|トン|t))以上' else '最大積載量([0-9][0-9.,、]*(?:キログラム|kg|トン|t))以上' end, 1) as said,
        {any_('a', (1, 2, 3, 4, 5))} as cars, {any_('a', (7, 9, 12))} or {any_('b', (1, 3))} or {any_('c', range(1, 8))} as heavy from read_parquet({files}))""")
