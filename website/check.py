"""Checks website/public/ against the repo and looks for private text. Exit code 1 if something is wrong.

uv run python website/check.py

The figures are worked out here a second time, from the km of the map, own_length.yaml and the CSV files, without one_count() of figures.py. It stops if the page and the map differ in a place that is not on that list.
The lengths of the agencies' files must also agree with areas/coverage.py: what the page has and what it leaves out must add up to the totals of COVERAGE.md.
Which of our data sets are one entry on the page is worked out a second time too, from sources.csv and the pipelines."""
import collections, csv, html, itertools, json, pathlib, re, sys

import yaml

HERE = pathlib.Path(__file__).resolve().parent
REPO, PUBLIC = HERE.parent, HERE / "public"
sys.path[:0] = [str(REPO), str(REPO / "areas")]
import coverage  # noqa: E402
from rst import disclaimers, general_limits, hosting, old_editions, provenance  # noqa: E402

import figures, private_text, release  # noqa: E402  figures only for what differs from the catalogue and the rule for addresses

page, ask, credits, use, counting, about = ((PUBLIC / f).read_text(encoding="utf-8") for f in ("index.html", "license-request.html", "credits.html", "use.html", "how-we-count.html", "about.html"))
# the long texts, which the pages lead to: Markdown in the public repo
GUIDES = {"use.html": "REUSE", "license-request.html": "FOR-AGENCIES", "how-we-count.html": "HOW-WE-COUNT"}
guide = {g: (HERE / f"repo/guides/{g}.md").read_text(encoding="utf-8") for g in GUIDES.values()}
bad, done = [], collections.Counter()


def same(what, shown, expected):
    done["numbers"] += 1
    if shown != expected:
        bad.append(f"{what}: the page has {shown!r}, the repo {expected!r}")


def rows(path):
    with open(REPO / path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


text = lambda s: html.unescape(re.sub(r"<[^>]+>", "", s)).strip()
plain = lambda s: re.sub(r"\s+", " ", re.sub(r"(?m)^(?:#+|-) |\*\*", "", re.sub(r"\[([^][]*)\]\([^)\s]*\)", r"\1", re.sub(r"```\w*\n", "", s)))).strip()  # the words of a guide, without its Markdown
main_words = lambda s: html.unescape(re.sub(r"\s+([,.:;)])", r"\1", re.sub(r"\s+", " ", text(re.sub(r'<svg.*?</svg>|<pre class="sql".*?</pre>', "", s[s.index("<main"):s.index("</main>")], flags=re.S))))).replace("( ", "(")
num = lambda s: int(s.replace(",", "") or 0)
pct = lambda km, total: "" if not km else "under 1%" if min(km, total) / total < 0.01 else f"{100 * min(km, total) / total:.0f}%"
rough = lambda km: f"{km / 1e6:.1f} million" if km >= 1e6 else f"{round(km, -3):,.0f}"

from snapshot import LIST, went_on as changed_since  # noqa: E402  only the name of the edition's list, and what changed
# which sources may be on the page
snap = json.loads((HERE / "snapshot.json").read_text())
cat = {r["id"]: r for p in sorted(REPO.glob("sources/*.yaml")) for r in yaml.safe_load(p.read_text()) or []}
taken_back = coverage.access_blocked()
on = {i: e for i, e in snap["sources"].items() if e["passes"] and i not in taken_back and not e.get("later") and e["replaced"] != "whole" and any(t["rows"] for t in e["tables"].values())}
ids = {r for e in on.values() for r in e["records"]}
with open(LIST, newline="", encoding="utf-8-sig") as f:
    if gone := sorted(r["source"] for r in csv.DictReader(f) if r["take"] == "yes" and r["group"] != "share-alike" and r["source"] not in on): bad.append(f"the edition has them and the page does not list them: {', '.join(gone)}")
    f.seek(0)
    if kept := sorted(set(on) - {r["source"] for r in csv.DictReader(f) if r["take"] == "yes"}): bad.append(f"the page lists them and the edition does not hand them out: {', '.join(kept)}; run website/snapshot.py --handed-out")
for i in ids:
    if problems := provenance.licence_problems(cat[i]):  # the catalogue as it is now, not as it was when the snapshot was made
        bad.append(f"{i} is on the page but may not be: {problems[0]}")
# the license decisions, worked out apart from licenses.py: a no counts always, an open one that is not live only if the rule is on. A decision that came after the snapshot shows here
import licenses  # noqa: E402  only its switch
said_of = {r["license"]: r for r in rows("website/licenses.csv")}
spdx = {i: {cat[r]["license"].get("spdx") or "" for r in e["records"]} for i, e in on.items()}
with open(LIST, newline="", encoding="utf-8-sig") as f:
    given = {s for r in csv.DictReader(f) if r["take"] == "yes" and r["group"] != "share-alike" for s in spdx.get(r["source"], ())}
for i, names in spdx.items():
    for s in names:
        if s and not s.startswith("LicenseRef-"): continue
        line = said_of.get(s, {"decided": "open", "live": ""})
        if line["decided"] == "no": bad.append(f"{i} is on the page, but licenses.csv says no to {s}; run website/snapshot.py")
        elif licenses.RULE and line["decided"] == "open" and not line["live"] and s not in given: bad.append(f"{i} is on the page, but nobody has decided on {s}; run website/snapshot.py")
if snap.get("license_rule", False) != licenses.RULE: bad.append("RULE in licenses.py was switched after the snapshot; run website/snapshot.py")
went_on = changed_since(snap["commit"].split("+")[0], on)
if went_on: print(f"note: sources/ or pipelines/ changed since the snapshot for {', '.join(went_on)}; run website/snapshot.py again")

# countries: km from areas/coverage.csv, as it was when the snapshot was made
REAL, ledger = ("set", "inferred", "mixed", "official"), coverage.as_switched(rows("website/coverage.csv"))  # that of the edition
blocked = coverage.access_blocked(); ledger = [r for r in ledger if r["source"] not in blocked]  # waits for an answer or was withdrawn: in no share, though it may still be on the page
sums = collections.Counter()
for r in ledger:
    if r["source"] in ids and r["basis"] == "measured":
        sums[r["country"], r["theme"], r["class"] in REAL] += int(r["km"] or 0)
        sums[r["area"], r["theme"], r["class"] in REAL, "area"] += int(r["km"] or 0)
seen = {(r["country"], r["theme"]) for r in ledger if r["source"] in ids}
rule = snap.get("general_rule") or {"switch": "off", "km": 0}  # LIVE in rst/general_limits.py: limits that may be only a state's general rule
if rule["switch"] != general_limits.LIVE: bad.append("LIVE in rst/general_limits.py was switched after the snapshot; run website/snapshot.py")
if ("general rule for that kind of road" in guide["HOW-WE-COUNT"]) != general_limits.live(): bad.append("the sentence on the states' general rule does not fit LIVE in rst/general_limits.py")
elif general_limits.sentence(rough(rule["km"]), general_limits.ON_MAP) not in guide["HOW-WE-COUNT"]: bad.append("the sentence on the states' general rule has another figure than the snapshot")
# surface, lanes and width: from areas/attributes.csv of the same edition. A width that is only a class, tracks and ramps do not count and are not "filled in" either; where the map gives the km, a class is among what does not count
LETTERS = {"l": "limits", "v": "volumes", "s": "surface", "n": "lanes", "w": "width"}
measured = [r for r in rows("website/attributes.csv") if r["source"] in ids and r["class"] != "ramp"]
if odd := {r["class"] for r in measured} - {*REAL, "default", "class", "track"}: bad.append(f"website/attributes.csv has classes that this check does not know: {odd}")
if odd := {r["theme"] for r in measured} - {"surface", "lanes", "width"}: bad.append(f"website/attributes.csv has themes that this check does not know: {odd}")
attr = collections.Counter()
for r in measured:
    sort = {"default": "filled", "class": "class", "track": "track"}.get(r["class"], "real")
    for k in {r["country"], r["area"]}: attr[k, r["theme"], sort] += int(r["km"])
    attr["world", r["theme"], sort] += int(r["km"])
has_row = {(k, r["theme"]) for r in measured for k in (r["country"], r["area"])}
# the road total: Overture's roads as the map measures them, for whoever is in the list of countries or has a page; all others on the map are named as places without one
on_map = json.loads((PUBLIC / "coverage/coverage.json").read_text(encoding="utf-8"))
listed_totals = {r["country"]: r for r in rows("areas/road_totals.csv")}
there = json.loads(re.search(r'<script id="figures"[^>]*>(.*?)</script>', page, re.S)[1])
data = there["places"]
totals = {c: {"name": listed_totals[c]["name"] if c in listed_totals else on_map["places"][c]["name"], "km": on_map["km"].get(c, {}).get("a") or int(listed_totals[c]["km"])} for c in data if not c.startswith("US-")}
same("countries and territories: all of the list, and ten that only the map has", [sorted(set(listed_totals) - set(totals)), len(set(totals) - set(listed_totals))], [[], 10])
same("km of road that do not come from the map", sum(t["km"] for c, t in totals.items() if not on_map["km"].get(c, {}).get("a")) < 300, True)
if gone := sorted(k for k, x in on_map["km"].items() if k not in data and k != "world" and any(x.get(a, 0) > 100 for a in ("la", "va", "sa", "na", "lm", "vm")) and k not in there["none"]): bad.append(f"the map has data there, and the page does not know the place: {gone}")


# what the agencies' files hold: {(place, letter): [km that count, km that do not, whether there is anything]}. The states' limits and volumes are those of HPMS by state and of the rows for that state
in_file = {(k, a): [attr[k, LETTERS[a], "real"], attr[k, LETTERS[a], "filled"], (k, LETTERS[a]) in has_row] for k in data for a in "snw"}
for c in totals:
    for a, th in (("l", "limits"), ("v", "volumes")): in_file[c, a] = [sums[c, th, True], sums[c, th, False], (c, th) in seen]
for k, h in snap["us_states"].items():
    for a, th, x, y in (("l", "limits", "limits_real", "limits_default"), ("v", "volumes", "volumes", "volumes_grouped")):
        km, other_ = h[x] + sums[k, th, True, "area"], h[y] + sums[k, th, False, "area"]; in_file[k, a] = [km, other_, bool(km or other_)]
for a, th in (("l", "limits"), ("v", "volumes")):  # the states together against the country's figure, which comes from the publisher's own sums
    for i, what, most_ in ((0, "", 0.002), (1, ", not counted", 0.02)):
        its = sum(in_file[k, a][i] for k in snap["us_states"])
        if abs(its - in_file["US", a][i]) > most_ * in_file["US", a][i]: bad.append(f"US {th}{what}: in the files the states add up to {its:,}, the country has {in_file['US', a][i]:,}")
for a in "snw":  # each road has one state, so here nothing may be left over
    for i in (0, 1): same(f"US {LETTERS[a]}: the states together, {('real', 'filled')[i]}", sum(in_file[k, a][i] for k in snap["us_states"]), in_file["US", a][i])
road = {"US-" + r["state"]: (r["name"], on_map["km"]["PR" if r["state"] == "PR" else "US-" + r["state"]]["a"]) for r in rows("handback/us-local-states.csv")}
for a in snap["us_states"]: same(f"{a} name and roads", [data[a]["name"], data[a]["road"]], list(road[a]))
for c, t in totals.items(): same(f"{c} name and roads", [data[c]["name"], data[c]["road"]], [t["name"] if t["name"].replace("-", " ") not in (data[c]["name"], data[c]["name"] + " Islands") else data[c]["name"], t["km"]])

# one count: every figure on the page is the map's, but for the places where more than half of the length comes from the sources of own_length.yaml and the map finds less than 90% of it. Those have the length in the file, and the page says why
listed_own = yaml.safe_load((HERE / "own_length.yaml").read_text(encoding="utf-8"))
reason = {r: g["reason"] for g in listed_own for i in g["sources"] for r in (i, *(snap["sources"].get(i, {}).get("records") or ()))}
if twice := [i for i, k in collections.Counter(i for g in listed_own for i in g["sources"]).items() if k > 1]: bad.append(f"own_length.yaml has them twice: {twice}")
theirs_ = collections.defaultdict(collections.Counter)
for r in [*(r for r in ledger if r["source"] in ids and r["basis"] == "measured"), *measured]:
    if r["source"] in reason and r["class"] not in ("class", "track"):
        for k in {r["country"], r["area"]}: theirs_[k, r["theme"], r["class"] in REAL][reason[r["source"]]] += int(r["km"] or 0)
across = {(k, r["theme"]) for i, there_ in figures.ALSO_IN.items() if i in on for r in measured if r["source"] in (i, *on[i]["records"]) for k in there_}
own, less, more_ = {}, [], []
for k in data:
    at, road_, kinds_ = on_map["km"].get("PR" if k == "US-PR" else k, {}), data[k]["road"], {}
    for a, th in LETTERS.items():
        (km, other_, any_), real, filled = in_file[k, a], at.get(f"{a}a", 0), at.get(f"{a}x", 0)
        part = theirs_[k, th, bool(km)]
        if sum(part.values()) > (km or other_) / 2 and (real if km else real + filled) < 0.9 * min(km or other_, road_):
            own[f"{k} {a}"] = part.most_common(1)[0][0]
            if km + other_ > 1.02 * road_: bad.append(f"{data[k]['name']} {th}: {km:,} km that count and {other_:,} that do not are more than its roads, and the page does not say why")
        elif (k, th) in across: km, other_, any_ = real, filled, bool(real or filled)
        else:
            if not km and real > max(300, 0.01 * road_): bad.append(f"{data[k]['name']} {th}: the map counts {real:,} km ({real / road_:.0%}), and no source has any that count there")  # a few km are roads across the border, in Luxembourg 267 of its 7,000
            if km > 100 and real < 0.01 * km: bad.append(f"{data[k]['name']} {th}: {km:,} km in the files and {real:,} on the map; does a source belong in own_length.yaml?")
            elif min(km, road_) - real > max(1000, min(km, road_) / 2): less.append(f"{k} {a} {min(km, road_):,} in the files, {real:,} on the map")
            if real - km > max(5000, km / 4) and other_ - filled > (real - km) / 2: more_.append(f"{k} {a} {km:,} and {other_:,} not counted in the files, {real:,} and {filled:,} on the map")
            km, other_ = (real, filled) if km else (0, real + filled if other_ or a in "snw" and attr[k, th, "class"] else 0)
        kinds_[a] = [km, pct(km, road_), other_, int(any_)]; same(f"{k} {th}", data[k][a], kinds_[a])
    # any data: the map counts each road once. Where a kind has the length of the file, the larger of the two
    most_ = max(min(x[0], road_) for x in kinds_.values()); found = at.get("ua", 0) if any(x[0] for x in kinds_.values()) else 0
    if most_ > found and (a := next(a for a, x in kinds_.items() if min(x[0], road_) == most_)): own[f"{k} u"] = own.get(f"{k} {a}")
    same(f"{k} any data", data[k]["u"], [max(most_, found), pct(max(most_, found), road_), at.get("ux", 0) if found and found >= most_ else 0 if most_ else max(x[2] for x in kinds_.values()), int(any(x[3] for x in kinds_.values()))])
same("places that have the length of the file, and why", there["own"], own)
if less: print("note: the map finds less than half of the length in the files. Either the files have roads that the total leaves out, or a source belongs in own_length.yaml:", "; ".join(less))
if more_: print("note: the map counts far more than areas/, which has them as filled in or general. Either one line of ours stands for two of the map, as on divided roads, or a rule in coverage_map/attributes.py differs:", "; ".join(more_))
for a in (*LETTERS, "u"):  # the states lie beside each other, so they are the country, as long as all have the same count
    if (mixed := sorted(k for k in own if k.startswith("US") and k.endswith(a))): print(f"note: {', '.join(mixed)}: not the map's count, so the states need not add up to the country")
    elif abs(sum(data[k][a][0] for k in road if k != "US-PR") - data["US"][a][0]) > 0.01 * data["US"][a][0]: bad.append(f"US {a}: the states do not add up to the country")
if (gap_ := abs(sum(data[a]["road"] for a in road if a in data and a != "US-PR") / data["US"]["road"] - 1)) > 0.005: bad.append(f"the roads of the states and of the country differ by {gap_:.1%}")
bad += [f"{data[k]['name']}: any data is less than its {LETTERS[a]}" for k in data for a in LETTERS if data[k]["u"][0] < min(data[k][a][0], data[k]["road"])]

# agencies beside OpenStreetMap: from the file of the map, never mixed with our own totals. build.py writes the rows for all roads, page.js those for main roads from the same figures
file_osm = json.loads((HERE / "osm_comparison.json").read_text(encoding="utf-8"))
osm = file_osm["places"]
if not .4 <= osm["US"]["all"]["compared_km"] / osm["world"]["all"]["compared_km"] < .5: bad.append("the front page says that almost half of the km compared with OpenStreetMap lie in the United States, and that is not so any more")
if osm["world"]["all"]["same_pct"] != 85: bad.append("HOW-WE-COUNT.md has the 85% of an older comparison; its 1,499 places have to be looked at again")
seven = lambda r: [r["roads_km"], r["both_km"], r["only_agency_km"], r["only_osm_km"], r.get("compared_km"), r.get("same_pct"), r.get("within_10_pct")]
same("km beside OpenStreetMap", there["osm"], {k: [seven(p["all"]), seven(p["main"])] for k, p in osm.items()})
for k, p in osm.items():
    for r in (p["all"], p["main"]):
        if abs(r["both_km"] + r["only_osm_km"] + r["only_agency_km"] + r["neither_km"] - r["roads_km"]) > 0.02 * r["roads_km"]: bad.append(f"beside OpenStreetMap, {k}: the parts are not the whole")
        if (r.get("same_pct") is None) != ((r.get("compared_km") or 0) < 100): bad.append(f"beside OpenStreetMap, {k}: agreement is given under 100 km compared, or not above")
        if r.get("same_pct") is not None and not r["same_pct"] <= r["within_10_pct"] <= 100: bad.append(f"beside OpenStreetMap, {k}: agreement that cannot be")
    if k in data and not data[k]["l"][0]: bad.append(f"beside OpenStreetMap: {data[k]['name']} has no limits that count, but would add some")
    if k in data and f"{k} l" not in own and abs((gap_ := (p["all"]["both_km"] + p["all"]["only_agency_km"]) / p["all"]["roads_km"] - data[k]["l"][0] / data[k]["road"])) > 0.01: bad.append(f"beside OpenStreetMap: {data[k]['name']} has {gap_:+.1%} of its roads with an agency's limit more than its own figure says")
if gone := sorted(k for k in data if data[k]["l"][0] and k not in osm and f"{k} l" not in own):   # limits without lines cannot be laid beside anything
    bad.append(f"beside OpenStreetMap: no figures for {gone}")
section, strip = (re.search(x, page, re.S)[1] for x in (r'<section class="view" id="openstreetmap">(.*?)</section>', r'<div class="versus">(.*?)</section>'))
miles = lambda k, km: (km / 1.609344, "miles") if k[:2] == "US" else (km, "km")
short = lambda x: f"{x / 1e6:.1f} million" if x >= 1e6 else f"{int(x / (step := 1 if x < 1000 else 100 if x < 10_000 else 1000) + 0.5) * step:,}"
tables = dict(re.findall(r'<div class="osm" id="osm-(have|agree)">(.*?)</table>', section, re.S))
got, order, slim = {}, {}, set()
for t, table in tables.items():
    for k, how, tr in re.findall(r'<tr role="row" data-k="([^"]+)"([^>]*)>(.*?)</tr>', table, re.S):
        got[t, k] = [text(x) for x in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", tr, re.S)] + [float(x) for x in re.findall(r"--x:([\d.e+-]+)", tr)]; order.setdefault(t, []).append(k)
        if "thin" in how: slim.add(k)
same("places beside OpenStreetMap", sorted(got), sorted((t, k) for t in ("have", "agree") for k in osm))
for k, p in osm.items():
    r = p["all"]; road_, a_, b_, o_ = r["roads_km"], r["only_agency_km"], r["both_km"], r["only_osm_km"]
    say_ = lambda km: f"{100 * km / road_:.1f}%" if k == "world" else pct(km, road_)
    size, unit = miles(k, r.get("compared_km") or 0)
    inside = "US" if k.startswith("US-") else data[p["in"]]["name"] if p.get("in") else ""
    name_ = ("The world" if k == "world" else data[k]["name"] if k in data else p["name"]) + (f", {inside}" if inside else "")
    sums_ = (a_ + b_ + o_, a_ + b_, b_ + o_)
    same(f"beside OpenStreetMap, {k}", got["have", k], [name_, *map(say_, sums_), *(float(f"{100 * x / road_:.3g}") for x in sums_)])
    few = r.get("same_pct") is None or 100 * r["compared_km"] < road_
    three_ = [] if r.get("same_pct") is None else [r["same_pct"], r["within_10_pct"] - r["same_pct"], 100 - r["within_10_pct"]]
    same(f"agreement with OpenStreetMap, {k}", got["agree", k], [name_, *(f"{x}%" for x in three_), f"{short(size)} {unit} compared" + ", under 1% of its roads" * few, *([] if few else three_)] if three_ else [name_, "", "", "", "too little for a comparison"])
    if few != (k in slim): bad.append(f"beside OpenStreetMap, {k}: little compared, and it does not show, or the other way round")
same("the comparison on the first view: the world's rows of the full one, and the way there", [re.findall(r'<tr role="row" data-k="[^"]*".*?</tr>', strip, re.S), re.findall(r'href="([^"]*)"', strip)], [[re.search(r'<tr role="row" data-k="world".*?</tr>', tables[t], re.S)[0] for t in ("have", "agree")], ["#openstreetmap"]])
same("both tables on OpenStreetMap have the same order", order["have"], order["agree"])
in_order = [k for k in order["have"] if not k.startswith("US-") and not osm[k].get("in")]
same("beside OpenStreetMap: the world first, then by what agencies have", in_order, ["world", *sorted((k for k in in_order if k != "world"), key=lambda k: -(osm[k]["all"]["both_km"] + osm[k]["all"]["only_agency_km"]))])
w = osm["world"]["all"]
words_osm = re.sub(r"\s+", " ", text(section))
for phrase in ("How many roads have a known speed limit?", "Where both have a speed limit, do they agree?", f"Show all {len(osm) - 1}"):
    if phrase not in words_osm: bad.append(f"not in the section on OpenStreetMap: {phrase}")
if w["both_km"] + w["only_osm_km"] <= w["both_km"] + w["only_agency_km"]: bad.append("the section says that OpenStreetMap reaches more roads in all")
prose = [re.sub(r"\s+", " ", text(x)) for x in re.findall(r"<p[ >].*?</p>", section + strip, re.S)]
if (longest := max(len(x.split()) for x in prose)) > 70: bad.append(f"a text on OpenStreetMap has {longest} words, more than 70")
if re.search(r"\d", " ".join(prose)): bad.append("the text on OpenStreetMap has a number that nothing checks")
besides = re.findall(r"const besideOsm.*?\n  };", (PUBLIC / "page.js").read_text(encoding="utf-8"), re.S) or [""]
# the page starts with any data, so each of the three places says at once that this is about one attribute
for name, part in (("the front page", strip), ("the comparison by region", section), ("the page of a region", besides[0])):
    if not re.search(r"<h[12][^>]*>Speed limits compared with OpenStreetMap</h[12]>\s*<p[^>]*>Only speed limits are compared so far\.</p>", part) or part is not besides[0] and not all(q in part for q in ("have a known speed limit?", "both have a speed limit,")):
        bad.append(f"{name} does not say that the comparison with OpenStreetMap is about speed limits only")
if "We compare only speed limits so far" not in guide["HOW-WE-COUNT"] or "With OpenStreetMap we compare only speed limits so far" not in counting: bad.append("how-we-count.html or its guide does not say that only speed limits are compared")
bad += [f"no {word!r} about OpenStreetMap" for word in ("error", "wrong", "mistake", "better", "missing", "import", "posted") if word in (" ".join(prose) + besides[0]).lower()]

# what the page says beside a figure: each sentence needs the km that it speaks of, and each such km needs its sentence
expected = collections.defaultdict(list)
for k in data:
    if attr[k, "width", "class"]: expected[f"{k} w"].append(("A class is a range", 0))
    for a in "snw":
        if attr[k, LETTERS[a], "track"]: expected[f"{k} {a}"].append(("only for tracks and minor roads", 0))
    expected[f"{k} n"] += [("only where it is one", 0)] if any(r["theme"] == "lanes" and r["area"] in ("AU-NSW", "AU-ACT") and r["class"] in REAL and k in (r["country"], r["area"]) for r in measured) else []
    for a in LETTERS:
        if data[k][a][0] > data[k]["road"]: expected[f"{k} {a}"].append(("Shares stop at 100%", 0))
expected = {k: v for k, v in expected.items() if v}
same("figures with a remark", sorted(there["remarks"]), sorted(expected))
for k, v in expected.items():
    said_ = there["remarks"].get(k, [])
    if len(said_) != len(v) or any(not any(what in s and km == n and bool(n) == ("{" in s) for s, n in said_) for what, km in v): bad.append(f"the remarks on {k} are {said_}, the figures want {v}")
old = {c for c, _ in seen if (v := [r for r in ledger if r["country"] == c and r["theme"] == "volumes" and r["source"] in ids]) and all("_wb_aicd_" in r["source"] for r in v)}
same("places whose volumes all come from the World Bank's old file", sorted(there["from"]), sorted(f"{c} v" for c in old))
for c in old:  # each with the year in its own note
    note = next(r["note"] for r in ledger if r["country"] == c and "_wb_aicd_" in r["source"])
    if ((m := re.search(r"traffic of ([^;]*)", note)) or True) and (m[1] if m else "does not say from which year") not in there["from"][f"{c} v"]: bad.append(f"{c}: {there['from'][c + ' v']!r} does not fit {note!r}")
if re.findall(r"In (\S+) African countries, all traffic volumes come from one World Bank file", page) != ([str(n_)] if (n_ := sum(sums[c, "volumes", True] > 0 for c in old)) else []): bad.append("the note on Africa under the regions with most missing is wrong")
for i, e in on.items():  # else the place says that it has nothing, and lists the source below
    if any(e["tables"].get(t, {}).get("km") for t in ("speed_limits", "speed_limit_areas", "traffic")) and not {r["source"] for r in ledger} & set(e["records"]):
        if not ("These roads are in none of the shares." in next((x for x in re.findall(r'<li id="[^"]*" data-p=.*?</details></li>', page, re.S) if f'id="{i}"' in x), "")):  # a few roads beside a newer source: the entry says that they do not count
            bad.append(f"{i} is on the page, but areas/coverage.csv has no row for it, so its place does not count it")

def near(x):  # as `len` in page.js: whole numbers under 1,000, hundreds under 10,000, then thousands
    step = 1 if x < 1000 else 100 if x < 10_000 else 1000
    return f"{x / 1e6:.1f} million" if x >= 1e6 else f"{int(x / step + 0.5) * step:,}"


# the order "Most missing first" is made by page.js from the figures compared above; here only that it has its places and that the old view is gone
same("lists of the order by what is missing", [len(re.findall(x, page)) for x in ('<div class="missing" id="missing" hidden>', '<section id="missing-states">', '<select id="order"><option value="">By continent</option><option value="missing">Most missing first</option>', 'id="gaps"')], [1, 1, 1, 0])
site = {f: (PUBLIC / f).read_text(encoding="utf-8") for f in ("index.html", "license-request.html", "credits.html", "use.html", "how-we-count.html", "about.html", "404.html")}
bad += [f"{f}: a link to the old list of gaps" for f, t in site.items() if "#gaps" in t]
for f, start in (("index.html", ""), ("license-request.html", "index.html"), ("credits.html", "index.html"), ("use.html", "index.html"), ("how-we-count.html", "index.html"), ("about.html", "index.html"), ("404.html", "/")):
    menu_ = re.search(r'<nav aria-label="Site">(.*?)</nav>', site[f])[1]
    top = re.findall(r'<a href="([^"]*)"[^>]*>([^<]*)</a>', re.sub(r"<svg.*?</svg>", "", menu_))
    same(f"{f}: GitHub's mark stands before its name and nowhere else, and is not read out", [menu_.count("<svg"), bool(re.search(r'<a href="https://github\.com/[^"]*"><svg viewBox="0 0 16 16" aria-hidden="true"><path d="[^"]+"/></svg>GitHub</a>', menu_))], [1, True])
    same(f"{f}: navigation", top, [*((f"{start}#{x.lower()}", x) for x in ("Map", "Regions", "Sources")), ("/" * (start == "/") + "use.html", "Reuse"), ("/" * (start == "/") + "license-request.html", "For agencies"), ("https://github.com/brad-richardson/road-commons", "GitHub")])
    same(f"{f}: the logo leads home", re.findall(r'<a class="name" href="([^"]*)"', site[f]), [start or "#"])
    same(f"{f}: marked in the menu", re.findall(r'<a href="([^"]*)" aria-current="page">', site[f]), [f] if f in ("use.html", "license-request.html") else [])
layers = json.loads((PUBLIC / "coverage/coverage.json").read_text(encoding="utf-8"))["shown"]
switches = re.findall(r'<fieldset class="switch needs-js"(?: id="(\w+)")?>(.*?)</fieldset>', page, re.S)
same("the choices of an attribute: on the front page what the map has, above the regions what has figures by region", [(i, re.findall(r'value="(\w)"', x)) for i, x in switches], [("layer", [a for a in ("u", *LETTERS, "t") if a in layers]), ("", ["u", *LETTERS])])
# the views of index.html and what stands on the front page, in this order; a fold hides a list and no explanation
same("the views", re.findall(r'<section class="view(?: on)?" id="(\w+)"', page), ["home", "regions", "openstreetmap", "place", "sources"])
front = page[page.index('id="home"'):page.index('id="regions"')]
same("the front page: its parts, and no fold", [re.findall(r'<(?:h1|figure class="post"|div class="row"|div id="map"|div class="versus")', front), "<details" in front], [["<h1", '<figure class="post"', '<div class="row"', '<div id="map"', '<div class="versus"'], False])
same("the front page: its links", re.findall(r'<a [^>]*href="([^"#]*#?[a-z-]*)"', re.sub(r'<a href="#[A-Z].*?</a>', "", front, flags=re.S)), ["use.html#get", "#regions", "#regions", "how-we-count.html", "#openstreetmap"])
lines_ = re.compile(r"\d+ with fewer km(?:, \d+ with minimal or no coverage)?|\d+ regions? with minimal or no coverage|All \d+ regions have minimal or no coverage|United States, by state|Search and filter|More filters|Details|Credit line and details|For all states(?:, and for \d+ of them)?|Known problems.*|Download by area \(\d+\)|Download \(\d+ tables\)")
folds = collections.Counter(x for t in site.values() for x in (text(y) for y in re.findall(r"<summary[^>]*>(.*?)</summary>", t, re.S)) if not lines_.fullmatch(x))
if folds := {k: v for k, v in folds.items() if not re.fullmatch(r"All \d+ sources, by country", k)}: bad.append(f"folds that are no list: {folds}")  # the last one is on credits.html

# signs: which drawing, and how much of the ring is filled
row_ = re.findall(r'<a href="#([A-Z-]+)"(?: class="[^"]*")? title="([^"]*)"[^>]*><svg class="sign[^"]*"([^>]*)><use href="#(\w+(?:-\w)?)"/><text[^>]*>([^<]*)</text></svg></a>', front)
same("the row of signs on the front page", [k for k, *_ in row_], list(figures.ROW))
for a in "ul":  # the range at a glance, for what the page starts with and for speed limits
    kind = lambda k: "blank" if not data[k][a][3] else "full" if data[k][a][0] >= 0.9 * data[k]["road"] else "part" if data[k][a][0] else "no share"
    for few in (figures.ROW, *figures.ROW_NARROW):
        kinds_ = collections.Counter(map(kind, few))
        if not (kinds_["full"] and kinds_["part"] >= 2 and kinds_["blank"] >= (2 if few == figures.ROW else 1) and kind(few[-1]) == "blank" and {"FI", "SE", "IS"} & set(few) and {"US", "CA"} & set(few)): bad.append(f"the row of signs {few} does not show the range for {a}: {dict(kinds_)}")
for k, title, style, drawing, letters in row_:
    km, share, other, any_ = data[k]["u"]
    ring = float(m[1]) if (m := re.search(r"--p:([\d.]+)", style)) else None
    same(f"sign of {k}", [drawing.partition("-")[2], ring, letters], ["" if km else "d" if any_ else "n", float(f"{max(100 * min(km / data[k]['road'], 1), 3):.4g}") if km else None, k.replace("US-", "").replace("UK", "GB")])
    if html.unescape(title) != data[k]["name"] + f": {share or ('no share known' if any_ else 'nothing yet')}" + (". Yellow because limit signs are yellow there." if "--ground:var(--yellow)" in style and not drawing.endswith("-n") else ""):
        bad.append(f"title of the sign of {k}: {title}")
# the regions: of each continent those with the most km of road with data stand open, highest share first; the others are behind one fold, those under 1% as names by why they have no bar. The US states have a fold of their own
lands, listed_ = re.search(r'<div class="lands">(.*?)<div class="missing"', page, re.S)[1], []
part_, rows_ = lambda k: min(data[k]["u"][0] / data[k]["road"], 1), lambda x: re.findall(r'<li><a href="#([A-Z-]+)"><span>([^<]*)</span><i class="bar" style="--x:([\d.]+)"></i><b>([^<]*)</b></a></li>', x)
why_ = {"Under 1% of road length": lambda d: d[0], "Only points, filled-in or modeled values": lambda d: not d[0] and d[3], "No agency data here yet": lambda d: not d[3]}
for name, inner in re.findall(r"<section><h2>(.*?)</h2>(.*?)</section>", lands, re.S):
    open_ = [k for k, *_ in rows_(inner.partition("<details")[0])]
    for which, line_, fold_ in re.findall(r'<details class="([\w-]+)"><summary>(.*?)</summary>(.*?)</details>', inner, re.S):
        more_, few_ = [k for k, *_ in rows_(fold_)], [k for _, u in re.findall(r"<h3>(.*?)</h3><ul[^>]*>(.*?)</ul>", fold_, re.S) for k in re.findall(r'href="#([A-Z-]+)"', u)]
        for text_, u in re.findall(r"<h3>(.*?)</h3><ul[^>]*>(.*?)</ul>", fold_, re.S):
            if odd := [k for k in re.findall(r'href="#([A-Z-]+)"', u) if part_(k) >= 0.01 or not why_[text_](data[k]["u"])]: bad.append(f"{name}: not under {text_!r}: {odd}")
        if which == "rest":
            few_line = f"{len(few_)}{'' if more_ else ' region' + 's' * (len(few_) != 1)} with minimal or no coverage"
            same(f"{name}: the line of the fold", line_, f"All {len(few_)} regions have minimal or no coverage" if not open_ else ", ".join([f"{len(more_)} with fewer km"] * bool(more_) + [few_line] * bool(few_)))
            if more_ and min(data[k]["u"][0] for k in open_) < max(data[k]["u"][0] for k in more_): bad.append(f"{name}: a region in the fold has more km than one that stands open")
        same(f"{name}, {which}: the states apart", {k.startswith("US-") for k in more_ + few_}, {which == "by-state"})
        listed_ += few_
    for its_ in [inner.partition("<details")[0], *re.findall(r"<details.*?</details>", inner, re.S)]:
        same(f"{name}: by share", [k for k, *_ in rows_(its_)], sorted((k for k, *_ in rows_(its_)), key=lambda k: -part_(k)))
    for k, n_, x_, says_ in rows_(inner):
        same(f"row of {k}", [html.unescape(n_), x_, says_, part_(k) >= 0.01], [data[k]["name"], f"{100 * part_(k):.1f}", data[k]["u"][1], True])
    listed_ += [k for k, *_ in rows_(inner)]
same("each region stands there once", sorted(listed_), sorted(k for k in data if k != "PR"))
same("places with a yellow sign, and what is said of them", there["yellow"], dict.fromkeys(("FI", "IS", "SE"), "Yellow because limit signs are yellow there."))
if '--ground' in lands or "<svg" in lands: bad.append("a sign among the regions: their rows are plain")
outlines = json.loads((PUBLIC / "outlines.js").read_text(encoding="utf-8").removeprefix("window.OUTLINES = ").rstrip().rstrip(";"))
if missing := [k for k, d in data.items() if any(d[a][3] for a in LETTERS) and k not in {**outlines["countries"], **outlines["states"]}]:
    print("note: has data but is not on the map, only in the lists:", ", ".join(data[k]["name"] for k in missing))

# the figures in the text
world = sum(t["km"] for t in totals.values())
flat = re.sub(r"\s+", " ", text(re.sub(r"<(script|style).*?</\1>", "", page, flags=re.S)))
total = {th: sum(v for k, v in sums.items() if len(k) == 3 and k[1] == th and k[2]) for th in ("limits", "volumes")}
other = {th: sum(v for k, v in sums.items() if len(k) == 3 and k[1] == th and not k[2]) for th in ("limits", "volumes")}
total |= {LETTERS[a]: attr["world", LETTERS[a], "real"] for a in "snw"}
other |= {LETTERS[a]: attr["world", LETTERS[a], "filled"] for a in "snw"}
capped = {th: sum(min(data[c][a][0], t["km"]) for c, t in totals.items()) for a, th in (*LETTERS.items(), ("u", "any data"))}
set_km = sum(int(r["km"] or 0) for r in ledger if r["source"] in ids and r["theme"] == "limits" and r["class"] == "set" and r["basis"] == "measured")
countries = len({c for c, _ in seen} | {r["country"] for r in measured} | {k for k, _ in across if any(data[k][a][3] for a in LETTERS)})
for a, th in (*LETTERS.items(), ("u", "any data")):  # the world, for the large sign and page.js: the countries together
    same(f"world, {th}", there["attributes"][a]["world"], [capped[th], f"{100 * capped[th] / world:.0f}%", sum(data[c][a][2] for c in totals), 1])
world_any = capped["any data"]
same("world, roads", there["road"], world)
same("the large sign", list(re.search(r'<div class="big">.*?--p:([\d.]+)".*?>([^<]*)</text>', page, re.S).groups()), [f"{100 * world_any / world:.4g}", f"{100 * world_any / world:.0f}%"])
same("what the page starts with", re.findall(r'<html lang="en" data-show="(\w)">|value="(\w)" checked', page), [("u", ""), ("", "u" if "u" in layers else layers[0]), ("", "u")])
for f, t in site.items():  # OpenStreetMap is open data too, so the page does not say that a road without agency data has none. Names of licenses and publishers are in the list of sources
    own = re.sub(r'<ol class="list" id="list">.*?</ol>|<script id="figures".*?</script>', "", t, flags=re.S) if f == "index.html" else t
    if f != "404.html" and (m := re.search(r"[^.>]*\b(?:no|has|have|with|without) open (?:data|road|speed|traffic|surface|lane)[^.<]*", own)): bad.append(f"{f} speaks of open data where it means agency data: {m[0].strip()[:120]}")
OPEN = {"u": "agency data", "l": "speed limits from agencies", "v": "traffic volumes from agencies", "s": "surface data from agencies", "n": "lane counts from agencies", "w": "road widths from agencies"}
same("what there is, in words", {a: x["open"] for a, x in there["attributes"].items()}, OPEN)
for f, t in guide.items():
    if m := re.search(r"[^.>]*\b(?:no|has|have|with|without) open (?:data|road|speed|traffic|surface|lane)[^.<]*", t): bad.append(f"{f}.md speaks of open data where it means agency data: {m[0].strip()[:120]}")
TOTAL = "the roads in Overture Maps, from motorways down to residential streets, without driveways and tracks"
flat_how, short_how = plain(guide["HOW-WE-COUNT"]), main_words(counting)
general_fi = [r for r in ledger if r["country"] == "FI" and r["theme"] == "limits" and r["source"] in ids and r["class"] not in REAL and r["class"] != "mixed"]
if not general_fi or not all("state roads with the general limit" in r["note"] for r in general_fi): bad.append("HOW-WE-COUNT.md: the example of Finland does not fit areas/coverage.csv")
for phrase in (f"Every share is out of the same roads: {world / 1e6:.0f} million km worldwide, {TOTAL}. Both sides of a divided road count.",
               "For most speed limits, it does not say." if total["limits"] > 2 * set_km else "For some speed limits, it does not say.", f"In Finland’s file, for example, {near(sum(int(r['km']) for r in general_fi))} km of state roads have only the general limit",
               "The figures are what the map finds.", "a point every 50 meters", "within 25 meters, or 40 on motorways", "Where most of the length comes from data that the map cannot match, such as a table without lines, we use the length in the agency’s file and say so.", "We list and count only what you can download here.", f"We know of about {round(len(cat), -2):,} data sets worldwide. Most are not listed", "Figures of "):
    done["phrases"] += 1
    if phrase not in flat_how: bad.append(f"not in HOW-WE-COUNT.md: {phrase}")
for phrase in (f"Every share is out of the same {world / 1e6:.0f} million km: the roads in Overture Maps, from motorways to residential streets.", "Values that look filled in by type of road, or come from a model, do not count.",
               f"For {'most' if total['limits'] > 2 * set_km else 'some'} speed limits, the agency does not say whether they are on a sign.", "Gray does not mean that there is no data. We list and count only what you can download here.", "Figures of "):
    done["phrases"] += 1
    if phrase not in short_how: bad.append(f"not on how-we-count.html: {phrase}")
same("the three pieces of road on how-we-count.html", re.findall(r"</svg><span>([^<]*)</span>", counting), ["agency data: counts", "looks filled in or modeled: does not count", "nothing yet"])
same("the day of the figures, on how-we-count.html and in its guide", re.findall(r"Figures of ([^.]*)\.", short_how), re.findall(r"Figures of ([^.]*)\.", flat_how))
if (long_ := len(flat_how.split())) > 385: bad.append(f"HOW-WE-COUNT.md has {long_} words; it is meant to have about 300")
# the pages are short (the owner, December 2026: "the site is for advertising the project more than anything"); what needs more words goes to the guides. Without the queries
for f, most_ in (("use.html", 200), ("license-request.html", 230), ("how-we-count.html", 170), ("about.html", 300)):
    if (long_ := len(main_words(site[f]).split())) > most_: bad.append(f"{f} has {long_} words, more than {most_}; the long text is for the guides in repo/guides")
for phrase in ("Road data anyone can reuse", *(f"of the world's road length has {OPEN[a]} here: {rough(capped[th])} km, in {sum(1 for c in totals if data[c][a][0])} countries" for a, th in (*LETTERS.items(), ("u", "any data")))):
    done["phrases"] += 1
    if phrase not in flat:
        bad.append(f"not on the page: {phrase}")
if (len(cat) - len(ids)) * 2 <= len(cat):
    bad.append("the page says that most known data sets are not listed")

# against COVERAGE.md: shown + open but not on the page = its totals
led, _ = figures.ledger()
report, moved = (REPO / "COVERAGE.md").read_text(), sum((((real := lambda x: collections.Counter(tuple(r.values()) for r in rows(x) if r["class"] in REAL))(a) - real(b)).total() for a, b in (("areas/coverage.csv", "website/coverage.csv"), ("website/coverage.csv", "areas/coverage.csv"))))
if moved: print(f"note: areas/coverage.csv went on since the snapshot ({moved} rows differ), so the totals of COVERAGE.md are not compared")
line = [x.strip(" *") for x in re.search(r"\| \*\*World\*\*.*", report)[0].split("|")]
for th, col in (("limits", 3), ("volumes", 7)):
    away = sum(int(r["km"] or 0) for r in led if r["state"] == "open" and r["class"] in REAL and r["theme"] == th and r["basis"] == "measured" and r["source"] not in ids)
    if moved: continue
    same(f"{th}: shown {total[th]:,} + open but left out {away:,}", total[th] + away, num(line[col].split(" +")[0]))
    print(f"{th}: {total[th]:,} km shown + {away:,} km open but left out = {line[col].split(' +')[0]} km in COVERAGE.md")

# the list of sources: each row of sources.csv, one for each of our data sets, and the entry on the page that it belongs to, against the catalogue and the snapshot
items = {re.match(r'<li id="([^"]*)"', x)[1]: x for x in re.findall(r'<li id="[^"]*" data-p=.*?</details></li>', page, re.S)}
with open(PUBLIC / "sources.csv", newline="", encoding="utf-8-sig") as f:
    listed = list(csv.DictReader(f))
row_of = {r["id"]: r for r in listed}


def addresses(x):
    """Every address in a part of a pipeline, down to the layer that is asked, without the rest of the question."""
    if isinstance(x, dict): return {u for k, v in x.items() if k != "by_hand" for u in addresses(v)}
    if isinstance(x, list): return {u for v in x for u in addresses(v)}
    out = set()
    for u in re.findall(r"(?:https?|file)://[^\"\s]+", str(x)):
        head, _, question = u.partition("?")
        out.add((head, *sorted(q.lower() for q in re.split("&", question) if re.match(r"(?i)(typenames?|layers?)=", q))))
    return out


# one entry: the same agency, license and credit line, and the same file, or the same info page with values up to the same year
root = {i: i for i in row_of}
def top(i):
    while root[i] != i: i = root[i]
    return i
reads = {i: addresses({k: c.get(k) for k in ("fetch", "areas")}) for i in row_of for c in [provenance.config(REPO / "pipelines" / f"{i}.yaml")]}
for (i, a), (j, b) in itertools.combinations(row_of.items(), 2):
    if all(a[k] == b[k] for k in ("publisher", "license", "license_link", "credit", "credit_required")) and (reads[i] & reads[j] or a["info_page"] == b["info_page"] and a["data_year"][-4:] == b["data_year"][-4:]): root[top(j)] = top(i)
families = collections.defaultdict(set)
for i in row_of: families[top(i)].add(i)
same("data sets that are one entry", sorted(map(sorted, families.values())), sorted(sorted(g) for g in ({i for i, r in row_of.items() if r["entry"] == x} for x in {r["entry"] for r in listed})))
same("entries of the page and of sources.csv", sorted(items), sorted({r["entry"] for r in listed}))
KIND = {"speed_limits": "Speed limits", "traffic_volumes": "Traffic volumes", "observed_speeds": "Observed speeds", "road_attributes": "Road attributes"}
FREQUENCY = ("continuous", "daily", "weekly", "monthly", "several times a year", "quarterly", "on request", "yearly", "every two years", "every four years", "every five years", "one-off", "ended", "unknown")
VALUES = {"speed limits": {"posted", "general rule", "estimated", "not stated"}, "traffic volumes": {"counted", "estimated", "not stated"}, "observed speeds": {"not stated"}}
ours = figures.our_files()
WHOLE = yaml.safe_load((REPO / "rst/release_papers.yaml").read_text(encoding="utf-8"))["whole"]
answered = json.loads((HERE / "downloads.json").read_text())
no_note = lambda s: re.sub(r" \((credit )?not required\)$", "", s)
spoken = lambda d: re.sub(r"^(\d+)-(\d+)(?:-(\d+))?$", lambda m: "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()[int(m[2]) - 1] + (f" {int(m[3])}," if m[3] else "") + f" {m[1]}", d)
same("ids in sources.csv", sorted(r["id"] for r in listed), sorted(on))
done["entries"], done["data sets"] = len(items), len(listed)
from_ = len({c for r in listed for c in r["country_codes"].replace(";", " ").split()})  # every country with a source, also those where the map counts no km (Benin, China)
if f"{len(items)} sources with {len(listed)} data sets from {from_} countries and territories, longest first" not in flat: bad.append("the number of sources above the list is wrong")
title_of = lambda i: text(re.search("</h3><p>(.*?)</p>", items[row_of[i]["entry"]])[1])  # of the entry that a data set stands in
USE, GIVEN = (yaml.safe_load((REPO / "rst" / f).read_text(encoding="utf-8")) for f in ("license_use.yaml", "osm_permissions.yaml"))
osm_word = lambda rec: "yes, permission on file" if rec["id"] in GIVEN and USE[rec["license"]["spdx"]]["osm_import"] in ("needs permission", "not settled") else USE[rec["license"]["spdx"]]["osm_import"]
SUM_IS_RIGHT = {  # sources whose km of road attributes are far more than those of any one attribute, though each stretch has one row (looked at on 2026-12-24; in the edition's index `km` and `km_once` agree)
    **dict.fromkeys(("de_bw_basis_dlm", "de_rp_basis_dlm", "de_sl_basis_dlm", "de_mv_basis_dlm"), "one row for each line; the farm tracks have only a surface, the roads lanes and a width"),
    "mx_inegi_rnc_2026": "one row for each line; streets have only lanes, unpaved roads only a surface",
    "de_he_strassen_fahrstreifen": "one attribute, and the figure of the regions leaves the ramps out, and the roads that another source has for lanes", "uk_nh_pams_network_lanes": "one attribute, and the figure of the regions leaves the slip roads out",
    "it_suedtirol_verkehrsnetz": "one attribute, and the figure of the regions leaves the paths for walking and cycling out", "us_fhwa_hpms_2024_attributes": "one row for each section, and many have only some of the attributes",
    "be_ngi_top10vector_roads": "one row for each line, and the figure of the regions leaves out the roads that are closed to general traffic",
    "us_ma_massdot_road_inventory_2025_attributes": "one row for each section; some have only a part of the attributes"}
glances = {}  # what the parts of an entry should show together
for r in listed:
    i, held = r["id"], {}
    if i not in on or r["entry"] not in items: continue
    x = items[r["entry"]]
    e, rec = on[i], provenance.records_of(provenance.config(REPO / "pipelines" / f"{i}.yaml"), cat)[0]
    for t, v in e["tables"].items():
        if v["rows"]:
            k = {"traffic": "Traffic volumes", "observed_speeds": "Observed speeds", "road_attributes": "Road attributes"}.get(t, "Speed limits")
            km_ = figures.EACH_ONCE[i][1] if t == "road_attributes" and i in figures.EACH_ONCE else v["km"]
            held[k] = [held.get(k, [0, 0])[0] + km_, held.get(k, [0, 0])[1] + v["rows"]]
    held = sorted(f"{k} " + (f"{a:,} km" if a else f"{b:,} points or records") for k, (a, b) in held.items())
    lic, date = rec["license"], r["source_updated"]
    required = lic["attribution_required"] != "no"
    want = {"publisher": rec["publisher"], "title": rec["name"], "info_page": str(rec["landing_url"]), "license": str(lic["name"]), "license_link": figures.LICENCE_LINK.get(i, str(lic["url"])), "credit": no_note(lic["attribution"]),
            "credit_required": "yes" if required else "no", "conditions": provenance.american(lic.get("other_conditions") or ""), "publisher_on_warranty": disclaimers.page_of(REPO, i) or "", "last_pulled": e["fetched_on"], "terms_checked": str(lic["read_on"]),
            "share_alike": {"yes": "yes", "no": "no"}[lic["share_alike"]], "osm_import": osm_word(rec)}
    for k, v in want.items():
        same(f"sources.csv, {i}, {k}", r[k], v)
    same(f"sources.csv, {i}, lengths", sorted(f"{name} " + (f"{int(r[k + '_km']):,} km" if r[k + "_km"] else f"{int(r[k + '_points']):,} points or records") for k, name in KIND.items() if r[k + "_km"] or r[k + "_points"]), held)
    # a date is one that the catalogue's text or the service gave, and never later than the day we fetched
    if date and (not re.fullmatch(r"\d{4}-\d\d(-\d\d)?", date) or date > r["last_pulled"] or date not in (str(rec.get("updated")) if rec.get("updated") else e["modified"]) and figures.UPDATED.get(i) != date):
        bad.append(f"sources.csv, {i}: source_updated {date!r} is not the publisher's")
    if r["update_frequency"] not in FREQUENCY or (rec.get("cadence") is None) and r["update_frequency"] != "unknown":
        bad.append(f"sources.csv, {i}: update_frequency {r['update_frequency']!r}")
    for part in filter(None, r["kind_of_values"].split("; ")):
        theme, _, shares = part.partition(": ")
        shares = dict(re.fullmatch(r"([a-z ]+?) (under 1|\d+)%", s).groups() for s in shares.split(", "))
        whole = sum(0.5 if s == "under 1" else int(s) for s in shares.values())
        if not set(shares) <= VALUES[theme] or not 98 <= whole <= 101.5:
            bad.append(f"sources.csv, {i}: kind_of_values {part!r}")
    if url := r["download_page"]:
        if not answered.get(i, {}).get("answers") or answered[i]["url"] != url or url == r["info_page"] or re.search(figures.SECRET + r"|\s", url, re.I):
            bad.append(f"sources.csv, {i}: download_page was not tested, did not answer, or may not be shown: {url}")
    mine = ours["files"].get(i, []) if ours else []
    same(f"sources.csv, {i}, our_file", r.get("our_file"), " ".join(f["url"] for f in mine) if ours else None)
    # what our own check says stands apart from what the agency says, at a glance only where something does not count, and fits the classes in areas/coverage.csv
    doubt, ours_says = {}, r["our_check"]
    shown = dict(re.findall(r'<span><small>([^<]*)</small> [^<]*<small class="odd">([^<]*)</small></span>', x.split('<details class="more">', 1)[0]))
    many = len({t for t in ("speed_limits", "traffic") if t in e["tables"] and e["tables"][t]["rows"]}) > 1
    for th, name, table in (("limits", "Speed limits", "speed_limits"), ("volumes", "Traffic volumes", "traffic")):
        real = {row["class"] in REAL for row in led if row["source"] in e["records"] and row["state"] == "open" and row["theme"] == th}
        text_of = (ours_says.partition(f"{name}: ")[2] if many else ours_says).split(" Traffic volumes: ")[0]
        if False in real:
            head = "part not counted: " if True in real else "not counted: "
            doubt[name] = shown.get(name, "nothing said")
            if not re.fullmatch(head + r"[a-z][a-z ]+", doubt[name]) or not text_of.startswith("Counted in part." if True in real else "Not counted as covered."):
                bad.append(f"{i}, {name}: our check does not fit areas/coverage.csv: {doubt[name]!r}, {text_of!r}")
        elif True in real and (name in shown or not text_of.startswith(("Counted as covered.", "It has no lengths"))):
            bad.append(f"{i}, {name}: all of it counts, but the page says {shown.get(name)!r}, {text_of!r}")
        filled = e["tests"].get(table, {}).get("filled", 0) / (sum(e["kinds"].get(table, {}).values()) or 1)
        if th == "limits" and filled >= 0.01 and f"{min(100 * filled, 99) if filled < 0.9995 else 100:.0f}% of the length" not in text_of:
            bad.append(f"{i}: {filled:.0%} of the length looks filled in, and our check does not say so: {text_of!r}")
    if "pipelines/readings/" in (REPO / "pipelines" / f"{i}.yaml").read_text(encoding="utf-8"):  # we read the numbers, so nothing stands as the agency's word
        same(f"sources.csv, {i}: whose numbers they are", [r["kind_of_values"], "We read the numbers" in r["origin"]], ["", True])
    else: same(f"sources.csv, {i}, origin", r["origin"], (rec.get("origin_of_values") or {}).get("page", ""))
    if "looks" in r["kind_of_values"]: bad.append(f"{i}: our finding stands as the agency's word: {r['kind_of_values']}")
    papers = ours.get("papers", {}).get(i, "") if ours else ""
    texts, told, inside = (ours or {}).get("faults", {}).get(i), "In the notes on our table (JSON)" if papers else "", []
    # what is known to be wrong or unclear: a link to the notes, or their text where it differs from state to state, folded and word for word that of rst/release_papers.yaml
    if texts:
        whole, places_ = WHOLE[i], {f["area"]: f["place"] for f in mine}
        states_ = sorted((places_[a], a) for a in whole["areas"] if a in places_)
        same(f"{i}: known problems by state", sorted(a for a in texts if a), sorted(a for _, a in states_))
        named = lambda t: re.sub(r"`(\w+)`", lambda m: title_of(m[1]) if m[1] in on else m[1], re.sub(r" `(\w+)`", lambda m: "" if m[1] in cat and m[1] not in on else m[0], t))  # a source that is not on the page has no name there
        if ours.get("type_column") != "type":  # until a release of schema 3.0 is online, the notes beside its tables have the older name of this flag
            whole = json.loads(json.dumps(whole, ensure_ascii=False).replace("aadt_combination_trucks_not_believed", "aadt_combination_not_believed"))
        told = f"For all states{f', and for {len(states_)} of them' if states_ else ''}" + named(whole["known_faults"]) + "".join(f"{name}: {named(whole['areas'][a])}" for name, a in states_)
        inside, papers = [f"#{row_of[y]['entry']}" for t in (whole["known_faults"], *(whole["areas"][a] for _, a in states_)) for y in re.findall(r"`(\w+)`", t) if y in on], ""
        if ours["edition"] in hosting.BEFORE["editions"]: bad.append(f"{i}: the page shows the known problems, but the files of {ours['edition']} have older notes")
    areas_ = {y.replace("GB", "UK", 1) for a in ("FR-974" if x == "RE" else x for x in e["areas"]) for y in (a.partition("-")[0], a)} | set(figures.ALSO_IN.get(i, ()))
    on_road = {th: [y for y in measured if y["source"] in e["records"] and y["theme"] == th] for th in ("surface", "lanes", "width")}
    if any(k.get("rows") and not k.get("columns") for k in e.get("kept", [])): on_road = {}  # the rows measure the whole table, and the page has a part of it
    unsaid = {"speed limits": "Whether the limits are posted should stand in the federal manual, which we could not open yet." if i.startswith("us_fhwa_hpms") else "We found nothing on whether the limits are posted.", "traffic volumes": "We found nothing on whether the volumes are counted or estimated.", "observed speeds": "We found nothing on how the speeds were measured."}
    glances[i] = {
        "held": held, "doubt": doubt, "areas": areas_, "road": {th: ys for th, ys in on_road.items() if ys}, "papers": papers, "inside": inside, "told": told, "files": mine, "kept": e.get("kept", []), "values": bool(e.get("years")) or i in figures.YEAR,
        "counts": any(y["source"] in e["records"] for y in (ledger if {"speed_limits", "speed_limit_areas", "traffic"} & set(e["tables"]) else measured)), "names": list(dict.fromkeys({"traffic": "Traffic volumes", "observed_speeds": "Observed speeds", "road_attributes": "Road attributes"}.get(t, "Speed limits") for t, v in e["tables"].items() if v["rows"])),
        "says": {k for part in r["kind_of_values"].split("; ") for k, rx in (("c", "posted|counted"), ("e", "estimated|general rule"), ("u", "not stated")) if part and e["kinds"] and any(t != "speed_limit_areas" or len(e["kinds"]) == 1 for t in e["kinds"])
                 and any(sum(v for n, v in by.items() if re.fullmatch(rx, n)) >= 0.1 * sum(by.values()) for t, by in e["kinds"].items() if t != "speed_limit_areas" or len(e["kinds"]) == 1)},
        "said": " ".join(unsaid[p[0]] if p[2] == "not stated 100%" else f"{p[0].capitalize()}: {p[2].removesuffix(' 100%')}." for p in (y.partition(": ") for y in r["kind_of_values"].split("; ")) if p[2])}

# each entry on the page, with all of its parts: some at a glance, the rest when it is opened. What differs between the parts stands behind the name of the part
links = lambda s: [html.unescape(u) for u in re.findall(r'href="([^"]*)"', s)]
begun = set()  # titles that are the beginning of the names of all parts, so the publishers' words too
for head, x in items.items():
    ids_ = [i for i in re.findall(r'^<li id="([^"]*)"|<span id="([^"]*)"></span>', x) for i in i if i]
    ids_ = [i for i in ids_ if i in glances]
    same(f"page, {head}: the addresses of all its parts", sorted(ids_), sorted(i for i, r in row_of.items() if r["entry"] == head))
    if not ids_ or ids_[0] != head: continue
    glance, opened = x.split('<details class="more">', 1)
    part = lambda name: re.search(rf'<p class="{name}">(.*?)</p>', glance, re.S)[1]
    ps, first, title = [glances[i] for i in ids_], row_of[head], title_of(head)
    label = {i: " and ".join(filter(None, [", ".join(y if not n else y.lower() for n, y in enumerate(g["names"][:-1])), g["names"][-1].lower() if len(g["names"]) > 1 else g["names"][-1]])) for i, g in zip(ids_, ps)}

    def by_part(value, show=lambda v: v):
        vs = {i: value(i) for i in ids_}
        return show(vs[head]) if len(set(vs.values())) == 1 else "".join(f"{label[i]}: {show(v)}" for i, v in vs.items() if v)
    if not all(row_of[i]["title"].startswith(title) for i in ids_) and title != "; ".join(row_of[i]["title"] for i in ids_) or len(ids_) == 1 and title != first["title"]: bad.append(f"page, {head}: the title {title!r} is not that of its parts")
    if all(row_of[i]["title"].startswith(title) for i in ids_): begun.add(title)
    all_areas = set().union(*(g["areas"] for g in ps))
    per, unit = (1.609344, "miles") if {a[:2] for a in all_areas} == {"US"} else (1, "km")
    if per != 1:  # American sources in miles
        for g in ps: g["held"] = [re.sub(r"([\d,]+) km$", lambda m: f"{num(m[1]) / per:,.0f} miles", h).replace(" 1 miles", " 1 mile") for h in g["held"]]
    # for the filters
    kinds_ = collections.defaultdict(set)
    for i, g in zip(ids_, ps):
        for k in g["names"]: kinds_[{"Speed limits": "l", "Traffic volumes": "v", "Observed speeds": "o", "Road attributes": "r"}[k]] |= g["areas"]
        for th, ys in g["road"].items(): kinds_[{"surface": "s", "lanes": "n", "width": "w"}[th]] |= {a for y in ys for a in (y["country"], y["area"])} & g["areas"]
    year = re.search(r"Data from</small> ([^<]*)</span>", glance)[1].replace("year unknown", "")
    of_values = {row_of[i]["data_year"] for i, g in zip(ids_, ps) if g["values"]} or {row_of[i]["data_year"] for i in ids_ if row_of[i]["data_year"]} or {""}
    if year not in of_values or year[-4:] != max(y[-4:] for y in of_values): bad.append(f"page, {head}: data from {year!r}, its parts have {of_values}")
    marks = dict(re.findall(r' data-(\w+)="([^"]*)"', x[:x.index(">")]))
    same(f"page, {head}, for the filters", [sorted(marks["p"].split()), set(marks["h"].split()), {a: set(v.split()) for a, v in json.loads(html.unescape(marks.get("apart", "{}"))).items()}, marks["s"], marks["y"]],
         [sorted(all_areas), set(kinds_), {a: v for a, v in kinds_.items() if v != all_areas}, " ".join(sorted(set().union(*(g["says"] for g in ps)))), "none" if not year else "old" if int(year[-4:]) < int(snap["made_on"][:4]) - 10 else "new"])
    # at a glance
    want_held = []
    for g in ps:
        have = ", ".join(th.replace("width", "road width") for th, ys in g["road"].items() if any(y["class"] in REAL and num(re.match(r"([\d,]+) km with a value", y["note"])[1]) for y in ys))
        want_held += [h + "".join(f" | {o}" for k, o in g["doubt"].items() if h.startswith(k)) + (f" || {have}" if have and h.startswith("Road attributes") else "") for h in g["held"]] + ([f"Also has {have}"] if have and "Road attributes" not in g["names"] else [])
    same(f"page, {head}, at a glance", [text(re.search("<h3>(.*?)</h3>", glance)[1]), text(part("lic")), re.sub(r"\s+", " ", text(part("pulled")).replace("\xa0", " ")), sorted(text(h.replace('<small class="odd">', " | ").replace('<small class="which">', " || ")) for h in re.findall(r"<span>(<small>.*?)</span>", part("held")))],
         [first["publisher"], "License " + first["license"], f"Data from {year or 'year unknown'} Last downloaded " + spoken(max(row_of[i]["last_pulled"] for i in ids_)), sorted(want_held)])
    # the links
    mine, get = [f for g in ps for f in g["files"]], glance[glance.index('<div class="get">'):]
    our_links, rest = [u for u in links(get) if u.startswith(hosting.BASE + "/")], [u for u in links(get) if not u.startswith(hosting.BASE + "/")]
    same(f"page, {head}, our tables", [sorted(our_links), 'class="many"' in get], [sorted(f["url"] for f in mine), len(mine) > 1])
    if len({f["place"] for f in mine}) > 1:  # each link has the name of its area, not a code
        lines = re.findall(r'<li data-a="([^"]*)">(.*?)</li>', get) if len(mine) > 6 else [("", y) for y in re.findall(r"<a .*?</a>", get)]
        bad += [f"page, {head}: no name at {f['url']}" for f in mine if not any(f'href="{html.escape(f["url"])}"' in y and text(y).startswith(f["place"]) and a in ("", f["area"]) for a, y in lines) or re.fullmatch(r"[A-Z]{2}-\w+", f["place"])]
    kinds_of = {f["theme"] for f in mine}
    if len(kinds_of) > 1:  # and that of its kind of data
        bad += [f"page, {head}: the link to {f['url']} does not say what it has" for f in mine if not re.search(rf'<a href="{re.escape(html.escape(f["url"]))}"[^>]*>[^<]*{f["theme"].replace("_", " ").replace("traffic", "traffic volumes")}</a>', get)]
    # what the entry shows and none of its downloads has: the entry says so, and leads to the publisher
    themes_, columns_ = {f["theme"] for f in mine}, {c for i in ids_ for c in (ours or {}).get("attributes", {}).get(i, [])}
    gone = [name for name, th in (("speed limits", {"speed_limits", "speed_limit_areas"}), ("traffic volumes", {"traffic"}), ("observed speeds", {"observed_speeds"}), ("road attributes", {"road_attributes"})) if any(name.capitalize() in g["names"] for g in ps) and not themes_ & th]
    for th, name in (("surface", "surface"), ("lanes", "number of lanes"), ("width", "road width")):
        its = {c for c in columns_ if c == "surface" or c.startswith("lane_count") or c in ("road_width_m", "paved_width_m", "carriageway_width_m", "width_unspecified_m")}
        if any(y["class"] in (*REAL, "default") and not (g["files"] and "from `extra` of" in y["note"]) for g in ps for y in g["road"].get(th, [])) and not any({"s": "surface", "l": "lanes"}.get(c[0], "width") == th for c in its): gone.append(name)
    told_ = re.findall(r'<p class="gone">(.*?)</p>', get, re.S)
    if not mine: gone = []
    if len(told_) != bool(gone) or gone and (not text(told_[0]).lower().startswith(" and ".join(filter(None, (", ".join(gone[:-1]), gone[-1]))) + ": not in our download") or not links(told_[0])): bad.append(f"page, {head}: our downloads do not have {gone}, and the entry says {[text(y) for y in told_]}")
    rest = [u for u in rest if u not in links("".join(told_))] + [u for u in links("".join(told_))[:1] if u in links(re.sub(r'<p class="gone">.*?</p>', "", get, flags=re.S))]
    same(f"page, {head}, links", [sorted(rest), links(part("lic"))], [sorted({row_of[i][k] for i in ids_ for k in ("download_page", "info_page") if row_of[i][k].startswith("http")}), [u for u in [first["license_link"]] if u.startswith("http")]])
    # the rest
    facts = {text(k): text(v) for k, v in re.findall(r"<dt>(.*?)</dt><dd>(.*?)</dd>", opened, re.S)}
    it_has = facts.pop("It has", "")
    for i, g in zip(ids_, ps):
        columns = {w for c in (ours or {}).get("attributes", {}).get(i, []) if (w := figures.COLUMNS[c])}
        for th, ys in g["road"].items():
            km = collections.Counter()
            for y in ys: km["" if y["class"] in REAL else {"default": " filled in by a rule", "class": " given only as a class", "track": " only on tracks and minor roads"}[y["class"]]] += int(y["km"]) if th == "width" and i in figures.WIDTH_TWICE else num(re.match(r"([\d,]+) km with a value", y["note"])[1])
            name = {"surface": "Surface", "lanes": "Lanes", "width": "Road width"}[th]
            if not (line_ := re.search(rf"{name}: (.*?)\.(?: |$)", it_has)): bad.append(f"page, {head}: no word on {th} in 'It has'"); continue
            wanted = [f"{near(v / per)} {unit}{what}".replace("1 miles", "1 mile" if near(v / per) == "1" else "1 miles") for what, v in km.items() if v]
            if any(w not in line_[1] for w in wanted) or ("not counted" in line_[1]) != any(what and v for what, v in km.items()): bad.append(f"page, {head}: 'It has' says {line_[0]!r}, the rows {wanted}")
            columns -= {"surface": {"surface"}, "lanes": {"number of lanes"}, "width": {"road width", "paved width", "road width with shoulders", "road width of a kind that is not said"}}[th]
        if gone := [w for w in columns if w not in it_has.lower()]: bad.append(f"page, {head}: 'It has' leaves out {gone}")
        if g["files"] and g["road"] and any("from `extra` of" in y["note"] for ys in g["road"].values() for y in ys) != ("look in the column extra" in it_has) and len(ids_) == 1: bad.append(f"page, {head}: the word on the column extra is wrong")
    part_of, beside_all = facts.pop("Used here", ""), []
    # of a source beside a newer one: which part we use, where the rest is, and whether any of it counts
    for i, g in zip(ids_, ps):
        kept = g["kept"]
        beside = [k for r_ in kept for k, y in on.items() if r_["else"] in y["records"]] if sum(bool(k.get("rows")) and not k.get("columns") for k in kept) < 3 else []
        needed = [k["rows"] for k in kept if k.get("rows")] if sum(bool(k.get("rows")) and not k.get("columns") for k in kept) < 2 else ["the roads for which other sources here have nothing"]
        needed += [title_of(b) for b in beside]
        beside_all += [f"#{row_of[b]['entry']}" for b in beside]
        if any(w not in part_of for w in needed): bad.append(f"{i}: 'Used here' says {part_of!r}, the snapshot {kept}")
    if len(ids_) == 1 and (length_ := e_["tables"].get("road_attributes", {}).get("km") if (e_ := on[head]) else 0):  # a road counted several times: the sum of the rows may not stand where a stretch has several rows
        length_ = figures.EACH_ONCE.get(head, (0, length_))[1]
        single = max((sum(int(y["km"]) if th == "width" and head in figures.WIDTH_TWICE else num(re.match(r"([\d,]+) km with a value", y["note"])[1]) for y in ys) for th, ys in ps[0]["road"].items()), default=0)
        if single and length_ > 1.2 * single and head not in SUM_IS_RIGHT: bad.append(f"page, {head}: {length_:,} km of road attributes, but its longest attribute has {single:,} km; look if a stretch has several rows, then add it to EACH_ONCE in figures.py or here to SUM_IS_RIGHT")
    aside = [not g["counts"] and any(on[i]["tables"].get(t, {}).get("km") for t in ("speed_limits", "speed_limit_areas", "traffic")) for i, g in zip(ids_, ps)]
    if any(g["kept"] or a for g, a in zip(ps, aside)) != bool(part_of): bad.append(f"{head}: 'Used here' says {part_of!r}")
    if ("These roads are in none of the shares." in part_of) != any(g["kept"] and not g["counts"] or a for g, a in zip(ps, aside)): bad.append(f"{head}: 'Used here' is wrong about the shares")
    checks = [r_ if len(ids_) == 1 or r_.startswith(g["names"][0] + ": ") else f"{g['names'][0]}: {r_}" for i, g in zip(ids_, ps) if (r_ := row_of[i]["our_check"])]
    made_of = "" if all(row_of[i]["title"].startswith(title) for i in ids_) else "".join(f"{label[i]}: {row_of[i]['title']}" for i in ids_)
    apart_ = lambda k, show=lambda v: v: by_part(lambda i: row_of[i][k], show) if len({row_of[i][k] for i in ids_}) > 1 else ""
    same(f"page, {head}, opened", facts, {k: v for k, v in (("Made of", made_of), ("Credit" if first["credit_required"] == "yes" else "Credit (not required)", first["credit"]), ("Also asked", by_part(lambda i: row_of[i]["conditions"])), ("Publisher on warranty", by_part(lambda i: row_of[i]["publisher_on_warranty"] and "its own words")), ("The publisher says", " ".join(g["said"] for g in ps if g["said"])), ("Origin", by_part(lambda i: row_of[i]["origin"])), ("Our check", " ".join(checks)),
         ("Data from", apart_("data_year")), ("Last downloaded", apart_("last_pulled", spoken)), ("Publisher’s date", by_part(lambda i: row_of[i]["source_updated"], spoken)), ("Updates", by_part(lambda i: row_of[i]["update_frequency"].replace("unknown", ""))), ("Format", by_part(lambda i: row_of[i]["format"])),
         ("Terms checked", by_part(lambda i: row_of[i]["terms_checked"], spoken)),
         ("Can go into OpenStreetMap", by_part(lambda i: row_of[i]["osm_import"], str.capitalize)), ("Known problems", by_part(lambda i: (glances[i]["told"], glances[i]["papers"]) if glances[i]["told"] else "", lambda v: v and v[0]))) if v})
    same(f"page, {head}, links when opened", collections.Counter(set(links(opened))), collections.Counter({*beside_all, *(u for g in ps for u in (*g["inside"], g["papers"]) if u), *(w for i in ids_ if (w := row_of[i]["publisher_on_warranty"])), f"#{head}"}))

# our own tables: nothing about them while the switch is off, and only checked files of listed sources when it is on
amount = "There is nothing to download yet."
said, below = (re.sub(r"\s+", " ", text(t[t.index(a):t.index(b)])) for t, a, b in ((use, '<section id="get">', '<section id="credit">'), (page, '<section class="view" id="sources">', '<div id="listing">')))
if ours:
    every = [(i, f) for i, fs in ours["files"].items() for f in fs]
    bad += [f"our table of a source that is not listed, or an odd address: {f['url']}" for i, f in every if i not in on or not private_text.OURS.fullmatch(f["url"]) or i not in f["url"].split("/")]
    size, tables_ = sum(f["bytes"] for _, f in every), f"{len(every):,}"  # a table is one file, as in the index of the edition
    if (phrase := (amount := f"{tables_} tables, " + (f"{size / 1e9:.1f} GB" if size >= 1e9 else f"{size / 1e6:.0f} MB"))) not in plain(guide["REUSE"]) or "nothing to download" in page + use + guide["REUSE"]:
        bad.append(f"not in REUSE.md: {phrase}")
    if (phrase := "Download a source as Parquet tables: how to use the files, all files.") not in below:
        bad.append(f"not above the list of sources: {phrase}")
    same("links to the README and the index of the newest edition", [t.count(f'href="{ours[x]}"') for t in (page, use) for x in ("readme", "index")], [1, 1, 1, 1])
    same("REUSE.md: links to the README and the index of the newest edition", [guide["REUSE"].count(f"]({ours[x]})") for x in ("readme", "index")], [1, 1])
    if not ours["checked_on"]:
        bad.append("our_files.json was made with --try; run website/our_files.py --show after the upload, or --hide")
elif "There is nothing to download yet." not in said or hosting.BASE in re.sub(r'data-tiles="[^"]*"', "", page) + (PUBLIC / "sources.csv").read_text(encoding="utf-8") + (HERE / "repo/README.md").read_text(encoding="utf-8"):
    bad.append("the downloads are off, but the page speaks of them")
if ours and f"{tables_} tables can be downloaded, in Parquet:" not in (HERE / "repo/README.md").read_text(encoding="utf-8"): bad.append("README.md of the public repo: the number of tables is wrong")

# Puerto Rico's limits in HPMS: the reason is the one in rst/release_known.yaml, and the page says of our table what this edition has
known = next(x["reason"] for x in yaml.safe_load((REPO / "rst/release_known.yaml").read_text())["leave_out"] if (x["source"], x["area"], x["theme"]) == ("us_fhwa_hpms_2025", "US-PR", "speed_limits"))
few, all_, mph = map(int, re.search(r"(\d+) of its (\d+) km of motorway are given less than (\d+) mph, and nothing confirms", known).groups())
theirs_here = [f for f in (ours["files"] if ours else {}).get("us_fhwa_hpms_2025", [])]
of_table = lambda theme: "" if not theirs_here else " Our table still has them." if any(f["area"] == "US-PR" and f["theme"] == theme for f in theirs_here) else " They are not in our table."
want = [f"Puerto Rico's limits are not counted: most of its motorways have less than {mph} mph in the file, and we have no second file to compare." + of_table("speed_limits"),
        "Puerto Rico's volumes are not counted: their lines agree with OpenStreetMap's, and it is not clear which license holds." + of_table("traffic")]
lines = next(x["reason"] for x in yaml.safe_load((REPO / "rst/release_known.yaml").read_text())["leave_out"] if (x["source"], x["area"], x["theme"]) == ("us_fhwa_hpms_2025", "US-PR", "traffic"))
same("Puerto Rico's limits and volumes, on the page and in this edition", [few > all_ / 2, lines.startswith("the lines agree with OpenStreetMap's") and "until it is clear which license holds" in lines, *(w in r["our_check"] for r in listed if "Puerto Rico" in r["our_check"] for w in want)], [True] * 4)
bad += [f"{r['id']}: a judgment of the agency: {w!r}" for r in listed for w in re.findall(r"(?i)\b(?:wrong|bad|false|errors?|mistakes?|fail\w*|refus\w*|careless|poor)\b", r["our_check"] + " " + r["origin"])]

# the cities that the search knows: from website/cities.json, each at a place of the site
cities = json.loads((HERE / "cities.json").read_text(encoding="utf-8"))
same("cities for the search", there["cities"], {k: v for k, v in cities.items() if k in data})
if len(json.dumps(there["cities"], ensure_ascii=False).encode()) > 15_000: bad.append("the cities for the search weigh more than 15 KB")
if no_city := sorted(data[k]["name"] for k in data if "-" not in k and k not in ("US", "PR") and k not in cities and data[k]["road"] > 5000): bad.append(f"no city, so no capital, for {no_city}")

# credits: one line at the foot of the first page, which every view shows, a short one in the corner of the online map, and all of them on credits.html, nowhere else
OSM_LINK, OVERTURE_LINK = "https://www.openstreetmap.org/copyright", "https://docs.overturemaps.org/attribution/"
foot, corner = (re.search(x, y, re.S) for x, y in ((r"<p>(Maps and road lengths: .*?)</p>", page[page.rindex("<footer>"):]), (r'<p class="credit">(.*?)</p>', (PUBLIC / "roads.js").read_text(encoding="utf-8"))))
same("the credit at the foot", foot and [text(foot[1]), re.findall(r'href="([^"]*)"', foot[1])], ["Maps and road lengths: © OpenStreetMap contributors, Overture Maps Foundation", [OSM_LINK, OVERTURE_LINK]])
same("the credit on the online map", corner and [text(corner[1]), re.findall(r'href="([^"]*)"', corner[1])], ["© OpenStreetMap contributors, Overture Maps Foundation · All sources and licenses", [OSM_LINK, OVERTURE_LINK, "credits.html#map-credits"]])
views = {f: (HERE / f).read_text(encoding="utf-8") for f in ("page.html", "license-request.html", "how-we-count.html", "about.html", "404.html", "public/page.js", "public/map.js", "public/roads.js")}  # our own words, without the list, where credit lines of agencies stand
same("where the credit to OpenStreetMap stands", {f: k for f, t in views.items() if (k := t.count("OpenStreetMap contributors"))}, {"page.html": 1, "public/roads.js": 1})
bad += [f"{f}: {w!r} belongs on credits.html only" for f, t in views.items() for w in ("ODbL", "Open Database License", "Esri Community", "geoBoundaries", "Land Information New Zealand", "Natural Earth", "TomTom") if w in t and (f, w) != ("license-request.html", "ODbL")]  # there it is one of the licenses that an agency may have
words = re.sub(r"\s+", " ", text(re.sub(r'<details class="credit-list">.*?</details>', "", credits[credits.index("<main"):], flags=re.S)))  # our own words, without the list of agencies
bad += [f"credits.html does not name {w}" for w in ("OpenStreetMap contributors", "Overture Maps Foundation", "TomTom", "Esri Community Maps contributors", "Land Information New Zealand", "Natural Earth", "Open Database License", "MapLibre GL JS", "pmtiles.js", "Sofia Sans", "sources.csv") if w not in words]
bad += [f"credits.html has a number that nothing checks: {x}" for x in re.findall(r"\d+", re.sub(r"CC BY 4\.0|\bCC0\b", "", words))]
# the search of places: its address is in rst/hosting.yaml and comes with the page, page.js asks nothing else, about.html says what is sent, and credits.html whose names they are (the sources of Overture's divisions)
same("the address of the search of places", [re.findall(r'data-geocoder="([^"]*)"', page), [f for f in PUBLIC.glob("*.*") if f.name != "index.html" and hosting.GEOCODER.encode() in f.read_bytes()]], [[hosting.GEOCODER], []])
about_ = main_words(about)
bad += [f"about.html does not say: {x}" for x in ("What you type in the search goes to our place search from the third letter on, or the second character of a Chinese, Japanese or Korean name. It doesn't use your location and is set up not to store your text.", "Cloudflare the maps, the downloads and the place search") if x not in about_]
bad += [f"credits.html does not say of the search: {x}" for x in ("Dados Abertos (CC0)", "Microsoft, Maps Entity Variant Names (ODbL)", "Places in the search: © OpenStreetMap contributors (ODbL), by way of Overture Maps Foundation. Some are from Esri Community Maps contributors , geoBoundaries and Land Information New Zealand") if x.replace(" ,", ",") not in words.replace(" ,", ",").replace("( ", "(")]

# "Map credits": the sources that the online map draws, held against sources.csv and the files of the map
import map_files  # noqa: E402
listing, on_it = re.search(r'<details class="credit-list"><summary>All (\d+) sources, by country</summary>(.*?)</details>', credits, re.S), map_files.setting()
drawn_ = {i for x in (on_it["lines"], json.loads((PUBLIC / "coverage/coverage.json").read_text(encoding="utf-8"))["by"]) for s in x.values() for i in s} | set(on_it.get("streets", {}).get("sources", ()))
due = {r["entry"]: [r["credit"], r["license"], r["license_link"] if r["license_link"].startswith("http") else ""] for r in reversed(listed) if drawn_ & {r["id"], *on[r["id"]]["records"]}}
same("sources under Map credits", {i: [html.unescape(x) for x in rest] for i, *rest in ((i, c, l, u) for i, c, u, l in re.findall(r'<li><a href="index\.html#(\w+)">([^<]*)</a> \((?:<a href="([^"]*)">)?([^<]*)', listing[2]))}, due)
same("their number", [int(listing[1]), listing[2].count("<li>")], [len(due)] * 2)
if share_ := sorted(i for i in drawn_ & set(cat) if cat[i]["license"]["share_alike"] == "yes" or USE[cat[i]["license"]["spdx"]]["share_alike"]): bad.append(f"share-alike sources on the map: {', '.join(share_)}")
if len(credits.encode()) > 150_000: bad.append(f"credits.html weighs {len(credits.encode()) // 1000} KB: too much for a phone")
same("credits.html speaks of single roads only if the map has them", "single roads" in credits, "streets" in on_it)

# the page for addresses that lead nowhere
lost = (PUBLIC / "404.html").read_text(encoding="utf-8")
for f, t in site.items():  # one line at the foot of every page; the rest stands on about.html
    same(f"{f}: the line at the foot", re.findall(r'<p>An independent project, provided as is\. <a href="(/?how-we-count\.html)">How we count</a> · <a href="(/?about\.html)">About and privacy</a> · <a href="([^"]*)">Report a problem</a></p>', t[t.rindex("<footer>"):]), [(*("/" * (f == "404.html") + x for x in ("how-we-count.html", "about.html")), f"https://{private_text.REPO_URL}/issues")])
bad += [f"about.html does not say: {x}" for x in (f"{figures.NAME if hasattr(figures, 'NAME') else 'Road Commons'} collects and converts road data that others publish.", private_text.RUN_BY + " No agency runs or endorses it.", "It doesn't estimate, survey or create values of its own.", "No accounts, no ads, no cookies.", "GitHub hosts the pages", "Both see your IP address", "Cloudflare counts page views: the page, the site you came from, your country, and the kind of device and browser. We see only the counts, for up to six months.", "You can object, ask what is held about you, or complain to your data protection authority.") if x not in about_]
if found := re.findall(r"\d+", about_): bad.append(f"about.html has numbers that nothing checks: {found}")
bad += [f"404.html: {u} leads nowhere" for u in re.findall(r'href="([^"]*)"', lost) if u not in (f"https://{private_text.REPO_URL}", f"https://{private_text.REPO_URL}/issues") and (not u.startswith("/") or not (PUBLIC / (u[1:].partition("#")[0] or "index.html")).is_file())]

# the page for agencies and its guide: no figures of their own, and every link inside the site leads somewhere
by = collections.Counter(provenance.records_of(provenance.config(REPO / "pipelines" / f"{i}.yaml"), cat)[0]["license"].get("spdx") for i in items)
common, said = by.most_common(1)[0][0], f"The most common one in our list: {by['CC-BY-4.0']} of {len(items)} sources."
said_short = said.replace("in our list", "here")
same("the most common licence", common, "CC-BY-4.0")
words, short_ = plain(guide["FOR-AGENCIES"]), main_words(ask)
for where_, t, its in (("FOR-AGENCIES.md", words, said), ("license-request.html", short_, said_short)):
    if its not in t: bad.append(f"not in {where_}: {its}")
    if found := re.findall(r"\d+", re.sub(r"CC BY 4\.0|CC0 1\.0|Attribution 4\.0 International|licenses/by/4\.0/|\bCC0\b|\b[1-4]\. (?=Choose a license|Put it on|Check it as|Tell us)", "", t.replace(its, ""))):
        bad.append(f"{where_} has numbers that nothing checks: {found}")
# a license counts only where it is published: no reply and no email stands for it. The texts to copy have no private words, and every address was asked (links.py --agencies)
bad += [f"license-request.html or its guide says that an answer is enough: {x!r}" for t in (words, short_) for x in re.findall(r"(?i)[^.]*\b(?:reply|e-?mail|answer|message)\b[^.]*\b(?:is|are|will be) (?:enough|sufficient|fine|all we need)[^.]*\.|[^.]*\b(?:just|simply|only) (?:reply|answer|e-?mail|write)[^.]*\.|Yes\. \[Data set\]", t)]
bad += [f"license-request.html does not say: {x}" for x in ("Put them on the public page of your data:", "They have to be public, so that everyone who uses the data can check them. An email to us cannot replace that.", "We cannot include data that is only under a share-alike license, such as CC BY-SA or the ODbL. A second license beside it is enough.", "If it lets anyone reuse the data, also commercially") if x not in short_]
bad += [f"FOR-AGENCIES.md does not say: {x}" for x in ("The license stands on the page of the data", "names a license and its version", "whom to credit", "Nobody has to sign in", "An email to us cannot replace that", "This page is not legal advice") if x not in words]
same("CC0 disclaims warranties and does not limit liability", "With CC0, you offer it as is, without warranties. Can you" in words, True)
bad += [f"not in FOR-AGENCIES.md: {x}" for x in ("First check whether a law, policy or contract already decides the terms.", "No. CC BY 4.0 and CC0 stay valid for data you have already published. But you may stop offering the data, or publish later releases under other terms.") if x not in words]
texts = {k: html.unescape(v) for k, v in re.findall(r'<pre tabindex="0" id="(\w+-text)">(.*?)</pre>', ask, re.S)}
same("texts to copy, on license-request.html and in its guide", [list(texts), len(copies := re.findall(r"```text\n(.*?)\n```", guide["FOR-AGENCIES"], re.S)), copies[:1]], [["license-text"], 3, [texts.get("license-text")]])
texts |= dict(zip(("approval-text", "message-text"), copies[1:]))
bad += [f"approval-text does not ask for: {x}" for x in ("Anyone may use the data, also commercially, as long as they credit us", "name, version and link", "Which credit line", "the license stays valid for data we have already published") if x not in texts["approval-text"]]
if "whether a law, policy or contract already sets the terms" not in words: bad.append("FOR-AGENCIES.md does not say to look first for terms that are already set")
same("the four steps of FOR-AGENCIES.md", re.findall(r"(?m)^### (\d)\. ", guide["FOR-AGENCIES"]), ["1", "2", "3", "4"])
bad += [x for k, v in texts.items() for x in private_text.find(f"license-request.html, {k}", v, cat)] + [f"{k}: names us or a tag: {x}" for k, v in texts.items() for x in re.findall(r"(?i)road ?commons|github|<\w+", v)]
asked = json.loads((HERE / "agency_links.json").read_text(encoding="utf-8"))
guide_links = {g: re.findall(r"\]\(([^)\s]*)\)", re.sub(r"```.*?```", "", t, flags=re.S)) for g, t in guide.items()}
own_guides = {g: f"https://{private_text.REPO_URL}/blob/main/guides/{g}.md" for g in guide}  # online only with the release that brings them, so held here against what release.py copies
same("links of license-request.html, use.html and the guides that were not asked", sorted({html.unescape(u) for u in (*re.findall(r'href="(https?:[^"]*)"', ask + use), *(u for us_ in guide_links.values() for u in us_ if u.startswith("http"))) if not u.startswith((hosting.SITE + "/", hosting.BASE + "/"))} - set(asked) - set(own_guides.values())), [])
same("each page that has a guide leads to it, and no other page does", {f: us_ for f, t in site.items() if (us_ := re.findall(r'href="(https?:[^"]*/guides/[^"]*)"', t))}, {f: [own_guides[g]] for f, g in GUIDES.items()})
same("the guides that release.py copies", {to: source for to, source in release.FILES.items() if to.startswith("guides/")}, {f"guides/{g}.md": f"repo/guides/{g}.md" for g in guide})
for g, us_ in guide_links.items():
    heads_ = {re.sub(r"[^\w -]", "", plain(h).lower()).replace(" ", "-") for h in re.findall(r"(?m)^#+ (.*)$", re.sub(r"```.*?```", "", guide[g], flags=re.S))}
    for u in us_:
        done["links in the guides"] += 1
        file, _, spot = u.removeprefix(hosting.SITE + "/").partition("#")
        if u.startswith("#") and spot not in heads_ or u.startswith(hosting.SITE) and (not (PUBLIC / (file or "index.html")).is_file() or spot and f'id="{spot}"' not in (PUBLIC / (file or "index.html")).read_text(encoding="utf-8")) or not u.startswith(("#", "http")): bad.append(f"{g}.md: {u} leads nowhere")
    bad += private_text.find(f"guides/{g}.md", guide[g], cat) + [f"{g}.md: a gap that was not filled in, or a tag: {x}" for x in re.findall(r"\{\{|\}\}|</?[a-z]\w*|&\w+;|&#", guide[g])]
bad += [f"license-request.html, use.html or a guide: {u} did not answer: {x['said']}" for u, x in asked.items() if not x["said"].startswith("200")]

# our own notice for users of the data
notice = re.search(r'<section id="no-warranty">\s*<h2>No warranty</h2>(.*?)</section>', about, re.S)
bad += [f"about.html, No warranty: does not say {x!r}" for x in ("as is, without warranty of any kind", "wrong, incomplete or out of date", "driving, navigation or safety decisions", "the signs on the road apply", "As far as the law allows", "not liable for any loss or damage", "keeps its own license and its own disclaimer") if not notice or x not in re.sub(r"\s+", " ", text(notice[1]))]

for name, t in (("index.html", page), ("license-request.html", ask), ("credits.html", credits), ("use.html", use), ("how-we-count.html", counting), ("about.html", about)):
    same(f"{name}: links to the issues", t.count(f'href="https://{private_text.REPO_URL}/issues"'), 1 if name in ("use.html", "how-we-count.html", "credits.html") else 2)  # at the foot; in the text about us; in the list, for a place without sources; and for agencies, once a license is published
    for link in set(re.findall(r'href="((?!https?:|data:)[^"]*)"', t)):
        file, _, spot = link.partition("#")
        spot = spot.partition("&")[0]  # what follows is a filter, which page.js reads
        done["links inside the site"] += 1
        if (file or name) == "index.html" and spot in data: continue  # a region, whose page page.js makes
        if not (PUBLIC / (file or name)).is_file() or spot and f'id="{spot}"' not in (PUBLIC / (file or name)).read_text(encoding="utf-8"):
            bad.append(f"{name}: {link} leads nowhere")

# our own addresses: rst/hosting.yaml has them, and nothing else says where the site and its files are. private_text.find looks for the old ones
for name, t, own in (("index.html", page, "/"), ("license-request.html", ask, "/license-request.html"), ("credits.html", credits, "/credits.html"), ("use.html", use, "/use.html"), ("how-we-count.html", counting, "/how-we-count.html"), ("about.html", about, "/about.html")):
    same(f"{name}: own address", re.findall(r'(?:rel="canonical" href|property="og:url" content)="([^"]*)"', t), [hosting.SITE + own] * 2)
    same(f"{name}: picture for a link to it", re.findall(r'property="og:image" content="([^"]*)"', t), [hosting.SITE + "/preview.png"])
same("CNAME", (PUBLIC / "CNAME").read_text(encoding="utf-8"), hosting.SITE.removeprefix("https://") + "\n")
readme = (HERE / "repo/README.md").read_text(encoding="utf-8")
columns_ = (HERE / "repo/COLUMNS.md").read_text(encoding="utf-8")
same("README.md of the public repo: links to the site", re.findall(rf"{re.escape(hosting.SITE)}[^\s>)]*", readme), [hosting.SITE + x for x in ("/", "/", "/use.html", "/license-request.html", "/use.html", "/credits.html")])
same("COLUMNS.md of the public repo: links to the site", re.findall(rf"{re.escape(hosting.SITE)}[^\s>)]*", columns_), [hosting.SITE + "/#<id"])
bad += private_text.find("README.md", readme, cat) + private_text.find("COLUMNS.md", columns_, cat)
asks_ = lambda sql: re.findall(r"FROM '(\S+)'", sql)
in_guide_ = re.findall(r"```sql\n(.*?)\n```", guide["REUSE"], re.S)   # the long query stands in the guide, a short one on the page. Each asks one edition, so that it gives the same answer later
same("the query in REUSE.md asks", [x for q in in_guide_ for x in asks_(q)], [ours["combined"] or f"{hosting.BASE}/{ours['edition']}/index.parquet"] * (1 + ({"speed_limits", "traffic", "road_attributes"} <= set(ours.get("combined_types", ())))) if ours else [])
same("the query on use.html asks a file of the edition", [x for q in re.findall(r'<pre class="sql"[^>]*>(.*?)</pre>', use, re.S) for x in asks_(html.unescape(q))], [f"{hosting.BASE}/{f['path']}" for f in ours["files"]["no_nvdb_fartsgrense"] if f["area"] == "NO-03"] if ours else [])
if ours and not all("speed_limits IS NOT NULL" in html.unescape(q) for q in re.findall(r'<pre class="sql"[^>]*>(.*?)</pre>', use, re.S)): bad.append("the query on use.html counts limits that look filled in: in Oslo 3,215 km at 30 km/h and not 1,144")  # asked for by the review of 2026-12-24, and lost once when the page was made shorter
if ours and ours["combined"] and ours["combined"] != f"{hosting.BASE}/{ours['edition']}/combined.json": bad.append("our_files.json: combined.json of another edition")

licence_of = {r["info_page"]: r["license_link"] for r in listed}
blocks_ = [x for x in re.split(r"(?m)^#+ ", guide["FOR-AGENCIES"]) if "\nUsed by, for example, " in x]
same("licenses with examples in FOR-AGENCIES.md", len(blocks_), 3)
for block in blocks_:  # each example must stand in the list under the licence that it is an example of
    terms, examples = (re.findall(r"\]\(([^)\s]*)\)", x) for x in block.split("\nUsed by, for example, "))
    same(f"examples of {terms}", sorted(licence_of.get(u, f"not in the list: {u}") for u in examples), sorted(terms * (2 // len(terms))))
same("links to license-request.html", page.count('href="license-request.html"'), 1)
same("links to use.html in the menu and under the headline", re.findall(r'href="(use\.html[^"]*)"', page), ["use.html", "use.html#get"])

# the page on using the data and its guide: their counts, worked out here from sources.csv; the conditions that a reader must not miss; and what its words say of a license, against rst/license_use.yaml
strict = ("yes", "yes, permission on file", "needs permission", "not settled", "no")
parts = {i: [r for r in listed if r["entry"] == i] for i in items}
worst = collections.Counter(max((r["osm_import"] for r in rs), key=strict.index) for rs in parts.values())
away = (ours or {}).get("alike", ())  # share-alike sources of the edition online; only editions up to 2026-12-25.0 have any
bad += [f"our_files.json: {i} counts as share-alike, but its license is not" for i in away if not USE[cat[i]["license"]["spdx"]]["share_alike"]]
bad += [f"{i} is on the page or in sources.csv, and its license is share-alike" for i in row_of if row_of[i]["share_alike"] != "no" or any(USE.get(cat[r]["license"].get("spdx"), {}).get("share_alike") for r in on[i]["records"])]
words, short_ = plain(re.sub(r"```sql.*?```", "", guide["REUSE"], flags=re.S)), main_words(use)
counts = [f"All {len(items)} sources allow commercial use.", amount, 'See the label "Can go into OpenStreetMap" of each source: ' + ", ".join(f"{worst[k]} {name}" for k, name in (("yes", "yes"), ("yes, permission on file", "yes with permission on file"), ("needs permission", "needs permission"), ("not settled", "not settled"), ("no", "no")) if worst[k] or k in strict[2:4]) + " (see the Foundation's list).", f"A release stays online for at least {old_editions.DAYS} days, the last one of a month for a year; keep your own copy if you need one for longer."]
must = ["Give credit where the source asks for it.", 'unless its entry says "not required"', "For nearly all sources, the duties start when you publish: a paper, or an app, map or data for customers.", "Yes, if each kind of information has one origin per region. Credit both.", "which does not mention speed limits by name.",
        "The mix falls under the ODbL. If others see anything made from it, even only a map, you must offer them the mixed database, or a file with all your changes, under that license.", "The license is not clear on answers from an app or API; assume the same.", 'Without a plain "yes", ask the publisher first.', "ask the community first too. The rules for imports apply even where the license fits.",
        "the publisher's credit line where people see it, link to the license and, where you can, to the data, say that the data was changed (our conversion to a table is a change), and not suggest that the publisher endorses you.", "Some licenses also want the data's date or a set sentence.", "is under CC0: no conditions.", "Do not rely on it for driving, navigation or safety decisions (full notice).", "not legal advice."]
bad += [f"not in REUSE.md: {x}" for x in counts + must if x not in words]
counts_short = [counts[0], f"A release stays online for at least {old_editions.DAYS} days, so keep your own copy if you need one for longer."]
bad += [f"not on use.html: {x}" for x in (*counts_short, "Use it for anything, also in a product you sell. Give credit where the source asks for it.", "Each source has its credit line, and what else its terms ask, on this site and in sources.csv.", "Using both side by side is fine if each kind of data, such as speed limits, has one origin per region. Credit both. Whether agency data can go into OpenStreetMap depends on the source, and each one here says so.", "No warranty: the data can be wrong, incomplete or out of date (full notice). This page is our reading of the licenses, not legal advice.") if x not in short_]
same("the line to copy for many sources, on use.html and in REUSE.md", [html.unescape(x) for x in re.findall(r'id="many-credits">(.*?)</pre>', use, re.S)], re.findall(r"### Many sources\n\n```text\n(.*?)\n```", guide["REUSE"], re.S))
if (ours or {}).get("combined"): bad += [f"not in REUSE.md, under its query: {x}" for x in ("Two agencies can have the same road with different limits.", "No row or no number means we have no limit, not that there is none.") if x not in words]
bad += [f"{i} says nothing on OpenStreetMap, and use.html says that each source does" for i in items if not all(r["osm_import"] for r in parts[i])]
bad += [f"use.html says that every source allows commercial use, and {i} does not" for i in on for r in on[i]["records"] if cat[r]["license"].get("commercial_use") != "yes"]
same("legal advice, said once on use.html and once in REUSE.md", [short_.count("legal advice"), words.count("legal advice")], [1, 1])
same("the ring on use.html", re.search(r'--p:([\d.]+)"[^>]*/><text[^>]*>([\d,]+)<', use).groups(), ("100", str(len(items))))
if by["CC-BY-4.0"] != max(by.values()): bad.append("REUSE.md says that CC BY is the most common license")
examples = {"us_sd_sioux_falls_traffic_counts"}
same("credit lines of the examples in REUSE.md", sorted((r["id"], r["license"]) for r in listed if r["id"] in examples and r["credit"] in words), sorted((i, "CC BY 4.0") for i in examples))
for where_, rest, its in (("REUSE.md", words, counts), ("use.html", short_, counts_short)):
    for x in its: rest = rest.replace(x, "")
    if found := re.findall(r"\d+", re.sub(r"CC BY 4\.0|licenses/by/4\.0/|\bCC0\b|\b[1-3]\. (?=Use it in|Use it beside|Mix it into)", "", rest)): bad.append(f"{where_} has numbers that nothing checks: {found}")
bad += [f"a gap that was not filled in: {x}" for x in re.findall(r"\{\{[#/]?\w+\}\}", "".join(site.values()))]

# the list has nothing under a share-alike license, so there is no filter for it, and the page for agencies alone says why. Which data that is stands in datasets.json of the public repo, for programs; it is held here against sources.csv and the catalog
same("switches for licenses", ['id="no-alike"' in page, 'id="to-osm"' in page], [False, True])
same("share-alike data, named on the page for agencies only", sorted(f for f, t in site.items() if re.search(r"(?i)share[- ]?alike", t)), ["license-request.html"])
same("share-alike data, named in the guide for agencies only", sorted(g for g, t in guide.items() if re.search(r"(?i)share[- ]?alike", t)), ["FOR-AGENCIES"])
alike_ = {i: r for i, r in cat.items() if USE.get(r["license"].get("spdx"), {}).get("share_alike")}
bad += [f"{i} is share-alike, and the page names it" for i, r in alike_.items() if r["landing_url"] and html.escape(r["landing_url"]) in page and r["landing_url"] not in {cat[x]["landing_url"] for x in ids}]
sets_ = json.loads((datasets_ := (HERE / "repo/datasets.json").read_text(encoding="utf-8")))
apart_ = {x["id"]: x for x in sets_ if x["id"] not in row_of}
same("datasets.json: every data set once, by id", [x["id"] for x in sets_], sorted({*row_of, *apart_}))
kinds_ = ("speed_limits", "traffic_volumes", "observed_speeds", "road_attributes")
same("datasets.json has of the listed ones what sources.csv has", [x for x in sets_ if x["id"] not in apart_], [{"id": i, "place": r["place"], "publisher": r["publisher"], "title": r["title"], "kinds": sorted(k for k in kinds_ if r[f"{k}_km"] or r[f"{k}_points"]), "license": {"name": r["license"], "link": r["license_link"]}, "share_alike": False, "page": r["info_page"], "status": "included"} for i, r in sorted(row_of.items())])
aside_ = {r["id"]: r["reason"] for r in rows("website/not_handed_out.csv")}  # named though no edition hands them out (DECISIONS.md, 6)
same("datasets.json: those of not_handed_out.csv, with their reasons and pages", {i: (x["status"], x["reason"], x["share_alike"], x["page"]) for i, x in apart_.items() if i in aside_}, {i: ("not_included", why, False, provenance.records_of(provenance.config(REPO / f"pipelines/{i}.yaml"), cat)[0]["landing_url"]) for i, why in aside_.items()})
if tables_ := sorted(set(aside_) & set((ours or {}).get("files", {}))): bad.append(f"in not_handed_out.csv, and there is a download: {', '.join(tables_)}")
apart_ = {i: x for i, x in apart_.items() if i not in aside_}
same("datasets.json: the others are share-alike by the catalog, with its page and license", {i: (x["share_alike"], x["page"], x["license"]["link"]) for i, x in apart_.items()}, {i: (True, alike_[i]["landing_url"], USE[alike_[i]["license"]["spdx"]]["url"]) if i in alike_ else None for i in apart_})
same("datasets.json: included as long as the edition online has them", {i: (x["status"], x.get("reason")) for i, x in apart_.items()}, {i: ("included", None) if i in away else ("not_included", "share_alike") for i in {*apart_, *away}})
bad += [f"datasets.json: {i} is on hold, was read once only or is made from OpenStreetMap" for i in apart_ if (lic := cat[i]["license"]).get("hold") or "first reading only" in str(lic.get("how")) or "OpenStreetMap" in str(lic.get("third_party"))]
bad += [f"{i} is converted and share-alike, and not in datasets.json" for i, r in alike_.items() if (REPO / f"pipelines/{i}.yaml").is_file() and not r.get("superseded_by") and not r["license"].get("hold") and "OpenStreetMap" not in str(r["license"].get("third_party")) and "first reading only" not in str(r["license"].get("how")) and i not in apart_]
bad += private_text.find("datasets.json", datasets_, cat)
bad += [f"{f} leads to datasets.json" for f, t in (*site.items(), *guide.items()) if "datasets.json" in t]

# translations of the page for agencies: the same places and figures as the English one, and each names all of them
tongues = {p.parent.name: p.read_text(encoding="utf-8") for p in sorted(PUBLIC.glob("??/license-request.html"))}
same("languages of license-request.html", sorted(tongues), sorted(p.parent.name for p in HERE.glob("??/license-request.html")))
for k, t in {"en": ask, **tongues}.items():
    folder = "" if k == "en" else k + "/"
    same(f"{folder}license-request.html: its language and address", [re.search(r'<html lang="(\w+)"', t)[1], re.search(r'rel="canonical" href="([^"]*)"', t)[1]], [k, f"{hosting.SITE}/{folder}license-request.html"])
    same(f"{folder}license-request.html: other languages", sorted(re.findall(r'rel="alternate" hreflang="([\w-]+)"', t)), sorted(["en", "x-default", *tongues]) if tongues else [])
    same(f"{folder}license-request.html: places", re.findall(r'id="([\w-]+)"', t), re.findall(r'id="([\w-]+)"', ask))
    same(f"{folder}license-request.html: figures", str(by["CC-BY-4.0"]) in t and str(len(items)) in t, True)
    bad += [f"{folder}license-request.html: {u} leads nowhere" for u in re.findall(r'href="((?!https?:|#)[^"]*)"', t) if not (PUBLIC / folder / u.partition("#")[0]).is_file()]

# the map: the module as its own folder has it, no km of places, the same attributes, and the address of the tiles
import map_files  # noqa: E402
setting = map_files.setting()
facts = json.loads((PUBLIC / "coverage/coverage.json").read_text(encoding="utf-8"))
same("coverage-map.js", (PUBLIC / "coverage/coverage-map.js").read_bytes() == (REPO / "coverage_map/page/coverage-map.js").read_bytes(), True)
same("the module's trial comparison is off", ['compare = "" }' in (PUBLIC / "coverage/coverage-map.js").read_text(encoding="utf-8"), bool(re.search(r"\bcompare\b", (PUBLIC / "roads.js").read_text(encoding="utf-8") + (PUBLIC / "page.js").read_text(encoding="utf-8")))], [True, False])
same("layers of the map", [sorted(re.findall(r'value="(\w)"', dict(switches)["layer"])), sorted(facts)], [sorted(facts["shown"]), ["by", "km", "places", "release", "shown", "world"]])
same("places in coverage.json", [facts["world"], {k for p in facts["places"].values() for k in p}, set(facts["km"])], [{}, {"name", "box"}, {"world", *facts["places"]}])
same("the map's km: only what the page shows", {f for p in facts["km"].values() for f in p} - {"a", "m", "wa", "wx", *(a + x for a in (*figures.ON_THE_MAP, "l", "v", "u") for x in "amxy")}, set())
bad += [f"km of the map in {k}: {f} is more than all of it" for k, p in facts["km"].items() for f, v in p.items() if v > p.get("m" if f[-1] in "my" else "a", 0) + 1]
# any data on the map: each road once, so no less than any one kind there and no more than all of them; the kinds that the page does not have the km of are in it too, so only the first can be told
if "u" in facts["shown"]:
    for k, p in facts["km"].items():
        for r in "am":
            if (most_ := max(p.get(a + r, 0) for a in "lvtnsw")) > p.get(f"u{r}", 0) + 1: bad.append(f"the map in {k}: any data on {p.get(f'u{r}', 0):,} km, one kind on {most_:,}")
bad += [f"the map names a source that is not listed: {i}" for s in facts["by"].values() for i in s if i not in on]
same("address of the tiles", re.findall(r'data-tiles="([^"]*)"', page), [setting["tiles"]])
streets = setting.get("streets")  # single roads: none of it without their files, and with them the module as its own folder has it, and nothing from sources that the page does not list
same("address of the single roads", re.findall(r'data-streets="([^"]*)"', page), [streets["at"]] if streets else [])
same("streets.js", (PUBLIC / "coverage/streets.js").read_bytes() == (REPO / "coverage_map/page/streets.js").read_bytes() if (PUBLIC / "coverage/streets.js").exists() else None, True if streets else None)
if streets:
    same("sources of the single roads that the page does not list", set(streets["sources"]) - ids, set())
same("dashed borders, as HOW-WE-COUNT.md says", ["Dashed borders are disputed." in flat_how, 'inTiles("disputed"' in (PUBLIC / "coverage/coverage-map.js").read_text(encoding="utf-8")], [True, True])
same("sources that the map draws and the page does not list", {i for s in setting["lines"].values() for i in s} - ids, set())
same("name of the tiles", setting["tiles"], f"{map_files.FOLDER}coverage-{setting['sha256'][:12]}.pmtiles")
matching = (REPO / "coverage_map/match.py").read_text(encoding="utf-8")
same("distances in HOW-WE-COUNT.md", re.search(r"NEAR, WIDE = ([\d.]+), ([\d.]+)", matching).groups() == ("25.0", "40.0") and "within 25 meters, or 40 on motorways" in flat_how, True)
same("a point every 50 meters, as in the figures of the comparison", ["A point every 50 m" in file_osm["measured"], "a point every 50 meters" in flat_how], [True, True])
same("areas of the map without a page", there["none"], {k: p["name"] for k, p in facts["places"].items() if k not in data})

# American spelling in our own words; names, titles, licenses, credit lines and addresses are the publishers' and stay
BRITISH = r"(?i)\w*(?:licenc|colour|centre|metre|catalogue|modell|labell|travell|cancell|neighbour|favour|behaviour|programme|organis|recognis|summaris|normalis|standardis|harmonis|analyse|grey|whilst|judgement|defence)\w*"
theirs = sorted({str(x) for i in on for r in [provenance.records_of(provenance.config(REPO / "pipelines" / f"{i}.yaml"), cat)[0]] for x in (r["name"], r["publisher"], r["license"]["name"], r["license"]["attribution"], re.sub(r" \((credit )?not required\)$", "", r["license"]["attribution"]))} | {f["place"] for fs in (ours or {"files": {}})["files"].values() for f in fs}, key=len, reverse=True)  # and names of places, such as Centre-Val de Loire
theirs = sorted({*theirs, *begun}, key=len, reverse=True)
theirs.append("Licence Ouverte")  # the name of the French license, without its version
our_text = {"README.md": readme, "COLUMNS.md": columns_, **{f"{g}.md": t for g, t in guide.items()}, **{f.name: f.read_text(encoding="utf-8-sig") for f in PUBLIC.iterdir() if f.is_file() and f.suffix != ".png" and f.name != "outlines.js"}}
our_text["sources.csv"] = "\n".join([" ".join(listed[0]), *(" ".join(r[k] for k in ("place", "kind_of_values", "update_frequency", "format")) for r in listed)])  # the other columns are the publishers' words, compared above
for name, t in our_text.items():
    no_links = lambda s: re.sub(r"https?://[^\s\"<>)]+", "", s)
    t = no_links(html.unescape(re.sub(r'href="[^"]*"|<li id="\w+"', "", t)))
    for x in (*theirs, *(("Open Government Licence",) if name in ("use.html", "REUSE.md") else ())):  # names of licenses
        t = t.replace(no_links(x), "")
    done["files checked for spelling"] += 1
    bad += [f"{name}: British spelling: {w}" for w in sorted(set(re.findall(BRITISH, t)))]

# the picture for links: the sign and the row of the front page as they are now, and words for it that fit
import hashlib  # noqa: E402
drawn_ = json.loads((HERE / "preview.json").read_text(encoding="utf-8"))
parts_ = lambda svg: [m[1] if (m := re.search(r'href="#([\w-]+)"', svg)) else "", m[1] if (m := re.search(r"--p:([\d.]+)", svg)) else "", re.search(r"<text[^>]*>([^<]*)", svg)[1]]
same("preview.png, by preview.json; if not, run website/preview.py", [drawn_["world"], drawn_["row"], drawn_["sha256"]], [parts_(re.search(r'<div class="big">(.*?)</div>', page, re.S)[1]), [parts_(svg) for svg in re.findall(r'<svg class="sign.*?</svg>', front[front.index('<div class="row"'):], re.S)], hashlib.sha256((PUBLIC / "preview.png").read_bytes()).hexdigest()])
for f, t in site.items():
    if f != "404.html": same(f"{f}: the words for the picture", re.findall(r'property="og:image:alt" content="([^"]*)"', t), [f"A round road sign that says {drawn_['world'][2]}, with that part of its ring filled. Below it, the signs of {({8: 'eight'})[len(drawn_['row'])]} countries, from a full ring to blank ones."])

# private text, in every file that would be served
same("files that release.py copies", sorted(s for s in release.FILES.values() if s and s.startswith("public/")), sorted(p.relative_to(HERE).as_posix() for p in PUBLIC.rglob("*") if p.is_file()))
for p in sorted(PUBLIC.rglob("*")):
    if p.suffix == ".png":  # a picture may hold nothing but the picture: no notes, no place, no date
        b, at, kinds = p.read_bytes(), 8, set()
        while at < len(b):
            kinds.add(b[at + 4:at + 8].decode())
            at += 12 + int.from_bytes(b[at:at + 4])
        same(f"{p.name}: parts that are not the picture", sorted(kinds - {"IHDR", "PLTE", "tRNS", "sRGB", "IDAT", "IEND"}), [])
        done["pictures"] += 1
    elif p.suffix == ".woff2":
        same(f"{p.name}: a font", p.read_bytes()[:4], b"wOF2")
        done["fonts"] += 1
    elif p.is_file():
        t = html.unescape(p.read_text(encoding="utf-8"))
        done["files"] += 1
        bad += private_text.find(p.name, t, cat)
        if p.parent.name == "lib":  # MapLibre and pmtiles.js, as their makers publish them
            continue
        t = t.replace("fetch(tiles, ", "").replace("fetch(at(data))", "").replace("compare && (await fetch(at(compare)))", "") if p.name in ("roads.js", "coverage-map.js") else t.replace("fetch(`${GEOCODER}/search?", "") if p.name == "page.js" else t.replace("fetch(list)", "") if p.name == "streets.js" else t.replace("fetch(url)", "").replace("fetch(url, { headers: { Range:", "").replace("fetch(all.sources, ", "") if p.name == "view-download.js" else t  # the tiles, coverage.json and the trial that is off, looked at above
        if p.suffix == ".html":  # Cloudflare's counter, the same in every page, is all that comes from elsewhere
            same(f"{p.name}: the counter", [t.count("static.cloudflareinsights.com/beacon.min.js"), t.count('data-cf-beacon=\'{"token": "432770d3fdbf41ff8a05c4526e5829b1"}\'')], [1, 1])
            t = t.replace("https://static.cloudflareinsights.com/beacon.min.js", "", 1)
        bad += [f"{p.name}: loads from another site: {u}" for u in re.findall(r'(?:src|srcset)=["\'](https?:[^"\']*)["\']|url\((https?:[^)]*)\)|@import|fetch\(', t)]
links = set(html.unescape(u) for u in re.findall(r'href="(https?:[^"]*)"', page + ask + credits + use + counting + about)) | {u for us_ in guide_links.values() for u in us_ if u.startswith("http")}
shown = set(figures.LICENCE_LINK.values()) | {str(u) for i in ids for u in (cat[i]["landing_url"], cat[i]["license"]["url"])} | {OVERTURE_LINK, OSM_LINK, "https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement", "https://www.cloudflare.com/privacypolicy/", "https://opendatacommons.org/licenses/odbl/1-0/", "https://www.tomtom.com/", "https://communitymaps.arcgis.com/home/", "https://creativecommons.org/licenses/by/4.0/", "https://www.linz.govt.nz/", "https://www.geoboundaries.org/", "https://www.naturalearthdata.com/", hosting.SITE + "/", hosting.SITE + "/license-request.html", hosting.SITE + "/credits.html", hosting.SITE + "/use.html", hosting.SITE + "/how-we-count.html", hosting.SITE + "/about.html", hosting.SITE + "/about.html#no-warranty", hosting.SITE + "/#regions", hosting.SITE + "/#sources", hosting.SITE + "/sources.csv", *own_guides.values(), *(f"{hosting.SITE}/{k}/license-request.html" for k in tongues), *asked} | {f"https://{private_text.REPO_URL}{x}" for x in ("", "/issues")} | {str(provenance.records_of(provenance.config(REPO / "pipelines" / f"{i}.yaml"), cat)[0]["landing_url"]) for i in on} | {r["download_page"] for r in listed}
if ours:
    shown |= {ours["combined"]} | set(ours.get("papers", {}).values()) | {f["url"] for fs in ours["files"].values() for f in fs} | {ours["readme"], ours["index"]}
shown |= {r["publisher_on_warranty"] for r in listed} - {""}  # the publisher's own words on warranty, in the opened entry
bad += [f"link that belongs to no listed source: {u}" for u in links - shown]

print(", ".join(f"{v} {k}" for k, v in done.items()), "checked;", len(links), "links")
if away: print(f"note: built ahead for the next edition. {ours['edition']}, which is online, still has {len(away)} share-alike sources, so build.py without --ahead refuses, and release.py too")
print("\n".join(f"WRONG {b}" for b in bad) or "all agree, nothing private found")
sys.exit(bool(bad))
