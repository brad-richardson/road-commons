"""Tables printed in official orders and decrees, read off the page and kept in rst/orders/<name>.csv. `converter: rst.orders`.

Such an order is a PDF, often a scan, and no program reads it safely. So two readers write its table down, the second without seeing the first, every difference is settled at the
page, and the result stands here, cell by cell as printed. Where a PDF holds its text as letters, both readers took them from there, with two
programs, and compared random rows with the picture. The PDF is still fetched, and its SHA-256 has to be that of the file which was read: a new edition stops with an error and
has to be read anew. In the config:
  orders: {of: sections | limits, table: <name>, lanes: one_direction | not_said, pdf: {<file>: <sha256>}}     an area can have its own table, lanes and, with one file, order, date and sha256
`of: sections` is a list of road sections (Vietnam) and gives the view `raw` these columns; `of: limits` (Egypt) gives the columns of the CSV as they are, empty cells as null.
  order, order_date                 the order's number and day, which stand with the area in the config
  order_kind                        decision (what is not marked otherwise) or letter: `kind` with the area or for the whole config. An agency's letter with the same table counts in Vietnam only (SCHEMA.md, rule 4)
  id, page, number, road, branch, section, place, class, note, text     as printed; id is the line in our CSV, which keeps the printed order
  road_ref                          QL.6, ĐT.101, CT.01: the road's number in one spelling
                                    a table can give it in its own column `road_ref`, where the name does not begin with it: "Tuyến đường Võ Văn Kiệt (ĐT.984B)";
                                    "-" there says that the road has none, though its name begins with one: "QL.47 - HCM", a road between the two
  km_from, km_to                    the kilometer posts, Km289+950 = 289.95
  length_km, length_printed         a length that is not one plain number (2,058.00) is not read; it is no length if the config's `not_a_length` names the row either
  width, width_from, width_to       one number with a decimal point, or else the text as printed, with the two ends of a range
  lanes_total, lanes_per_direction, lanes_printed     what the order's column head says; where it does not say which, only lanes_printed
  varies                            the text names other widths or lanes on parts of the section, so neither is given
  roadbed                           width of the roadbed (nền đường) in meters, from the CSV's own column `roadbed_m`, which not every table has
  class_other                       a class that is neither for plains nor for mountains (urban street, rural A to D) stands in this column of the CSV and joins `class` as it is
`second` in the CSV is the other reader's length, width, lanes and surface, then the roadbed where the table has it (or limit). The table `second_reading` (id, attributes) has them for `sample`, and `expected` counts them."""
import csv, pathlib, re

from . import checked

FOLDER = pathlib.Path(__file__).with_name("orders")
SECTIONS = {"id": "varchar", "order": "varchar", "order_date": "varchar", "order_kind": "varchar", "page": "integer", "number": "varchar", "road": "varchar", "road_ref": "varchar", "branch": "varchar", "section": "varchar", "place": "varchar", "class": "varchar", "note": "varchar",
            "text": "varchar", "km_from": "double", "km_to": "double", "length_km": "double", "length_printed": "varchar", "width": "varchar", "width_from": "double", "width_to": "double", "lanes_total": "varchar",
            "lanes_per_direction": "varchar", "lanes_printed": "varchar", "surface": "varchar", "varies": "boolean", "roadbed": "double"}
VARIES = r"cục bộ|đoạn vượt|trạm thu phí|B mặt từ|[Rr]iêng đoạn Km"  # "locally", "overtaking sections", "at the toll station", "carriageway from ... to ...", "only the section Km ..."
BOTH = "cho cả hai chiều"  # "for both directions"
NUMBER = r"\d+(?:[.,]\d+)?"


def number(text):
    """One plain number, with a decimal point or comma. `2,058.00` is none, and neither is a range."""
    return float(text.replace(",", ".")) if re.fullmatch(NUMBER, text.strip()) else None


def ends(text):
    """(lowest, highest) of a range such as `13-18,6` or `4-7,5-10`; (None, None) for anything else."""
    parts = [number(p) for p in text.split("-")]
    return (min(parts), max(parts)) if len(parts) > 1 and None not in parts else (None, None)


def posts(text):
    """The kilometer posts in a text: `Km289+950`, `Km329+77,46`, `Km791A+500`, `Km27`. The part after the plus is meters, now and then a little over
    1,000, as stones do not stand a full kilometer apart (`Km64+1136`); None for a post that cannot be, `Km9+8000`."""
    found = [(int(km), number(m) if m else 0) for km, m in re.findall(rf"Km ?(\d+)[A-Z]?(?: ?\+ ?({NUMBER}))?", text)]
    return [round(km + m / 1000, 6) if m < 2000 else None for km, m in found]


def road_ref(road):
    """The road's number in one spelling, or None for a street."""
    m = re.match(r"(?:Tuyến đường )?(Quốc lộ|Quốc Lộ|QUỐC LỘ|QL|Đường tỉnh|Đường tinh|Tỉnh lộ|Tỉnh Lộ|ĐT)[ .]*(\d+[A-Z]*)\b", road)
    if m:
        return ("QL." if m[1].lower() in ("quốc lộ", "ql") else "ĐT.") + m[2]
    m = re.search(r"\b(QL|CT)[. ]?(\d+[A-Z]*)\)?", road)
    return f"{m[1]}.{m[2]}" if m and re.search(rf"\({m[1]}|^Cao tốc", road) else None


def between(text):
    """(from, to) of a section: the two posts, or in a longer text (Highway Area II's) those after "start" and "end"."""
    start, end = re.search(r"điểm đầu(?: tại)? (Km\S+)", text, re.I), re.search(r"điểm cuối(?: tại)? (Km\S+)", text, re.I)
    found = [posts(start[1])[0], posts(end[1])[0]] if start and end else posts(text) if not text.startswith("- ") else []
    return tuple(found) if len(found) == 2 and None not in found else (None, None)


def values(length, width, lanes, surface, how, varies=False):
    """What we take from the four cells, as text or None: the same for both readings."""
    plain, both = number(width), BOTH in lanes
    return {"width": None if varies or not width else width.replace(",", ".") if plain is not None else width, "surface": surface or None,
            "lanes_total": lanes.split()[0] if both else None, "lanes_per_direction": lanes if how == "one_direction" and lanes and not both and not varies else None}


def section(i, r, o, not_a_length=()):
    varies, low_high, posts_ = bool(re.search(VARIES, r["text"])), ends(r["width_m"]), between(r["section"] or r["text"] or r["road"])
    v = values(r["length_km"], r["width_m"], r["lanes"], r["surface"], o["lanes"], varies)
    ref = road_ref(r["road"]) if not r.get("road_ref") else None if r["road_ref"] == "-" else r["road_ref"]
    read = None if r["number"] and r["number"] in not_a_length else number(r["length_km"])
    return v | {k: r[k] or None for k in ("page", "number", "road", "branch", "section", "place", "note", "text")} | {
        "id": f"{o['table']}:{i}", "order": o["order"], "order_date": o["date"], "order_kind": o.get("kind", "decision"), "road_ref": ref, "road": re.sub(r" Km\d.*", "", r["road"]) if ref and r["section"] else r["road"],
        "class": " / ".join(f"{r[c]} {name}" for c, name in (("class_plain", "đồng bằng"), ("class_mountain", "miền núi")) if r[c]) or r.get("class_other") or None,
        "km_from": posts_[0], "km_to": posts_[1], "length_km": read, "length_printed": r["length_km"] or None, "width_from": low_high[0], "width_to": low_high[1],
        "lanes_printed": r["lanes"] or None, "varies": varies, "roadbed": number(r.get("roadbed_m") or "")}


def rows(name):
    with open(FOLDER / f"{checked.name(name, 'orders: table', r'[a-z0-9_]+')}.csv", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def settings(cfg, area):
    """What stands under `orders` in the config, with the area's own values."""
    o = {**cfg["orders"], **(cfg["areas"][area] or {})}
    return {"table": o["table"], "of": checked.one_of(o["of"], ("sections", "limits"), f"{cfg['id']}: orders: of"), "lanes": checked.one_of(o.get("lanes", "not_said"), ("one_direction", "not_said"), f"{cfg['id']}: orders: lanes"),
            "kind": checked.one_of(o.get("kind", "decision"), ("decision", "letter"), f"{cfg['id']}: orders: kind"), "order": o.get("order"), "date": o.get("date"), "pdf": o.get("pdf") or {name: o["sha256"] for name in cfg["fetch"]["files"]}}


def same_files(folder, wanted):
    """Stops if a PDF is not the one that was read."""
    from .provenance import sha256
    for name, digest in wanted.items():
        if (there := sha256(pathlib.Path(folder) / name)) != digest:
            raise ValueError(f"{name} is not the file that was read ({there[:12]}, not {digest[:12]}): read its table anew and compare it with rst/orders")


def table(con, name, columns, records):
    con.execute(f"create or replace temp table {name} ({', '.join(f'\"{c}\" {t}' for c, t in columns.items())})")
    con.executemany(f"insert into {name} values ({', '.join('?' * len(columns))})", [[r.get(c) for c in columns] for r in records])


def prepare(con, cfg, area, pages):
    o = settings(cfg, area)
    same_files(pages, o["pdf"])
    if o["of"] == "sections":
        table(con, "as_printed", SECTIONS, [section(i, r, o, (cfg.get("not_a_length") or {}).get(area, ())) for i, r in enumerate(rows(o["table"]), 1)])
    else:
        read = rows(o["table"])
        table(con, "as_printed", {"id": "varchar"} | dict.fromkeys(read[0], "varchar"), [{k: v or None for k, v in r.items()} | {"id": f"{o['table']}:{i}"} for i, r in enumerate(read, 1)])
    con.execute(f"create or replace temp view raw as select *, '{checked.inner(area)}' as area from as_printed")


def check_table(con, cfg, areas, raw, tmp):
    """The other reader's values, turned into ours by the same rules, for `expected` and `sample`."""
    out = []
    for area in areas:
        o = settings(cfg, area)
        for i, r in enumerate(rows(o["table"]), 1):
            row = {"id": f"{o['table']}:{i}", "area": area, "text": r.get("text") or None}
            if o["of"] == "limits":
                out.append(row | {"value": r["second"], "state": r["state"]})
                continue
            length, width, lanes, surface = r["second"].split("|")[:4]
            v = values(length, width, lanes, surface, o["lanes"], bool(re.search(VARIES, r["text"])))
            named = {"surface": v["surface"], "lanes": v["lanes_total"], "lanes_one_direction": v["lanes_per_direction"], "carriageway_width": v["width"]}
            out.append(row | named | {"value": "; ".join(f"{k}={x}" for k, x in named.items() if x) or None})
    table(con, "second_reading", dict.fromkeys(("id", "area", "value", "text", "state", "surface", "lanes", "lanes_one_direction", "carriageway_width"), "varchar"), out)
