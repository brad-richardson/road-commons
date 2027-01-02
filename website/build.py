"""Writes website/public/, the whole site, from the catalogue. Nothing else in the repo is meant for the public.

uv run python website/build.py          needs no data disk; run website/snapshot.py before it when converted data or licences changed
uv run python website/build.py --ahead  while the edition online still has share-alike files: builds the site as it will be with the next one, to look at. release.py never does
uv run python website/check.py          then checks the numbers and looks for private text"""
import csv, datetime, html, json, math, re, sys, unicodedata

import figures as F
import map_files, registry
from rst import general_limits, hosting, license_use
from rst.overture_form import RENAMED

OUT = F.HERE / "public"
NAME = "Road Commons"
REPO = "https://github.com/brad-richardson/road-commons"  # the public repo; its issues are the only contact
SITE = hosting.SITE + "/"
GUIDES = {"guide_reuse": "REUSE", "guide_agencies": "FOR-AGENCIES", "guide_count": "HOW-WE-COUNT"}  # the long texts, repo/guides/*.template.md: the pages are short and lead to them on GitHub
guide_at = lambda name: f"{REPO}/blob/main/guides/{name}.md"
CLASS_NAMES = ("under 1%", "1 to 10%", "10 to 30%", "30 to 60%", "60% and more")
MILE = 1.609344
HEADLINE = "Road data anyone can reuse"  # on the first view and in the preview picture
TITLE = f"{NAME}: road data from public agencies"
ABOUT = "Speed limits, traffic volumes, surface, lanes and road width that agencies let anyone reuse. See coverage by country and download tables."
PREVIEW_ALT = "A round road sign that says {}, with that part of its ring filled. Below it, the signs of eight countries, from a full ring to blank ones."  # preview.py draws it from the front page
# Cloudflare's own lines, as its dashboard gives them. The token only names the site and is in every page, so it is no secret. The one thing that the pages load from elsewhere.
COUNTER = """<!-- Cloudflare Web Analytics --><script type='module' src='https://static.cloudflareinsights.com/beacon.min.js' data-cf-beacon='{"token": "432770d3fdbf41ff8a05c4526e5829b1"}'></script><!-- End Cloudflare Web Analytics -->"""
LOGO = '<svg viewBox="0 0 24 24" aria-hidden="true"><circle class="st" cx="12" cy="12" r="9"/><circle class="ss" cx="12" cy="12" r="9" pathLength="100"/></svg>'
# GitHub's mark, "mark-github" of its Octicons, for the menu
MARK = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M6.766 11.328c-2.063-.25-3.516-1.734-3.516-3.656 0-.781.281-1.625.75-2.188-.203-.515-.172-1.609.063-2.062.625-.078 1.468.25 1.968.703.594-.187 1.219-.281 1.985-.281.765 0 1.39.094 1.953.265.484-.437 1.344-.765 1.969-.687.218.422.25 1.515.046 2.047.5.593.766 1.39.766 2.203 0 1.922-1.453 3.375-3.547 3.64.531.344.89 1.094.89 1.954v1.625c0 .468.391.734.86.547C13.781 14.359 16 11.53 16 8.03 16 3.61 12.406 0 7.984 0 3.563 0 0 3.61 0 8.031a7.88 7.88 0 0 0 5.172 7.422c.422.156.828-.125.828-.547v-1.25c-.219.094-.5.156-.75.156-1.031 0-1.64-.562-2.078-1.609-.172-.422-.36-.672-.719-.719-.187-.015-.25-.093-.25-.187 0-.188.313-.328.625-.328.453 0 .844.281 1.25.86.313.452.64.655 1.031.655s.641-.14 1-.5c.266-.265.47-.5.657-.656"/></svg>'
e = lambda s: html.escape(str(s), quote=True)
n = lambda x: f"{x:,.0f}"


def pct(share, km):
    return "" if not km else "under 1%" if share < 0.01 else f"{100 * share:.0f}%"


def near(x):
    """As page.js says lengths (`len`): no closer than the road totals are."""
    step = 1 if x < 1000 else 100 if x < 1e4 else 1000
    return f"{x / 1e6:.1f} million" if x >= 1e6 else n(math.floor(x / step + 0.5) * step)


def rough(km):
    return f"{km / 1e6:.1f} million" if km >= 1e6 else n(round(km, -3))


# ---- signs: one for each place, a circle or a plate as on the limit signs there. The filled part of its border is the share of road length with open values.
# page.js changes a sign by the same three things: the drawing (ring, ring-d, ring-n and the same for plate), --p and the text
PLATES, YELLOW = {"US", "CA", "PR", "GU", "VI", "AS", "MP"}, {"SE", "FI", "IS"}  # yellow is the ground of the limit signs there
YELLOW_SAYS = "Yellow because limit signs are yellow there."  # after the share when the mouse is on a sign, and in a line beside the first sign on the page of the place and beside the map
COLUMNS = (("North America", "South America"), ("Europe", "Asia"), ("Africa", "Oceania"))  # about as tall as each other
OPEN_ROWS = {"North America": 5}  # regions of a continent that stand open, else 6: those with the most km of road with data. One less where the states have a line of their own. The same in page.js
OPEN_FROM = 0.01  # share of road length from which a region has a bar; the others are names in the fold of their continent. The same in page.js


def general_rule(snap):
    """The sentence on limits that may be only a state's general rule, for the guide on how we count: beside what counts, or under what does not, as LIVE in rst/general_limits.py has it. Nothing while it is off."""
    said = snap.get("general_rule") or {"switch": "off", "km": 0}
    if said["switch"] != general_limits.LIVE: raise SystemExit(f"the snapshot was made with LIVE = {said['switch']!r} in rst/general_limits.py, now it is {general_limits.LIVE!r}; run website/snapshot.py")
    text = " " + e(general_limits.sentence(rough(said["km"]), general_limits.ON_MAP)) if general_limits.live() else ""
    return {"general_beside": text if said["switch"] == "beside" else "", "general_left_out": text if said["switch"] == "left_out" else ""}


def symbols():
    ring = lambda cls, r=26, more="": f'<circle class="{cls}" cx="32" cy="32" r="{r}"{more}/>'
    plate = lambda cls, at=6, more="": f'<rect class="{cls}" x="{at + 5}" y="{at}" width="{54 - 2 * at}" height="{64 - 2 * at}" rx="5"{more}/>'
    out = []
    for name, shape, thin, turn in (("ring", ring, 29, ' transform="rotate(-90 32 32)"'), ("plate", plate, 3, "")):
        out += [f'<g id="{name}">{shape("sf")}{shape("st")}{shape("ss", more=chr(32) + "pathLength=" + chr(34) + "100" + chr(34) + turn)}</g>', f'<g id="{name}-d">{shape("sf")}{shape("st")}{shape("sd")}</g>', f'<g id="{name}-n">{shape("sn", thin)}</g>']
    out.append('<g id="pin"><path d="M12 31C8 24 2 18.5 2 11.5a10 10 0 0 1 20 0C22 18.5 16 24 12 31z"/><circle cx="12" cy="11.5" r="3.5"/></g>')  # a place that was searched for
    return f'<svg class="symbols" width="0" height="0" aria-hidden="true"><defs>{"".join(out)}</defs></svg>'


def plate(k):
    return k in PLATES or k.startswith("US-")


def sign(k, p, text=None):
    box, state = plate(k), "" if p["km"] else "-d" if p["any"] else "-n"
    text = k.removeprefix("US-").replace("UK", "GB") if text is None else text
    style = f'--p:{max(100 * p["share"], 3):.4g}' if not state else ""
    style += ";--ground:var(--yellow)" if k in YELLOW else ""
    return f'<svg class="sign{f" c{len(text)}" if len(text) > 2 else ""}" viewBox="0 0 64 64" aria-hidden="true"{f""" style="{style.strip(";")}\"""" if style else ""}><use href="#{"plate" if box else "ring"}{state}"/><text x="32" y="39.5">{e(text)}</text></svg>'


def spoken(r, a):
    p = r[F.SHOWN[a][0]]
    return f'{r["name"]}: ' + (pct(p["share"], p["km"]) or ("no share known" if p["any"] else "nothing yet"))


def colored(k, p):
    return f". {YELLOW_SAYS}" if k in YELLOW and p["any"] else ""  # the thin sign of nothing yet has no ground


def has_any(r):
    return any(r[t]["any"] for t, *_ in F.ATTRIBUTES.values())


def fold_line(more, few, all_):
    """The line of a fold: more regions with a bar, and those under OPEN_FROM. page.js says the same for the other attributes."""
    if few == all_: return f"All {all_} regions have minimal or no coverage"
    return ", ".join(x for x in (more and f"{more} with fewer km", few and f"{few}{'' if more else ' region' + 's' * (few != 1)} with minimal or no coverage") if x)


def bars(places, first):
    """Regions as rows, highest share first: name, bar, share."""
    return '<ul class="rows" role="list">' + "".join(f'<li><a href="#{k}"><span>{e(r["name"])}</span><i class="bar" style="--x:{100 * r[first]["share"]:.1f}"></i><b>{pct(r[first]["share"], r[first]["km"])}</b></a></li>' for k, r in sorted(places, key=lambda x: (-x[1][first]["share"], x[1]["name"]))) + "</ul>" if places else ""


def names(places, first):
    """Regions under OPEN_FROM: only their names, by why they have no bar."""
    kinds = (("Under 1% of road length", lambda p: p["km"]), ("Only points, filled-in or modeled values", lambda p: not p["km"] and p["any"]), ("No agency data here yet", lambda p: not p["any"]))
    its = [(text, sorted((r["name"], k) for k, r in places if is_(r[first]))) for text, is_ in kinds]
    return "".join(f'<h3>{text}</h3><ul class="only-names" role="list">{"".join(f"<li><a href={chr(34)}#{k}{chr(34)}>{e(n)}</a></li>" for n, k in x)}</ul>' for text, x in its if x)


def wall(rows, us):
    """The regions by continent, for what the page shows first: a few open, all others in one closed fold. page.js makes the same for another attribute."""
    first = F.SHOWN[F.START][0]
    split = lambda its: ([x for x in its if x[1][first]["share"] >= OPEN_FROM], [x for x in its if x[1][first]["share"] < OPEN_FROM])

    def land(c):
        mine = [(k, r) for k, r in rows.items() if r["continent"] == c]
        some, few = split(mine)
        some.sort(key=lambda x: (-x[1][first]["km"], x[1]["name"]))
        open_, more = some[:OPEN_ROWS.get(c, 6)], some[OPEN_ROWS.get(c, 6):]
        out = f"<section><h2>{c}</h2>{bars(open_, first)}"
        if c == "North America":
            states, small = split(us.items())
            out += f'<details class="by-state"><summary>United States, by state</summary>{bars(states, first)}{names(small, first)}</details>'
        if more or few: out += f'<details class="rest"><summary>{fold_line(len(more), len(few), len(mine))}</summary>{bars(more, first)}{names(few, first)}</details>'
        return out + "</section>"
    return "".join(f'<div class="column">{"".join(map(land, column))}</div>' for column in COLUMNS)


def row(rows):
    """The few signs on the front page. Their names are for screen readers and the mouse; cut: not on narrow phones."""
    first, cut = F.SHOWN[F.START][0], lambda k: "".join(f" cut{i}" for i, few in enumerate(F.ROW_NARROW) if k not in few).strip()
    return "".join(f'<a href="#{k}"{f' class="{c}"' if (c := cut(k)) else ""} title="{e(says := spoken(rows[k], F.START) + colored(k, rows[k][first]))}" aria-label="{e(says)}">{sign(k, rows[k][first])}</a>' for k in F.ROW)


def key():
    """One line above the regions. The second and third kind stand only in the order by what is missing; elsewhere such regions are names under a heading."""
    return "".join(f'<li><i class="bar{kind}" style="--x:30"></i><span>{text}</span></li>' for kind, text in (("", "The red part is the share of a region’s road length with agency data here. <a href=\"how-we-count.html\">How we count</a>"), (" dashed", "Only points, filled-in or modeled values."), (" empty", "No agency data here yet.")))


def switch(group="show", names={a: name for a, (_, name, _) in F.SHOWN.items()}, start=F.START, more=""):
    """The choice of the attribute, on the front page and above the regions; page.js keeps them the same."""
    return f'<fieldset class="switch needs-js"{more}><legend>Show</legend>' + "".join(f'<label><input type="radio" name="{group}" value="{a}"{" checked" if a == start else ""}><span>{name}</span></label>' for a, name in names.items()) + "</fieldset>"


def map_switch():
    """The same choice on the map, with truck volumes, which only the map has, and without road width, which it does not have; any data is there as soon as the tiles have it; and which roads count. Both are the letters of coverage-map.js."""
    shown = json.loads(F.COVERAGE_JSON.read_text(encoding="utf-8"))["shown"]
    names = {a: name for a, name in ({a: name for a, (_, name, _) in F.SHOWN.items()} | {a: name for a, name in F.ON_THE_MAP.items() if a not in F.ATTRIBUTES}).items() if a in shown}
    return switch("layer", names, F.START if F.START in names else next(iter(names)), ' id="layer"') + '<label class="check needs-js detailed"><input type="checkbox" id="main-roads"> Main roads only</label>'


def attribute_css():
    """Hides what belongs to the attributes that are not chosen. Without the script the first one is."""
    return "".join(f'.js[data-show={a}] :is({",".join("." + b for b in F.SHOWN if b != a)}):not(.{a}){{display:none}}' for a in F.SHOWN) + f"html:not(.js) .post figcaption>:not(.{F.START}){{display:none}}"


WHAT = {**{t: name for t, name, _ in F.ATTRIBUTES.values()}, "observed": "Observed speeds", "attributes": "Road attributes"}
LETTER = {**{t: a for a, (t, *_) in F.ATTRIBUTES.items()}, "observed": "o", "attributes": "r"}
KIND_OPTIONS = WHAT | {"attributes": "Any road attribute"}  # surface, lanes and width, and also shoulders, medians and the like
FAMILIES = {"by": "Creative Commons BY", "pd": "Public domain or CC0", "gov": "Government and other open terms", "free": "No credit required"}


def family(s):
    """For the filter by license."""
    kind = "pd" if re.search(r"CC0|public domain|PDDL|Zero|noConditions", s["licence"], re.I) else "by" if re.search(r"^CC BY|^Creative Commons|Commons Attribution", s["licence"]) else "gov"
    return kind + ("" if s["asked"] else " free")


# Whether the data can go into OpenStreetMap, as the page holds it for a filter: data-o is one of these words for each data set of the entry
OSM = {"yes": "yes", "yes, permission on file": "permission", "needs permission": "ask", "not settled": "open", "no": "no"}


def date(text):
    """Dec 21, 2026 from 2026-12-21, and Dec 2026 from 2026-12."""
    year, month, *day = text.split("-")
    return f"{datetime.date(2000, int(month), 1):%b} " + (f"{int(day[0])}, " if day else "") + year


def megabytes(files):
    b = sum(f["bytes"] for f in files)
    return "under 1 MB" if b < 1e6 else f"{b / 1e6:.0f} MB" if b < 1e9 else f"{b / 1e9:.1f} GB"


def our_tables(files):
    """The links to our own tables of one source: one button, or for several files one button that opens a line for each area with its kinds of values. Every source with more than one file looks the same (the owner, 2026-12-30)."""
    if len(files) == 1:
        return f'<a class="button" href="{e(files[0]["url"])}">Download</a> <span class="soft">Parquet, {megabytes(files)}</span>'
    if not files: return ""
    themes, places = {f["theme"] for f in files}, {f["place"] for f in files}
    theme = lambda f: f["theme"].replace("_", " ").replace("traffic", "traffic volumes")
    name = lambda f: f["place"] + (f", {theme(f)}" if len(themes) > 1 else "") if len(places) > 1 else theme(f)
    by_name = lambda f: unicodedata.normalize("NFKD", name(f).casefold().replace("ø", "o").replace("æ", "ae")).encode("ascii", "ignore")  # Å under A and Ø under O, where most visitors look
    size = f'<span class="soft">Parquet, {megabytes(files)} in all</span>'
    rows = []  # a line for each area, with its kinds of values. Not "region": that word is for the countries, territories and states of the page
    for place in sorted(places, key=lambda p: by_name({"place": p, "theme": ""})):
        own = sorted((f for f in files if f["place"] == place), key=lambda f: f["theme"])
        twice = {x for x in themes if sum(f["theme"] == x for f in own) > 1}  # two data sets of one entry with the same kind of values in one area: their titles tell them apart
        word = lambda f: f'{f["of"]}, {theme(f)}' if f["theme"] in twice and f.get("of") else theme(f)
        inner = f'<b>{e(place)}</b> ' + " ".join(f'<a href="{e(f["url"])}" aria-label="{e(place)}, {e(word(f))}">{e(word(f))}</a>' for f in own) if len(themes) > 1 or twice else " ".join(f'<a href="{e(f["url"])}">{e(place)}</a>' for f in own)
        rows.append(f'<li data-a="{e(own[0].get("area", ""))}">{inner} <small>{megabytes(own)}</small></li>')
    return f'<details class="many"><summary class="button">{f"Download by area ({len(places)})" if len(places) > 1 else f"Download ({len(files)} tables)"}</summary><ul class="areas">{"".join(rows)}</ul></details> {size}'


def our_check(s, led, records):
    """{theme: (at a glance, sentences)}: what our own check says of the values, apart from what the agency says."""
    out = {}
    for th, table in (("limits", "speed_limits"), ("volumes", "traffic")):
        if th in s["holds"]:
            out[th] = F.verdict(th, [r for r in led if r["source"] in records and r["theme"] == th], s["tests"].get(table, {}), sum(s["kinds"].get(table, {}).values()), s["ours"])
    return {th: v for th, v in out.items() if v[1]}


SAID = {"c": ("Posted or counted", ("posted", "counted")), "e": ("Estimated or general rule", ("estimated", "general rule")), "u": ("Not stated", ("not stated",))}
AGES = {"new": "Last 10 years", "old": "Over 10 years", "none": "Year unknown"}


def says(s):
    """For the filter by what the agency says: the kinds that make up a tenth or more of the length."""
    out = set()
    for t, by in s["kinds"].items():
        if t != "speed_limit_areas" or len(s["kinds"]) == 1:
            out |= {k for k, (_, names) in SAID.items() if sum(by.get(x, 0) for x in names) >= 0.1 * sum(by.values())}
    return " ".join(sorted(out))


def age(s, today):
    return "none" if not s["year"] else "old" if int(s["year"][-4:]) < today.year - 10 else "new"


def known_problems(s, titles):
    """What is known to be wrong or unclear in our table: a link to the notes beside it. Where they differ from state to state, their text, behind one more line."""
    if not s["faults"]: return s["papers"] and f'<a href="{e(s["papers"])}">In the notes on our table</a> (JSON)'
    names = {f["area"]: f["place"] for f in s["ours"]}

    def words(text):  # `id` of another source leads to its entry; flags look like the columns they stand in
        text = re.sub(r"`(\w+)`", lambda m: f'<a href="#{titles[m[1]][0]}">{e(titles[m[1]][1])}</a>' if m[1] in titles else m[0], e(text))
        return re.sub(r"`(\w+)`|(?<![\w#\"])([a-z\d]+(?:_[a-z\d]+)+)(?![\w\"])", lambda m: f"<code>{m[1] or m[2]}</code>", text)
    parts = "".join(f"<p><b>{e(names[a])}:</b> {words(t)}</p>" for a, t in sorted(((a, t) for a, t in s["faults"].items() if a), key=lambda x: names[x[0]]))
    return f'<details class="faults"><summary>For all states{f", and for {len(s["faults"]) - 1} of them" if parts else ""}</summary><p>{words(s["faults"][""])}</p>{parts}</details>'


def used_here(s, titles):
    """Which part of a source is used, where another one on the page has the same roads. s["kept"]: [{else, and what applies of rows, columns, tables, areas}] from snapshot.py."""
    if not s["kept"]:  # handed out beside a source that has all of its roads, or nothing to say
        return "" if s["counted"] or not any(s["holds"].get(t, {}).get("km") for t in ("limits", "volumes")) else "These roads are in none of the shares."
    see = lambda ks: _and(dict.fromkeys(f'<a href="#{titles[k["else"]][0]}">{e(titles[k["else"]][1])}</a>' for k in ks if k["else"] in titles))
    rest = lambda ks, what: f" For {what}, see {see(ks)}." if see(ks) else ""
    by_column, by_row = ([k for k in s["kept"] if bool(k.get("columns")) == x] for x in (True, False))
    parts, out = [k for k in by_row if k.get("rows")], []
    if len(parts) == 1: out.append(f"A part of it: {e(parts[0]['rows'])}." + rest(parts, "the rest"))
    elif parts: out.append("A part of it: the roads for which other sources here have nothing." + (rest(parts, "the rest") if len({k["else"] for k in parts}) < 3 else ""))  # the names of many would fill the entry
    for k in by_column:
        words = e(F.attribute_words([RENAMED.get(c, c) for c in k["columns"]]))
        out.append((f"The {words}: only {e(k['rows'])}." if k.get("rows") else f"All but the {words}.") + rest([k], "the rest" if k.get("rows") else "that"))
    for k in by_row:  # all of a table or of an area
        if k.get("rows"): continue
        what = " and ".join(WHAT[t].lower() for t in dict.fromkeys(F.TABLE[t] for t in k.get("tables", ())))
        out.append(f"All but {'the ' + what if what else 'one area' if len(k.get('areas', ())) == 1 else 'some areas'}{' of some areas' if what and k.get('areas') else ''}." + rest([k], "those" if what or len(k.get("areas", ())) != 1 else "that area"))
    return " ".join(out) + ("" if s["counted"] else " These roads are in none of the shares.")


def _and(words):
    *some, last = [*words] or [""]
    return f"{', '.join(some)} and {last}" if some else last


def label(s):
    """What one of several parts of an entry has, in front of what holds only for that part."""
    return _and([WHAT[t] if not i else WHAT[t].lower() for i, t in enumerate(s["holds"])])


def together(parts, value):
    """A fact of an entry: once where it is the same for all its parts, else with the name of the part it belongs to."""
    said = [value(s) or "" for s in parts]
    return said[0] if len(set(said)) == 1 else "".join(f'<div class="part">{e(label(s))}: {x}</div>' for s, x in zip(parts, said) if x)


def lengths(s, per, unit):
    """Surface, lanes and width of one source with their km, what does not count, and what else its table has."""
    length = lambda km: f"{near(km / per)} {unit if near(km / per) != '1' else unit.rstrip('s')}"
    out, words = [], [w for w in s["has"].split(", ") if w]
    for th in F.ROAD_THEMES:
        if not (x := s["road"].get(th)): continue
        less = [f"{length(x[k])} {what}" for k, what in (("default", "filled in by a rule"), ("class", "given only as a class"), ("track", "only on tracks and minor roads")) if x[k]]
        out.append(f"{WHAT[th]}: " + (length(x["real"]) + (", and " if less else "") if x["real"] else "") + (f"{_and(less)}, not counted" if less else "") + ".")
        words = [w for w in words if w not in OF_THEME[th]]
    if any(x["extra"] for x in s["road"].values()) and s["ours"]: out.append("In our table, look in the column <code>extra</code>.")
    if words: out.append(("Also " if out else "") + ", ".join(words) + ".")
    text = " ".join(out)
    return text[:1].upper() + text[1:]


OF_THEME = {"surface": ("surface",), "lanes": ("number of lanes",), "width": ("road width", "paved width", "road width with shoulders")}  # words of F.COLUMNS that the km already stand for


def joined(entry, rows):
    """The entry with what its parts have together: title, place, year, places of each kind of data."""
    parts = entry["parts"]
    one = lambda key, more: parts[0][key] if len({s[key] for s in parts}) == 1 else F.beginning([s[key] for s in parts]) or more
    kinds = {}
    for s in parts:
        for t in s["holds"]: kinds.setdefault(LETTER[t], set()).update(s["areas"])
        for t, x in s["road"].items(): kinds.setdefault(LETTER[t], set()).update(x["places"] & set(s["areas"]))
    known = [s["year"] for s in parts if s["of_values"]] or [s["year"] for s in parts if s["year"]]
    areas = sorted(set().union(*(s["areas"] for s in parts)))
    return entry | {"title": one("title", "; ".join(s["title"] for s in parts)), "where": one("where", max(parts, key=lambda s: len(s["areas"]))["where"]), "year": max(known, key=lambda y: (y[-4:], len(y)), default=""),
                    "areas": areas, "kinds": kinds, "apart": {a: " ".join(sorted(at)) for a, at in kinds.items() if at != set(areas)}}


ROAD_ONE = {"surface": "Surface", "lanes": "Number of lanes", "width": "Road width"}  # where the page speaks of one thing, not of several


def absent_words(gone):
    """"Traffic volumes and surface: not in our download"."""
    names = [ROAD_ONE.get(t, WHAT[t]) for t in gone]
    return _and([names[0], *(x.lower() for x in names[1:])]) + ": not in our download"


def source_item(x, titles):
    """One entry. At a glance: agency, title, place, length, license, last pulled and the links; the rest when it is opened. What the agency does not state is left out.
    x["parts"]: one of our data sets, or several of the same source; titles: {id of a data set: (id of its entry, title of the entry)}."""
    parts, first = x["parts"], x["parts"][0]
    per, unit = (MILE, "miles") if {a[:2] for a in x["areas"]} == {"US"} else (1, "km")
    held = []
    for s in parts:
        there = ", ".join(WHAT[t].lower() for t in F.ROAD_THEMES if s["road"].get(t, {}).get("real"))
        for t, h in s["holds"].items():
            length = f'{n(h["km"] / per)} {unit if n(h["km"] / per) != "1" else unit.rstrip("s")}' if h["km"] else f'{n(h["rows"])} points or records'
            odd = s["check"].get(t, ("",))[0]
            held.append(f"<span><small>{WHAT[t]}</small> {length}" + (f'<small class="odd">{odd}</small>' if odd else "") + (f'<small class="which">{there}</small>' if there and t == "attributes" else "") + "</span>")
        if there and "attributes" not in s["holds"]: held.append(f'<span><small>Also has</small> {there}</span>')
    link = lambda url, text: f'<a href="{e(url)}" rel="noopener">{e(text)}</a>' if re.match("https?://", str(url or "")) else e(text)
    region = "" if all(w in first["publisher"] for w in re.findall(r"\w+", x["where"])) else f'<span class="soft">{e(x["where"])}</span>'

    def pages(key, text):  # one link, or one for each part that has another address
        urls = {s[key]: s for s in reversed(parts) if s[key] and (key == "download" or s[key] not in {p["download"] for p in parts})}  # the info page of one part can be the data of another
        return " ".join(link(u, text if len(urls) == 1 else f"{text}: {label(s).lower()}") for u, s in reversed(urls.items()))
    theirs = " ".join(filter(None, (pages("download", "Original data"), pages("link", "Info page"))))
    gone = F.not_in_download(parts)
    absent = f'<p class="gone">{absent_words(gone)}; get {"it" if len(gone) == 1 and gone[0] in ROAD_ONE else "them"} from the {link(first["download"] or first["link"], "publisher")}.</p>' if gone else ""
    links = our_tables([{**f, "of": s["title"]} for s in parts for f in s["ours"]]) + (f' <span class="theirs{" long" * (theirs.count("<a ") > 2)}">{theirs}</span>' if theirs else "")  # the agency's two links stay side by side
    of = lambda value: together(parts, value)
    facts = (("Made of", "".join(f'<div class="part">{e(label(s))}: {e(s["title"])}</div>' for s in parts) if not all(s["title"].startswith(x["title"]) for s in parts) else ""),
             ("It has", " ".join(filter(None, (lengths(s, per, unit) for s in parts)))), ("Used here", of(lambda s: used_here(s, titles))), ("Credit" if first["asked"] else "Credit (not required)", f'<span class="credit-line">{e(first["credit"])}</span>'), ("Also asked", of(lambda s: e(s["conditions"]))), ("Publisher on warranty", of(lambda s: s["warranty_page"] and link(s["warranty_page"], "its own words"))),
             ("The publisher says", " ".join(filter(None, map(said, parts)))), ("Origin", of(lambda s: e(s["origin"]))), ("Our check", " ".join(filter(None, (check_text(s, len(parts) > 1) for s in parts)))),
             ("Data from", of(lambda s: s["year"]) if len({s["year"] for s in parts}) > 1 else ""), ("Last downloaded", of(lambda s: date(s["pulled"])) if len({s["pulled"] for s in parts}) > 1 else ""),
             ("Publisher’s date", of(lambda s: s["updated"] and date(s["updated"]))), ("Updates", of(lambda s: "" if s["frequency"] == "unknown" else s["frequency"])), ("Format", of(lambda s: s["format"])), ("Terms checked", of(lambda s: date(s["terms_checked"]))),
             ("Can go into OpenStreetMap", of(lambda s: s["osm_import"].capitalize())),
             ("Known problems", of(lambda s: known_problems(s, titles))))
    apart = f' data-apart="{e(json.dumps(x["apart"], separators=(",", ":")))}"' if x["apart"] else ""
    old = "".join(f'<span id="{s["id"]}"></span>' for s in parts[1:])  # the addresses of the others lead here too
    return (f'<li id="{x["id"]}" data-p="{" ".join(x["areas"])}" data-h="{" ".join(a for a in LETTER.values() if a in x["kinds"])}"{apart} data-l="{family(first)}" data-o="{" ".join(sorted({OSM[s["osm_import"]] for s in parts}))}" data-s="{" ".join(sorted({k for s in parts for k in says(s).split()}))}" data-y="{x["age"]}">{old}<div class="who"><h3>{e(first["publisher"])}</h3><p>{e(x["title"])}</p>{region}</div>'
            f'<p class="held">{"".join(held)}</p><p class="lic"><small>License</small> {link(first["licence_link"], first["licence"])}</p><p class="pulled"><span><small>Data from</small> {x["year"] or "year unknown"}</span> <span><small>Last downloaded</small> {date(max(s["pulled"] for s in parts)).replace(" ", "&nbsp;")}</span></p>'
            f'<div class="get">{links}{absent}</div><details class="more"><summary>Credit line and details</summary><dl>{"".join(f"<div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in facts if v)}</dl><p><a href="#{x["id"]}">Link to this entry</a></p></details></li>')


# The columns of sources.csv; repo/COLUMNS.template.md explains them. With the downloads on, `our_file` comes after them
LIST = ("id", "publisher", "title", "place", "country_codes", "speed_limits_km", "speed_limits_points", "traffic_volumes_km", "traffic_volumes_points", "observed_speeds_km", "observed_speeds_points", "road_attributes_km", "road_attributes_points", "kind_of_values", "origin", "our_check",
        "data_year", "last_pulled", "source_updated", "update_frequency", "format", "license", "license_link", "share_alike", "osm_import", "terms_checked", "credit", "credit_required", "conditions", "publisher_on_warranty", "info_page", "download_page")
LAST = ("entry",)  # the source on the page that the row belongs to


def check_text(s, named=False):
    return " ".join((f"{WHAT[t]}: " if named or {"limits", "volumes"} <= set(s["holds"]) else "") + text for t, (_, text) in s["check"].items())


def kinds(s):
    """What the agency says. speed limits: posted 68%, general rule 32%; traffic volumes: ..."""
    out = {}
    for t, by in s["kinds"].items():  # limits of areas come after limits of roads and have no km, so they do not count here
        out.setdefault(F.TABLE[t], by)
    share = lambda x, by: "under 1%" if (p := 100 * x / sum(by.values())) < 1 else f"{min(p, 99) if len(by) > 1 else p:.0f}%"
    return "; ".join(f"{WHAT[t].lower()}: " + ", ".join(f"{k} {share(x, by)}" for k, x in sorted(by.items(), key=lambda y: -y[1])) for t, by in out.items())


UNSAID = {"limits": "We found nothing on whether the limits are posted.", "volumes": "We found nothing on whether the volumes are counted or estimated.", "observed": "We found nothing on how the speeds were measured."}
UNREAD = "Whether the limits are posted should stand in the federal manual, which we could not open yet."  # the limits of HPMS: BACKLOG.md


def said(s):
    """What the agency says, as the page has it: the words of kinds(), but one kind alone needs no 100%, and none at all is a sentence."""
    out = []
    for part in filter(None, kinds(s).split("; ")):  # nothing for a source of road attributes only
        what, _, shares = part.partition(": ")
        table = next(t for t, name in WHAT.items() if name.lower() == what)
        out.append((UNREAD if table == "limits" and s["id"].startswith("us_fhwa_hpms") else UNSAID[table]) if shares == "not stated 100%" else f"{WHAT[table]}: {shares.removesuffix(' 100%')}." if shares else "")
    return " ".join(out)


def list_row(s):
    """One source as in the list on the page. Points, or records without a length, are given only where there are no km, as on the page."""
    held = {f"{name}_{unit}": h["km" if unit == "km" else "rows"] for t, name in (("limits", "speed_limits"), ("volumes", "traffic_volumes"), ("observed", "observed_speeds"), ("attributes", "road_attributes")) if (h := s["holds"].get(t))
            for unit in ("km" if h["km"] else "points",)}
    return {"id": s["id"], "publisher": s["publisher"], "title": s["title"], "place": s["where"], "country_codes": " ".join(a.replace("UK", "GB") for a in s["areas"] if len(a) == 2), **held, "kind_of_values": kinds(s), "origin": s["origin"], "our_check": check_text(s),
            "data_year": s["year"], "last_pulled": s["pulled"], "source_updated": s["updated"], "update_frequency": s["frequency"], "format": s["format"], "license": s["licence"], "license_link": s["licence_link"], "share_alike": {"true": "yes", "false": "no"}[s["share_alike"]], "osm_import": s["osm_import"],
            "terms_checked": s["terms_checked"], "credit": s["credit"], "credit_required": "yes" if s["asked"] else "no", "conditions": s["conditions"], "publisher_on_warranty": s["warranty_page"], "info_page": s["link"], "download_page": s["download"], "our_file": " ".join(f["url"] for f in s["ours"]), "entry": s["entry"]}


def download_texts(ours):
    """What the first view, the list of sources and the README say about downloads, and the README's line on the column. A table is one file, as in the README and the index of an edition: one kind of data from one source in one area."""
    if not ours:
        return "There is nothing to download yet.", "", "There is no data to download yet.", ""
    tables, size = f"{sum(map(len, ours['files'].values())):,}", megabytes([f for fs in ours["files"].values() for f in fs])
    return (f"{tables} tables, {size}",
            f'Download a source as Parquet tables: <a href="{ours["readme"]}">how to use the files</a>, <a href="{ours["index"]}">all files</a>.',
            f"{tables} tables can be downloaded, in Parquet: [how to use them]({ours["readme"]}), [list of all files]({ours["index"]}).",
            "\n| `our_file` | our converted tables, Parquet; several addresses have a space between them |")


# ---- speed limits of agencies beside those of OpenStreetMap, measured on the map. These figures enter no total. page.js writes the same rows for main roads
FIRST = 10  # rows before "Show all"


THIN = 0.01  # under this part of a region's roads compared, the agreement says little about the region: no bar, and last in the order


def three(p, digits=0):
    """Shares of all road with a limit in one or both, from agencies, and in OpenStreetMap: text and % for the bar."""
    road, both, agency, osm, *_ = p
    return [(pct(km / road, km) if not digits else f"{100 * km / road:.{digits}f}%", 100 * km / road) for km in (both + agency + osm, both + agency, both + osm)]


def apart(p):
    """Where both have a limit: the same, up to 10 km/h apart, further apart, in % of the length."""
    return p[5], p[6] - p[5], 100 - p[6]


def osm_rows(osm, places):
    """The rows of the two tables, how much has a limit and whether the two agree: the world first, then countries by the length that agencies have, then parts of countries. Those that have no page here, the provinces and states of Canada and Australia, have no link."""
    order = lambda k: (k != "world", bool(osm[k]["in"]) or k.startswith("US-"), -osm[k]["a"][1] - osm[k]["a"][2])
    have, agree = [], []  # the roles are there because the style makes a grid of each row
    for i, k in enumerate(sorted(osm, key=order)):
        p, name = osm[k]["a"], "The world" if k == "world" else places.get(k, osm[k])["name"]
        inside = "US" if k.startswith("US-") else places[osm[k]["in"]]["name"] if osm[k]["in"] else ""
        per, unit = (MILE, "miles") if k[:2] == "US" else (1, "km")
        title = f'<a href="#{k}">{e(name)}</a>' if k in places else e(name)
        head = f'{" hidden" * (i > FIRST)}><th scope="row" role="rowheader"><b>{title}{f", {e(inside)}" if inside else ""}</b></th>'
        have.append(f'<tr role="row" data-k="{k}"{head}{"".join(f'<td role="cell">{x}<i style="--x:{part:.3g}"></i></td>' for x, part in three(p, 1 if k == "world" else 0))}</tr>')
        if p[5] is None:
            agree.append(f'<tr role="row" data-k="{k}" class="thin"{head}{'<td role="cell"></td>' * 3}<td role="cell">too little for a comparison</td></tr>')
            continue
        thin, parts = p[4] < THIN * p[0], apart(p)
        rest = "<span>, under 1% of its roads</span>" if thin else f'<span class="mix">{"".join(f'<i style="--x:{x}"></i>' for x in parts)}</span>'
        agree.append(f'<tr role="row" data-k="{k}"{' class="thin"' * thin}{head}{"".join(f'<td role="cell">{x}%</td>' for x in parts)}<td role="cell">{near(p[4] / per)} {unit} compared{rest}</td></tr>')
    return "".join(have), "".join(agree)


OSM_HEADS = {name: '<thead role="rowgroup"><tr role="row">' + "".join(f'<th scope="col" role="columnheader">{x}</th>' for x in ("Region", *columns)) + "</tr></thead>" for name, columns in (("have", ("Either one", "Agencies", "Open<wbr>Street<wbr>Map")), ("agree", ("<i></i>The same", "<i></i>Up to 10 km/h apart", "<i></i>Further apart", "Length compared")))}


MENU = (("index.html#map", "Map"), ("index.html#regions", "Regions"), ("index.html#sources", "Sources"), ("use.html", "Reuse"), ("license-request.html", "For agencies"), (REPO, "GitHub"))
LANGUAGES = {"en": "English", "pt": "Português", "es": "Español", "fr": "Français"}  # of the page for agencies. A translation is a template of its own, such as pt/license-request.html; README.md says what it needs


def nav(page, root=""):
    """The menu of every page. page: the name of the page it stands on; root: what leads from there to the main folder."""
    to = lambda address: address if address == REPO else address.removeprefix("index.html") if page == "index.html" else root + (address.removeprefix("index.html") if root == "/" else address)
    return '<nav aria-label="Site">' + "".join(f'<a href="{to(a)}"{' aria-current="page"' * (a == page)}>{MARK * (a == REPO)}{name}</a>' for a, name in MENU) + "</nav>"


def on_the_map(setting, facts):
    """The records and data sets that the online map draws: those of the squares, and with single roads those of their files. No list by hand: map_files.json and coverage.json say it, which map_files.py writes from the maps themselves."""
    return {i for x in setting["lines"].values() for i in x} | {i for x in facts["by"].values() for i in x} | set(setting.get("streets", {}).get("sources", ()))


def map_credits(src, rows, cat, drawn, streets):
    """The sources of "Map credits" on credits.html, from what sources.csv is made of: one line for each entry of the page that the map draws, by country. Stops if one asks for share-alike (DECISIONS.md, 3) or is not on the page. streets: whether single roads are part of the map."""
    if bad := sorted(i for i in drawn if (lic := cat[i]["license"])["share_alike"] == "yes" or license_use.facts(i, lic["spdx"])["share_alike"] == "true"): raise SystemExit(f"share-alike sources do not go on the map: {', '.join(bad)}")
    link = lambda url, text: f'<a href="{e(url)}">{e(text)}</a>' if re.match("https?://", str(url or "")) else e(text)
    by, seen, known = {}, set(), {i for s in src for i in (s["id"], *s["records"])}  # by: {country: {(credit, line)}}
    if away := sorted(drawn - known): raise SystemExit(f"on the map, but not on the page: {', '.join(away)}")
    for s in src:
        if s["entry"] in seen or not drawn & {s["id"], *s["records"]}: continue
        seen.add(s["entry"]); own = {a[:2] for a in s["areas"]}
        by.setdefault(rows[min(own)]["name"] if len(own) == 1 else "Several countries", []).append((s["credit"].casefold(), f'<li><a href="index.html#{s["entry"]}">{e(s["credit"])}</a> ({link(s["licence_link"], s["licence"])})</li>'))
    return {"map_sources": "".join(f'<h3>{e(k)}</h3><ul>{"".join(t for _, t in sorted(x))}</ul>' for k, x in sorted(by.items(), key=lambda y: (y[0] == "Several countries", y[0]))), "map_sources_count": n(len(seen)), "map_streets": streets}


def translated(file):
    """{language: its template} of a page that can stand in several languages."""
    return {k: path for k in LANGUAGES if (path := F.HERE / (file if k == "en" else f"{k}/{file}")).exists()}


def in_languages(file, own, there):
    """What the page in the language `own` says of the others: for search engines in the head, and as links at the top. Nothing while there is only English."""
    folder = lambda k: "" if k == "en" else k + "/"
    values = {"lang": own, "folder": folder(own), "root": "" if own == "en" else "../", "alternates": "", "languages": ""}
    if len(there) == 1: return values
    head = "".join(f'\n<link rel="alternate" hreflang="{k}" href="{SITE}{folder(x)}{file}">' for k, x in (*((k, k) for k in there), ("x-default", "en")))
    return values | {"alternates": head, "languages": '\n<p class="pad languages">' + " ".join(f'<b lang="{k}">{LANGUAGES[k]}</b>' if k == own else f'<a href="{values["root"]}{folder(k)}{file}" hreflang="{k}" lang="{k}">{LANGUAGES[k]}</a>' for k in there) + "</p>"}


def ring(text, part):
    """A limit sign with a number and a ring that is closed for `part` of 100."""
    return (f'<svg class="sign c{len(text)}" viewBox="0 0 48 48" aria-hidden="true"><circle class="sf" cx="24" cy="24" r="20"/><circle class="st" cx="24" cy="24" r="20"/>'
            f'<circle class="ss" style="--p:{part:.4g}" pathLength="100" transform="rotate(-90 24 24)" cx="24" cy="24" r="20"/><text x="24" y="{31.5 if len(text) < 3 else 30.5}">{text}</text></svg>')


def pieces():
    """The drawing on how-we-count.html: one road in three pieces, each with the limit sign that such a place has on the site. Lengths in % and px, so that nothing is squeezed or shrinks on a phone."""
    out = []
    for state, number, text in (("s", "50", "agency data: counts"), ("d", "50", "looks filled in or modeled: does not count"), ("n", "", "nothing yet")):
        fill, hatch = (' fill="url(#filled-in)"', '<pattern id="filled-in" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect class="hatched" width="5" height="5"/><line class="hatch" x1="1" x2="1" y2="5"/></pattern>') if state == "d" else ("", "")  # as on the map
        road = f'{hatch}<rect class="way-{state}"{fill} y="62" width="100%" height="24"/>' + f'<line class="mid-{state}" x1="0" x2="100%" y1="74" y2="74"/>' * (state != "d")
        ring_ = '<circle class="ss" style="--p:101" cx="24" cy="24" r="17" pathLength="100"/>' if state == "s" else f'<circle class="s{state}" cx="24" cy="24" r="{19 if state == "n" else 17}"/>'
        out.append(f'<li><svg aria-hidden="true" width="100%" height="88"><line class="post-line" x1="24" x2="24" y1="44" y2="62"/><circle class="sf" cx="24" cy="24" r="17"/>{ring_}<text x="24" y="30">{number}</text>{road}</svg><span>{text}</span></li>')
    return f'<ul class="pieces" role="list">{"".join(out)}</ul>'


def reuse(entries, ours, ahead=False):
    """The counts of use.html and its guide, by the entries of the page, and its query. The page says that no source asks for more than a credit, so it is refused while the edition online still has share-alike files, as those up to 2026-12-25.0 do (DECISIONS.md, 3). ahead: built for the next edition, to look at and not to publish."""
    if alike := [s["id"] for x in entries for s in x["parts"] if s["share_alike"] == "true"]: raise SystemExit(f"share-alike, so not for the page: {', '.join(alike)}")
    ours = ours or {}
    if ours.get("alike") and not ahead: raise SystemExit(f"use.html is not for the edition {ours['edition']}, which still has share-alike files: {', '.join(ours['alike'])}. It goes online with the next edition; build.py --ahead builds it for a look")
    order = ("yes", "yes, permission on file", "needs permission", "not settled", "no")
    said = [max((s["osm_import"] for s in x["parts"]), key=order.index) for x in entries]  # of several parts the strictest
    count = {k: said.count(v) for k, v in zip(("osm_yes", "osm_given", "osm_ask", "osm_open", "osm_no"), order)}
    combined = ours.get("combined") or ""
    oslo = next((f"{hosting.BASE}/{f['path']}" for f in (ours.get("files") or {}).get("no_nvdb_fartsgrense", []) if f["area"] == "NO-03" and f["theme"] == "speed_limits"), "")  # one file for the short query of the page
    return {"all_sources": n(len(entries)), "use_sign": ring(n(len(entries)), 100), **{k: n(v) if v else "" for k, v in count.items()}, "files_index": ours.get("index", ""),
            "combined": combined, "no_combined": not combined, "short": oslo and e((F.HERE / "short.sql").read_text(encoding="utf-8").strip().replace("{{oslo}}", oslo)), "look_up": e((F.HERE / "look-up.sql").read_text(encoding="utf-8").strip().replace("{{combined}}", combined)),
            "look_up_all": e((F.HERE / "look-up-all.sql").read_text(encoding="utf-8").strip().replace("{{combined}}", combined)) if combined and {"speed_limits", "traffic", "road_attributes"} <= set(ours.get("combined_types", ())) else ""}


def main(ahead=False):
    snap, ours = F.snapshot(), F.our_files()
    line, tables, readme, column = download_texts(ours)
    ok, ids = F.included(snap)
    led, rows = F.places(snap, ids)
    us = F.states(snap, led, ids)
    general_fi = rows["FI"]["limits"]["other"]  # of its file, which the guide on how we count speaks of
    in_file = F.one_count(rows, us, led, ids, snap)
    world, kinds, src = F.world(rows), F.kinds(led), F.sources(ok)
    countries = {k: r for k, r in rows.items() if k != "PR"}  # Puerto Rico stands with the US states
    held = {k: r for k, r in countries.items() if has_any(r)}
    entry = {r: i for i, x in ok.items() for r in x["records"]}  # a record can stand under the entry of another one, as HPMS's volumes under its limits
    counts, attributes = {r["source"] for r in led}, {r["source"] for r in F.attribute_rows(ids)}
    for s in src:  # the catalogue writes UK where ISO has GB
        s["areas"] = [a.replace("GB", "UK", 1) for a in s["areas"]]
        own = {a[:2] for a in s["areas"]}
        country = rows[s["areas"][0][:2]]["name"] if len(own) == 1 and own != {"US"} else ""
        s["kept"] = [k | {"else": entry.get(k["else"])} for k in s["kept"] or ()]
        s["counted"], s["road"] = bool((counts if {"limits", "volumes"} & set(s["holds"]) else attributes) & set(s["records"])), F.on_the_road(s["records"]) if not any(k.get("rows") and not k.get("columns") for k in s["kept"]) else {}  # areas/attributes.csv measures whole tables; of a table that is here in part it does not say what that part has
        s["check"] = our_check(s, led, s["records"])
        s["where"] = s["region"] + (f", {country}" if country and country not in s["region"] + s["publisher"] else "")
    src.sort(key=lambda s: (-max(h["km"] for h in s["holds"].values()), s["publisher"], s["title"]))
    entries = [joined(x, rows) for x in F.entries(src)]
    for x in entries:
        x["age"] = age(x, datetime.date.fromisoformat(snap["made_on"]))
        for s in x["parts"]: s["entry"] = x["id"]
    titles = {s["id"]: (x["id"], x["title"]) for x in entries for s in x["parts"]}
    used = {a for s in src for a in s["areas"]}
    options = ('<option value="">Everywhere</option><optgroup label="Countries">' + "".join(f'<option value="{k}">{e(r["name"])}</option>' for k, r in sorted(rows.items(), key=lambda x: x[1]["name"]) if k in used)
               + '</optgroup><optgroup label="US states">' + "".join(f'<option value="{k}">{e(r["name"])}</option>' for k, r in sorted(us.items(), key=lambda x: x[1]["name"]) if k in used) + "</optgroup>")
    data = {k: {"name": r["name"], "road": r["road"], **{a: [r[t]["km"], pct(r[t]["share"], r[t]["km"]), r[t]["other"], int(r[t]["any"])] for a, (t, *_) in F.SHOWN.items()}} for k, r in {**rows, **us}.items()}
    day, old = datetime.date.fromisoformat(snap["made_on"]), F.only_old(led)
    osm = F.beside_osm()
    osm_have, osm_agree = osm_rows(osm, {**rows, **us})
    texts = {f"{k} {a}": [[v, r[F.ATTRIBUTES[a][0]]["other"]]] for (k, a), v in F.MORE.items() if (r := rows[k])[F.ATTRIBUTES[a][0]]["other"]}
    for k, v in F.remarks(ids, {**rows, **us}).items(): texts.setdefault(k, []).extend(v)
    most = "most" if kinds["unsaid"] > kinds["set"] else "some"  # of the speed limits: the agency does not say whether they are posted
    values = {
        "downloads": line, "our_tables": tables, "readme_downloads": readme, "readme_column": column, "about": ABOUT, "headline": HEADLINE, "title": TITLE, "preview_alt": PREVIEW_ALT.format(pct(world[F.SHOWN[F.START][0]]["share"], 1)), "logo": LOGO, "symbols": symbols(), "attribute_css": attribute_css(),
        "name": NAME, "repo": REPO, "site": SITE, "made": f"{day:%B} {day.day}, {day.year}", "sources": n(len(entries)), "data_sets": n(sum(len(x["parts"]) for x in entries)), "countries": n(sum(k in used for k in rows)),
        "world_road": f'{world["road"] / 1e6:.0f} million', "total": F.TOTAL,
        **general_rule(snap),
        "limits_mostly": f"For {most} speed limits, it does not say.", "limits_sign": f"For {most} speed limits, the agency does not say whether they are on a sign.", "pieces": pieces(), **{k: guide_at(x) for k, x in GUIDES.items()},
        "world_sign": sign("", {**world[first := F.SHOWN[F.START][0]], "any": True}, pct(world[first]["share"], 1)), "start": F.START, "key": key(), "wall": wall(countries, us), "row": row(rows), "switch": switch(), "finland": near(general_fi), "files_readme": (ours or {}).get("readme", ""), "no_files": not ours,
        "world_captions": "".join(f'<span class="{a}">of the world\'s road length has {one} here: {rough(world[t]["km"])} km, in {world[t]["countries"]} countries</span>' for a, (t, _, one) in F.SHOWN.items()),
        "shades": "".join(f'<li><i class="{c}"></i>{x}</li>' for c, x in (("land", '<span class="detailed">no roads</span>'), ("k0", "nothing yet"), *((f"k{i + 1}", x) for i, x in enumerate(CLASS_NAMES)), ("ko", '<span>only <span class="simple">points, </span>filled-in or modeled</span>'))),
        "osm_have": osm_have, "osm_agree": osm_agree, **{f"osm_head_{k}": x for k, x in OSM_HEADS.items()}, "osm_world_have": osm_have.partition("</tr>")[0] + "</tr>", "osm_world_agree": osm_agree.partition("</tr>")[0] + "</tr>", "osm_count": n(len(osm) - 1),
        "map_switch": map_switch(), "tiles": map_files.setting()["tiles"], "geocoder": hosting.GEOCODER, "streets": f' data-streets="{s["at"]}"' if (s := map_files.setting().get("streets")) else "",
        "combined_list": f' data-combined="{e(x)}"' if (x := (ours or {}).get("combined")) else "", "options": options, "kind_options": "".join(f'<option value="{LETTER[t]}">{name}</option>' for t, name in KIND_OPTIONS.items()), "license_options": "".join(f'<option value="{k}">{x}</option>' for k, x in FAMILIES.items()),
        "says_options": "".join(f'<option value="{k}">{x}</option>' for k, (x, _) in SAID.items()),
        "age_options": "".join(f'<option value="{k}">{x}</option>' for k, x in AGES.items()), "example": e(F.example()), "old_africa": n(k) if (k := sum(rows[c]["volumes"]["km"] > 0 for c in old)) else "", "items": "".join(source_item(x, titles) for x in entries),
        "cc_by": n(sum(bool(re.fullmatch(r"(CC BY|Creative Commons Attribution) 4\.0( International)?", x["parts"][0]["licence"])) for x in entries)), "known": n(round(len(F.provenance.catalogue(F.REPO)), -2)),
        "data": json.dumps({"attributes": {a: {"name": name, "open": one, "world": [world[t]["km"], pct(world[t]["share"], world[t]["km"]), world[t]["other"], 1]} for a, (t, name, one) in F.SHOWN.items()}, "road": world["road"], "places": data, "osm": {k: [r["a"], r["m"]] for k, r in osm.items()}, "yellow": {k: YELLOW_SAYS for k in sorted(YELLOW & data.keys())}, "plates": sorted(PLATES & data.keys()), "none": F.without_total(data), "cities": F.cities(data), "remarks": texts, "from": {f"{k} v": x for k, x in old.items()}, "own": in_file}, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")}
    values |= reuse(entries, ours, ahead) | {"copy_script": (F.HERE / "copy.js").read_text(encoding="utf-8")}
    fill = lambda m: values[m[1]]
    setting = map_files.setting(); values |= map_credits(src, rows, F.provenance.catalogue(F.REPO), on_the_map(setting, json.loads(F.COVERAGE_JSON.read_text(encoding="utf-8"))), "streets" in setting)

    def filled(template, own):  # {{#x}} ... {{/x}} stays only where x is something
        text = template.read_text(encoding="utf-8")
        while (short := re.sub(r"\{\{#(\w+)\}\}((?:(?!\{\{#).)*?)\{\{/\1\}\}", lambda m: m[2] if values[m[1]] else "", text, flags=re.S)) != text: text = short
        return re.sub(r"\{\{(\w+)\}\}", lambda m: own[m[1]] if m[1] in own else fill(m), text)

    def written(template, name, own):
        text = filled(template, own).replace("</body>", COUNTER + "\n</body>")
        (OUT / name).parent.mkdir(exist_ok=True)
        (OUT / name).write_text(text, encoding="utf-8")
        return text
    OUT.mkdir(exist_ok=True)
    written(F.HERE / "404.html", "404.html", {"nav": nav("404.html", "/")})
    for name in ("about.html", "credits.html", "use.html", "how-we-count.html"): written(F.HERE / name, name, {"nav": nav(name)})
    asked = translated("license-request.html")
    for k, template in asked.items():
        own = in_languages("license-request.html", k, asked)
        written(template, own["folder"] + "license-request.html", own | {"nav": nav("license-request.html", own["root"])})
    page = written(F.HERE / "page.html", "index.html", {"nav": nav("index.html")})
    for name in ("README", "COLUMNS"):
        (F.HERE / f"repo/{name}.md").write_text(re.sub(r"\{\{(\w+)\}\}", lambda m: values[m[1]], (F.HERE / f"repo/{name}.template.md").read_text(encoding="utf-8")), encoding="utf-8")
    for name in GUIDES.values():  # the values are made for HTML, and these files are plain text
        (F.HERE / f"repo/guides/{name}.md").write_text(re.sub(r"\n{3,}", "\n\n", html.unescape(filled(F.HERE / f"repo/guides/{name}.template.md", {}))), encoding="utf-8")
    (OUT / "CNAME").write_text(hosting.SITE.removeprefix("https://") + "\n", encoding="utf-8")  # GitHub Pages reads the name of the site from it
    (OUT / "outlines.js").write_text("window.OUTLINES = " + (F.HERE / "shapes-overture.json").read_text(encoding="utf-8").strip() + ";\n", encoding="utf-8")
    with open(OUT / "sources.csv", "w", newline="", encoding="utf-8-sig") as f:  # the mark at the start makes Excel read it as UTF-8
        w = csv.DictWriter(f, LIST + (("our_file",) if ours else ()) + LAST, restval="", extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        w.writerows(map(list_row, src))
    (F.HERE / "repo/datasets.json").write_text(registry.text([(s, list_row(s)) for s in src], (ours or {}).get("alike", ())), encoding="utf-8")
    print(f"{OUT / 'index.html'}: {len(page.encode()) // 1024} KB, {len(entries)} sources with {len(src)} data sets, {sum(k in used for k in rows)} countries, downloads {'on' if ours else 'off'}")


if __name__ == "__main__":
    main("--ahead" in sys.argv)
