"""The index of open road lines, sources/road_lines.csv: data sets with road lines and official road lists, with or without
values that we collect. We only keep track of them; nothing here is downloaded, converted or shown.

  uv run --with pyyaml python areas/road_lines.py --write   # make the rows of the catalogue again; rows from other notes stay as they are
  uv run --with pyyaml python areas/road_lines.py           # count by continent and country

Rows of the catalogue are those whose seen_in begins with sources/ and a .yaml file. Their km are those that we measured
(out/<pipeline>/stats.json on the data disk: each road once, where a row has a value) or else the size in the record.
"""
import collections, csv, json, pathlib, re, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
FILE = ROOT / "sources/road_lines.csv"
COLUMNS = "country,area,publisher,dataset,geometry,km,objects,attributes,license,license_read_on,share_alike,status,values_from_others,link,seen_in,note".split(",")
GEOMETRY, YESNO, STATUS = {"lines", "points", "none"}, {"yes", "no", "not known"}, {"open", "unclear", "closed"}
CATALOGUE = re.compile(r"sources/\w+\.yaml:")
STATUS_OF = {"yes": "open", "share_alike": "open", "unclear": "unclear", "no": "closed", "non_commercial": "closed"}
# countries and territories that areas/road_totals.csv does not have
MORE = {"PA": ("Panama", "North America"), "GP": ("Guadeloupe", "North America"), "MQ": ("Martinique", "North America"), "GF": ("French Guiana", "South America"),
        "RE": ("Reunion", "Africa"), "YT": ("Mayotte", "Africa"), "VC": ("Saint Vincent and the Grenadines", "North America"), "TT": ("Trinidad and Tobago", "North America"),
        "GL": ("Greenland", "North America"), "WF": ("Wallis and Futuna", "Oceania"), "world": ("several countries", "World")}


def rows():
    with open(FILE, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def countries():
    with open(ROOT / "areas/road_totals.csv", encoding="utf-8", newline="") as f:
        return {r["country"]: (r["name"], r["continent"]) for r in csv.DictReader(f)} | MORE


def short(text, n):
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0].rstrip(" ,;:(") + " ..."


def no_names(text):
    """Without the names of authors, uploaders and accounts, which this index does not need."""
    text = re.sub(r"\s*\([^)]*\b(et al|account|from memory|van Strien)\b[^)]*\)|\s*\(\w+_\w+\)|; republished by .*| for \w+ et al\. \d+", "", str(text or ""))
    text = re.sub(r"\baccount (?!of )[\w.]+", "private account", text)
    return "authors of a paper" if re.match(r"[A-Z][a-z]+(, [A-Z][a-z]+){2,}|[A-Z][a-z]+ et al", text) else text


def address(link):
    """A link as a key, so that two spellings of one address are the same; "" for the front page of a site."""
    link = re.sub(r"^https?://(www\.)?", "", link.lower()).rstrip("/")
    if m := re.search(r"(?:id=|items/|datasets/)([0-9a-f]{32})", link): return m[1]
    link = re.sub(r"(feature|map)server/0$", r"\1server", link)
    return link if "/" in link else ""


def number(text):
    return float(m[1].replace(",", "")) if (m := re.search(r"(?<![\d.,])(\d[\d,]*(?:\.\d+)?) ?km\b(?!/h|²|2)", str(text or ""))) else None


def measured(pipeline, out):
    """{area: (km, rows)} of a converted source: of its tables the one with the most km."""
    path = out / pipeline / "stats.json"
    if not path.exists(): return {}
    found = {}
    for area, tables in json.loads(path.read_text())["by_area"].items():
        km, n = max(((t.get("ok_km_once") or t.get("ok_geom_km") or 0, t.get("rows_all") or 0) for t in tables.values() if isinstance(t, dict)), default=(0, 0))
        if km: found[area] = (km, n)
    return found


def catalogue(old=()):
    """The rows of all sources in the catalogue that have lines. old: the rows there are, whose km stay when the disk is not here."""
    import yaml
    from rst import places
    out = places.folder("RST_OUT")
    kept = {(r["seen_in"].split(":")[0], r["dataset"], r["country"], r["area"]): r for r in old}
    pipes, areas, names = {}, collections.defaultdict(set), countries()
    for path in sorted((ROOT / "pipelines").glob("*.yaml")):
        c = yaml.load(path.read_text(encoding="utf-8"), Loader=yaml.CSafeLoader)
        own = {v["record"]: k for k, v in c["areas"].items() if isinstance(v, dict) and v.get("record")}
        for i in c.get("catalogue_ids") or own or [c["id"]]:
            pipes.setdefault(i, path.stem)
            areas[i] |= {own[i]} if i in own else set(c["areas"])
    codes = {a for s in areas.values() for a in s}
    made, stats = [], {}
    for path in sorted((ROOT / "sources").glob("*.yaml")):
        text = path.read_text(encoding="utf-8")
        line = {m[1]: text.count("\n", 0, m.start()) + 1 for m in re.finditer(r"^- id: *['\"]?(\w+)", text, re.M)}
        for r in yaml.load(text, Loader=yaml.CSafeLoader):
            i, lic = r["id"], r["license"]
            pipe = pipes.get(i)
            if pipe and pipe not in stats: stats[pipe] = measured(pipe, out)
            km = {a: v for a, v in stats.get(pipe, {}).items() if a in areas[i]}
            if not (str(r["geometry"]).startswith("line") or km): continue
            first, second = (i.split("_") + ["", ""])[:2]
            code = {"uk": "UK", "gb": "UK"}.get(first, first.upper())
            guess = f"{code}-{second.upper()}" if f"{code}-{second.upper()}" in codes else code if code in names else "world"
            of = collections.defaultdict(lambda: [0, 0])  # by country; an area of its own only where a source has no other
            for a, (k, n) in km.items():
                of[a[:2]][0] += k
                of[a[:2]][1] += n
            here = {a[:2] for a in areas[i]} or {guess[:2] if guess != "world" else guess}
            size = r["size"] if isinstance(r["size"], dict) else {}
            for c in sorted(here):
                one = [a for a in areas[i] if a[:2] == c]
                area = one[0] if len(one) == 1 else guess if c == guess[:2] and not pipe else c
                if c == "GB": area = area.replace("GB", "UK", 1)
                k, n = of.get(c, (None, None))
                if not k and len(here) == 1:
                    k, n = size.get("road_km") or size.get("km") or number(r["size"] if not size else None), size.get("rows")
                hold, given = lic.get("hold"), lic.get("redistribute")
                note = [f"held: pipelines/{pipe}.yaml" if pipe else "in the catalogue, not converted"]
                if hold: note.append("on hold: " + short(hold, 160))
                later = r.get("superseded_by") or []
                if ids := [x["id"] for x in ([later] if isinstance(later, dict) else later)]: note.append("same roads as " + ", ".join(ids))
                who = r.get("origin_of_values") or {}
                row = dict(country="UK" if c == "GB" else c, area=area + (f": {short(r['region'], 90)}" if len(here) == 1 and r["region"] != names.get(c, ("",))[0] else ""),
                           publisher=short(no_names(r["publisher"]), 120), dataset=short(no_names(r["name"]), 140), geometry="lines", km=round(k) if isinstance(k, (int, float)) and k else "",
                           objects=n if isinstance(n, int) and n else "", attributes=" ".join(r["kind"]), license=short(lic["name"], 140) or "none named in the record", license_read_on=lic.get("read_on") or "",
                           share_alike="yes" if given == "share_alike" else {"yes": "yes", "no": "no", True: "yes", False: "no"}.get(lic.get("share_alike"), "not known"),
                           status="unclear" if hold and given in ("yes", "share_alike") else STATUS_OF[given],
                           values_from_others=short(who.get("said"), 160) if isinstance(who, dict) and str(who.get("verdict")) in ("own with bought parts", "bought") else "",
                           link=r.get("landing_url") or r.get("data_url") or "", seen_in=f"sources/{path.name}:{line.get(i, 1)} {i}", note="; ".join(note))
                before = kept.get((f"sources/{path.name}", row["dataset"], row["country"], row["area"]))
                if pipe and not stats.get(pipe) and before: row |= {x: before[x] for x in ("km", "objects")}
                made.append({x: str(v) for x, v in row.items()})
    one = {}
    for r in sorted(made, key=lambda r: -float(r["km"] or 0)):  # two records of one data set are one row
        key = r["country"], r["area"], r["publisher"].lower(), r["dataset"].lower(), r["link"]
        if key in one: one[key] |= dict(attributes=" ".join(dict.fromkeys((one[key]["attributes"] + " " + r["attributes"]).split())), note=one[key]["note"] + "; also record " + r["seen_in"].split()[-1])
        else: one[key] = r
    return list(one.values())


def kind(r):
    if r["status"] == "closed": return "closed"
    if r["status"] == "open" and r["share_alike"] != "yes" and "OpenStreetMap" in r["values_from_others"]: return "unclear"  # partly OpenStreetMap's, under other terms
    return "unclear" if r["status"] == "unclear" else "share_alike" if r["share_alike"] == "yes" else "open"


def held(r):
    return "held: pipelines/" in r["note"]


def reach(these):
    """Km of roads that a list of rows reaches in one country, no road twice: of each area only its largest set counts, and a
    country is the larger of its own largest set and the sum of its parts. So it is a lower bound."""
    best = collections.defaultdict(float)
    for r in these:
        if r["km"] and r["geometry"] == "lines":
            a = r["area"].split(":")[0]
            best[a] = max(best[a], float(r["km"]))
    whole, parts = max((v for a, v in best.items() if "-" not in a), default=0), sum(v for a, v in best.items() if "-" in a)
    return max(whole, parts)


def count(all_rows):
    """{country: {kind: (data sets, km no road twice)}}, and under "on map" whether we hold one that may be shown."""
    by = collections.defaultdict(list)
    for r in all_rows: by[r["country"]].append(r)
    return {c: {k: (len(x := [r for r in rs if kind(r) == k]), round(reach(x))) for k in ("open", "share_alike", "unclear", "closed")} | {"on map": any(held(r) and kind(r) == "open" for r in rs)}
            for c, rs in by.items()}


def order(r):
    return r["country"], r["area"], r["publisher"], r["dataset"], r["link"]


def main():
    now = rows() if FILE.exists() else []
    if "--write" in sys.argv:
        made = catalogue(now)
        have = {address(r["link"]) for r in made} - {""}  # a source that has come into the catalogue leaves the rows from other notes
        now = sorted([r for r in now if not CATALOGUE.match(r["seen_in"]) and address(r["link"]) not in have] + made, key=order)
        with open(FILE, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, COLUMNS, lineterminator="\n")
            w.writeheader()
            w.writerows(now)
    names, c = countries(), count(now)
    total = collections.defaultdict(collections.Counter)
    print(f"{'country':34}{'open':>16}{'share-alike':>16}{'unclear':>16}{'closed':>8}  on our map")
    for code, v in sorted(c.items(), key=lambda x: (names[x[0]][1], -x[1]["open"][1])):
        print(f"{names[code][0][:32]:34}" + "".join(f"{v[k][0]:>5}{v[k][1]:>11,}" for k in ("open", "share_alike", "unclear")) + f"{v['closed'][0]:>8}  {'yes' if v['on map'] else 'no'}")
        for k in ("open", "share_alike", "unclear", "closed"): total[names[code][1]].update({k: v[k][0], k + " km": v[k][1]})
    for place, t in [*sorted(total.items()), ("all", sum(total.values(), collections.Counter()))]:
        print(f"{place:34}" + "".join(f"{t[k]:>5}{t[k + ' km']:>11,}" for k in ("open", "share_alike", "unclear")) + f"{t['closed']:>8}")


if __name__ == "__main__":
    main()
