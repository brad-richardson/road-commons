"""Checks the two tables (or the part files named) against vocabulary.csv and against the kept text of every law; with --build writes speed_limits.csv and other.csv.

LAW_STORE=<folder of read_law.py> uv run --with pypdf python defaults/check.py [--build] [--offline] [part files]

--offline leaves out the comparison of quotes with the kept texts, which are not in git. Without part files, the two tables themselves are checked."""
import csv, json, pathlib, re, sys, unicodedata

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
WORDS, CLASS = {}, {}
for r in csv.DictReader(open(HERE / "vocabulary.csv", encoding="utf-8")):
    if r["list"] == "situation":
        CLASS[r["word"]] = r["class"]
    WORDS.setdefault(r["list"], set()).add(r["word"])

PLACE = ["country", "division", "city"]
SOURCE = ["statute", "section", "url", "quote", "quote_en", "summary", "read_on", "in_force_since", "status", "confidence",
          "compare", "compare_value", "compare_url", "notes"]
SPEED = PLACE + ["situation", "situation_class", "situation_law", "vehicle", "weight_over_t", "weight_to_t", "limit", "unit", "kmh", "conditions", "conditions_law",
                 "applies", "force", "ambiguous", "built_up_test", "built_up_note"] + SOURCE
OTHER = PLACE + ["topic", "value", "unit", "value_si", "unit_si", "situation_law", "vehicle", "weight_over_t", "weight_to_t", "conditions"] + SOURCE
SI = {"mph": (1.609344, "km/h"), "km/h": (1, "km/h"), "m": (1, "m"), "cm": (0.01, "m"), "mm": (0.001, "m"), "ft": (0.3048, "m"), "in": (0.0254, "m"),
      "lb": (0.00045359237, "t"), "kg": (0.001, "t"), "t": (1, "t"), "kN": (0.1019716, "t"), "short_ton": (0.90718474, "t")}
NUMBER = re.compile(r"\d|\b(five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred)", re.I)


def plain(s):
    s = unicodedata.normalize("NFKC", s).lower()
    return re.sub(r"[\W_]+", "", s)


def kept(url):
    import read_law
    p = read_law.path_of(url).with_suffix(".json")
    return plain(json.loads(p.read_text())["text"]) if p.exists() else None


def problems(r, speed, texts):
    bad = []
    columns = SPEED if speed else OTHER
    if extra := set(r) - set(columns):
        bad.append(f"unknown columns {sorted(extra)}")
    get = lambda k: str(r.get(k) if r.get(k) is not None else "").strip()
    if not re.fullmatch(r"[A-Z]{2}", get("country")) or (get("division") and not re.fullmatch(get("country") + r"-[A-Z0-9]{1,3}", get("division"))):
        bad.append("country or division is not an ISO code")
    lists = {"vehicle": "vehicle", "conditions": "conditions", "status": "status", "confidence": "confidence", "compare": "compare"} | (
        {"situation": "situation", "applies": "applies", "force": "force"} if speed else {"topic": "topic"})
    for column, name in lists.items():
        if get(column) not in WORDS[name]:
            bad.append(f"{column}={get(column)!r} is not in the vocabulary")
    if speed and get("situation") in ("built_up", "business_district", "residence_district") and get("built_up_test") not in WORDS["built_up_test"]:
        bad.append("built_up_test is needed here")
    if speed and get("unit") == "walking_pace":
        if get("limit"):
            bad.append("walking_pace has no number: leave limit empty")
    elif speed and get("force") not in ("none", "not_set"):
        if get("unit") not in ("mph", "km/h") or not re.fullmatch(r"\d+(\.\d+)?", get("limit")):
            bad.append("limit and unit must be a number and mph or km/h")
    if not speed and re.fullmatch(r"\d+(\.\d+)?", get("value")) and get("unit") not in SI:
        bad.append(f"unit {get('unit')!r} for a number must be one of {sorted(SI)}")
    bare = get("status") == "secondary" and get("notes").startswith("No quote:") and not get("url") and not get("quote")  # the copy that was read may not be kept or quoted
    for k in ("statute", "section", "summary", "read_on") if bare else ("statute", "section", "url", "quote", "summary", "read_on"):
        if not get(k):
            bad.append(f"{k} is empty")
    if not re.fullmatch(r"\d{4}-\d\d-\d\d", get("read_on")):
        bad.append("read_on is not a date")
    if get("in_force_since") and not re.fullmatch(r"\d{4}(-\d\d(-\d\d)?)?", get("in_force_since")):
        bad.append("in_force_since must be YYYY, YYYY-MM or YYYY-MM-DD")
    if len(get("quote").replace("[...]", " ").split()) > 15:
        bad.append("quote is longer than 15 words")
    if not get("quote").isascii() and not get("quote_en") and get("country") not in ("US", "GB", "NZ", "IN", "ZA", "IE", "AU"):
        bad.append("quote_en is empty")
    if get("compare") in ("agrees", "differs", "partly") and not get("compare_url"):
        bad.append("compare_url is empty")
    if (get("compare") == "differs" or get("confidence") == "low" or get("status") == "secondary") and not get("notes"):
        bad.append("notes must say why")
    if texts is not None and get("url"):
        if get("url") not in texts:
            texts[get("url")] = kept(get("url"))
        text = texts[get("url")]
        if text is None:
            bad.append("this url was never read with read_law.py")
        else:
            for piece in get("quote").split("[...]"):
                if plain(piece) and plain(piece) not in text:
                    bad.append(f"these words are not in the kept text of the url: {piece.strip()!r}")
    if speed and get("limit") and not bare and not NUMBER.search(get("quote")) and "number" not in get("notes"):
        bad.append("the quote has no number: choose words with the number, or say in notes why the number is elsewhere")
    return bad


def finish(r, speed):
    r = {k: ("" if r.get(k) is None else str(r[k]).strip()) for k in (SPEED if speed else OTHER)}
    if speed:
        r["situation_class"] = CLASS[r["situation"]]
        r["kmh"] = f"{float(r['limit']) * SI[r['unit']][0]:.1f}".removesuffix(".0") if r["limit"] else ""
    elif re.fullmatch(r"\d+(\.\d+)?", r["value"]) and r["unit"] in SI:
        r["value_si"], r["unit_si"] = f"{float(r['value']) * SI[r['unit']][0]:.3f}".rstrip("0").rstrip("."), SI[r["unit"]][1]
    return r


def flag(rows):
    """ambiguous = yes where the codes of a row are also those of another number of the same place; situation_law tells them apart."""
    same = {}
    for r in rows:
        same.setdefault(tuple(r[k] for k in PLACE + ["situation", "vehicle", "weight_over_t", "weight_to_t", "conditions", "applies"]), []).append(r)
    for group in same.values():
        for r in group:
            r["ambiguous"] = "yes" if len({(x["limit"], x["unit"], x["force"] == "none") for x in group}) > 1 else ""


def public(folder):
    """Copies of the two tables without the rows from sites whose terms nobody has read (reuse = terms_not_read in law_sites.csv)."""
    folder.mkdir(parents=True, exist_ok=True)
    closed = {r["host"] for r in csv.DictReader(open(HERE / "law_sites.csv", encoding="utf-8")) if r["reuse"] == "terms_not_read"}
    for name in ("speed_limits.csv", "other.csv"):
        rows = list(csv.DictReader(open(HERE / name, encoding="utf-8")))
        kept = [r for r in rows if not r["url"] or r["url"].split("/")[2] not in closed]
        with open(folder / name, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, rows[0].keys(), lineterminator="\n")
            w.writeheader()
            w.writerows(kept)
        print(f"{name}: {len(kept)} rows, {len(rows) - len(kept)} left out")


def main():
    if "--public" in sys.argv:
        return public(pathlib.Path(sys.argv[sys.argv.index("--public") + 1]))
    files = [pathlib.Path(a) for a in sys.argv[1:] if not a.startswith("--")]
    texts, wrong, tables = None if "--offline" in sys.argv else {}, 0, {True: [], False: []}
    if files:
        rows = [(f"{f.name}:{i}", json.loads(line)) for f in files for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1) if line.strip()]
    else:
        rows = [(f"{n}:{i}", r) for n in ("speed_limits.csv", "other.csv") for i, r in enumerate(csv.DictReader(open(HERE / n, encoding="utf-8")), 2)]
    seen = {}
    for where, r in rows:
        speed = "topic" not in r
        bad = problems(r, speed, texts)
        key = tuple(str(r.get(k) or "") for k in (["country", "division", "city", "situation", "situation_law", "vehicle", "weight_over_t", "weight_to_t"] + ["conditions", "conditions_law", "applies", "force"] if speed else OTHER[:4] + OTHER[8:14]))
        if key in seen:
            bad.append(f"same place, situation, vehicle and conditions as {seen[key]}")
        seen[key] = where
        for b in bad:
            print(f"{where} [{r.get('division') or r.get('country')} {r.get('situation') or r.get('topic')} {r.get('vehicle')}]: {b}")
        wrong += bool(bad)
        tables[speed].append(finish(r, speed) if not bad else {})
    places = {r.get("division") or r.get("country") for _, r in rows}
    print(f"{len(tables[True])} speed rows, {len(tables[False])} other rows, {len(places)} places, {wrong} rows with problems")
    if "--build" in sys.argv and not wrong:
        flag(tables[True])
        for speed, name in ((True, "speed_limits.csv"), (False, "other.csv")):
            out = sorted(tables[speed], key=lambda r: (r["country"], r["division"], r["city"]))
            with open(HERE / name, "w", newline="", encoding="utf-8") as fh:
                w = csv.DictWriter(fh, SPEED if speed else OTHER, lineterminator="\n")
                w.writeheader()
                w.writerows(out)
    sys.exit(bool(wrong))


if __name__ == "__main__":
    main()
