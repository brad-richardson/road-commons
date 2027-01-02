"""The figures and the list behind the page, from the catalogue, areas/ and website/snapshot.json. build.py prints them, check.py works them out a second time."""
import collections, csv, itertools, json, os, pathlib, re, sys

import yaml

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent
sys.path[:0] = [str(REPO), str(REPO / "areas")]
import coverage  # noqa: E402  areas/coverage.py
from rst import disclaimers, hosting, license_use, provenance  # noqa: E402

# What the site shows a sign and a map for: {letter in the page: (theme, name, what is open)}. README.md says what a new one needs
ATTRIBUTES = {"l": ("limits", "Speed limits", "speed limits from agencies"), "v": ("volumes", "Traffic volumes", "traffic volumes from agencies"), "s": ("surface", "Surface", "surface data from agencies"), "n": ("lanes", "Lanes", "lane counts from agencies"), "w": ("width", "Road width", "road widths from agencies")}
# All of them together: the switch has it first. one_count() says what stands behind it
ANY = "u"
SHOWN = {ANY: ("any", "Any data", "agency data"), **ATTRIBUTES}
START = ANY  # what the page shows first, and without JavaScript. The words say "from agencies" and "here", not "open data": OpenStreetMap is open data too, and has far more roads
# The row of signs on the front page and in the share picture: chosen by hand so that it shows the whole range, from a full ring over Brazil's smallest one to blank ones, with a yellow sign and a plate among them. The blank ones are places that could fill: we know of data there. So not China, whose rules on road maps keep lines out. ROW_NARROW: the ones that stay on phones, and on those under 370 pixels
ROW = ("NL", "BE", "FI", "US", "JP", "BR", "IN", "ID")
ROW_NARROW = (("NL", "FI", "US", "BR", "IN"), ("NL", "FI", "US", "IN"))
# What the map has beside limits and volumes, by square and by place (coverage.json). Trucks have no figures by region, so they are on the map only; road width has no layer on the map, only figures
ON_THE_MAP = {"t": "Truck volumes", "n": "Lanes", "s": "Surface"}  # what is not in ATTRIBUTES has no figures by region anywhere
THEMES = ("limits", "volumes")  # km of the agencies' files from areas/coverage.csv
ROAD_THEMES = tuple(t for t, *_ in ATTRIBUTES.values() if t not in THEMES)  # km of the agencies' files from areas/attributes.csv, measured on the lines, each road once
TABLE = {"speed_limits": "limits", "speed_limit_areas": "limits", "traffic": "volumes", "observed_speeds": "observed", "road_attributes": "attributes"}
# The columns of our tables of road attributes, in plain words. A new column without one stops the build; "" for a part of another
COLUMNS = {"lane_count": "number of lanes", "surface": "surface", "carriageway_width_m": "road width", "lane_width_m": "lane width", "paved_width_m": "paved width", "road_width_m": "road width with shoulders", "width_unspecified_m": "road width of a kind that is not said", "road_reserve_width_m": "width of the road's land", "shoulder": "shoulders", "median": "medians", "iri_m_per_km": "roughness", "access_control": "access control",
           **dict.fromkeys(("lane_count_forward", "lane_count_backward", "lane_count_one_direction", "median_width_m", "shoulder_width_right_m", "shoulder_width_left_m"), "")}
# ISO codes that areas/road_totals.csv writes another way or has no row for
SAME = {"GB": "UK"}
# Sources whose numbers we read ourselves, from pictures or scans, so they are not the agency's words: this stands as their origin, and nothing under "The agency says". check.py finds them by the folder pipelines/readings
OUR_READING = {"ec_mtop_speed_limit_signs_2016": "Signs photographed by the ministry in 2016. We read the numbers from the photographs."}
PART_OF = {"RE": "FR-974"}  # a pipeline with a code of its own for a place that has no page here: the ledger and the map count it in the country
# Files that also hold a small neighbor or a territory with a page of its own, which the ledger does not count apart: {source: places}. The map shows its roads there, so the place has the source, and the kinds of data that the source has
ALSO_IN = {"ch_swisstopo_tlm3d_roads": ("LI",), "fr_ign_bdtopo_attributes": ("BL", "MC", "MF", "PM")}


# What the reader should know about the limits of a place, from the notes in areas/coverage.csv. {}: the km that we do not count, which the sentence then explains
MORE = {}  # {(place, letter): sentence}; New Caledonia had one until its limits left the page on 2026-12-27
# Where the length in the file is more than the road total, in a place that has the length of the file (own_length). It stands under every share that is cut at 100%
OVER = "The data may have roads that the total leaves out, such as tracks, private roads and service roads. Shares stop at 100%."


# Why values of a source do not count as covered: {reason: (pattern in the note of areas/coverage.csv, at a glance, the sentence)}. One note can give several. A new note that fits none stops the build
WHY = {"limits": {
           "filled": (r"one value|likely |flagged|local (and private )?(streets|roads) at|on local and private|on residential, local|on \d+% of the|HPMS; \d+ mph$|rural default", "looks filled in", "{} one value on nearly all roads of a type, so it looks filled in."),
           "differs": (r"HPMS gives|agree with HPMS", "differs from federal data", "On the roads that the federal HPMS file also has, the limits often differ."),
           "may_be": (r"may_be_general_limit", "may be the general rule", "Values that may be only the general limit by law are not counted."),
           "rule": (r"^(?!.*may_be_general_limit).*(\blaw|legal default|general limit|statutory|by-?law|without an order|given as a rule|by road class)", "general rule", "The general limit by law is not counted, only limits set for a road."),
           "not_legal": (r"private roads", "may not be legal limits", "Values on private roads may not be legal limits."),
           "worked_out": (r"tracks and paths", "worked out by type of road", "Speeds worked out from the type of road are not counted."),
           "unsure": (r"doubtful at the source|in Puerto Rico", "", "Puerto Rico's limits are not counted: most of its motorways have less than 45 mph in the file, and we have no second file to compare.{table}")},
       "volumes": {
           "grouped": (r"groups of roads", "one value for many roads", "One value often stands for a whole group of roads."),
           "assumed": (r"assumed by class", "looks assumed by type of road", "In some countries the values look assumed by type of road."),
           "projected": (r"projected", "projected", "Values projected from another year are not counted."),
           "unclear": (r"not said which|filled-in values not told apart", "counts not told apart", "The file does not say which roads were counted."),
           "model": (r"traffic model|modelled by the publisher|^Piedmont$", "modeled", "Values from a traffic model are not counted."),
           "estimated": (r"estimated by the office", "estimated", "Values that the agency estimated from counts on other roads are not counted."),
           "not_said": (r"how they were made is not said", "not said how they were made", "The file does not say how the values were made."),
           "lines": (r"in Puerto Rico that are left out", "", "Puerto Rico's volumes are not counted: their lines agree with OpenStreetMap's, and it is not clear which license holds.{table}")}}


def verdict(theme, led, tests, whole, tables=()):
    """What our own check found for the values of one source: (at a glance or "", sentences). led: its open rows in areas/coverage.csv; tests: km that look filled in or grouped, out of whole; tables: our own tables of the source, as this edition has them."""
    if not led: return "", ""
    real, other = [r for r in led if r["class"] in coverage.REAL], [r for r in led if r["class"] not in coverage.REAL]
    why = {}
    for r in other:
        fits = [k for k, (rx, *_) in WHY[theme].items() if re.search(rx, r["note"])]
        if not fits: raise SystemExit(f"{r['source']}: no reason in WHY of website/figures.py for the note {r['note']!r}")
        why.update(dict.fromkeys(fits))
    part = 100 * tests.get("filled", 0) / whole if whole else 0
    if theme == "limits" and part >= 1: why = {"filled": None, **why}
    order = [k for k in WHY[theme] if k in why]
    short = [WHY[theme][k][1] for k in order if WHY[theme][k][1]]
    there = any(f["area"] == "US-PR" and TABLE[f["theme"]] == theme for f in tables)
    say = lambda k, share: WHY[theme][k][2].format(share, table="" if not tables else " Our table still has them." if there else " They are not in our table.")
    said = [say(k, f"{min(part, 99) if part < 99.95 else 100:.0f}% of the length has" if part >= 1 else "A part has") for k in order]
    if not real: first = "Not counted as covered."
    elif other: first = "Counted in part."
    elif not any(int(r["km"] or 0) for r in real): first = "It has no lengths, so it is in none of the shares."
    else: first = "Counted as covered."
    return (f"{'part ' if real else ''}not counted: {short[0]}" if other else ""), " ".join([first, *said])


# Traffic volumes of a country that all come from the World Bank's file for Africa, and our data set with them
AFRICA = re.compile(r"[a-z]{2}_wb_aicd_roads")


def only_old(led):
    """{country: a sentence} where every traffic volume comes from the World Bank's old file. The year is the one in the note, which is the file's own metadata."""
    by = collections.defaultdict(list)
    for r in led:
        if r["theme"] == "volumes": by[r["country"]].append(r)
    out = {}
    for c, rows in by.items():
        if all(AFRICA.fullmatch(r["source"]) for r in rows):
            year = re.search(r"traffic of (\d[^;]*)", rows[0]["note"])
            out[c] = "All of it is from one World Bank file" + (f", with traffic of {year[1]}." if year else " that does not say from which year.") 
    return out


COVERAGE_JSON = HERE / "public/coverage/coverage.json"
# The words for road_totals(), wherever the site names the total. check.py wants them on the page
TOTAL = "the roads in Overture Maps, from motorways down to residential streets, without driveways and tracks"
# Places with roads in Overture that areas/road_totals.csv does not have, because the Factbook has no figure for them: {code: (name, continent)}
BESIDE_THE_LIST = {"PA": ("Panama", "North America"), "TT": ("Trinidad and Tobago", "North America"), "VC": ("Saint Vincent and the Grenadines", "North America"), "GL": ("Greenland", "North America"), "MF": ("Saint Martin", "North America"),
                   "EH": ("Western Sahara", "Africa"), "MC": ("Monaco", "Europe"), "WF": ("Wallis and Futuna", "Oceania"), "PN": ("Pitcairn Islands", "Oceania"), "IO": ("British Indian Ocean Territory", "Asia")}


def road_totals():
    """{code: {name, continent, km}} of every country, territory and US state: the total that all shares divide by, and the only place that says what it is. one_count() has what the shares are of it.
    Km of road in Overture Maps, motorways down to residential streets, each side of a divided road, as the coverage map measures it (`a` in coverage.json). Names and continents are those of areas/road_totals.csv.
    Christmas Island, the Cocos Islands, Svalbard and Tokelau have no figure of their own on the map; they keep the one of that list, 214 km together."""
    km, listed = json.loads(COVERAGE_JSON.read_text(encoding="utf-8"))["km"], coverage.rows("road_totals.csv")
    out = {t["country"]: {"name": t["name"], "continent": t["continent"], "km": km.get(t["country"], {}).get("a") or int(t["km"])} for t in listed}
    out |= {k: {"name": name, "continent": c, "km": km[k]["a"]} for k, (name, c) in BESIDE_THE_LIST.items()}
    with open(REPO / "handback/us-local-states.csv", newline="", encoding="utf-8") as f:
        return out | {f"US-{r['state']}": {"name": r["name"], "continent": "", "km": km["PR" if r["state"] == "PR" else f"US-{r['state']}"]["a"]} for r in csv.DictReader(f)}


def without_total(have):
    """{code: name} of places on the map that have no page here: parts of a country whose data stands with it (Åland), disputed areas, bases and Antarctica."""
    places = json.loads(COVERAGE_JSON.read_text(encoding="utf-8"))["places"]
    return {k: p["name"] for k, p in sorted(places.items(), key=lambda x: x[1]["name"]) if k not in have}


def cities(have):
    """{place on the site: its large cities}, for the search. From cities.py; a city without a place here is left out."""
    return {k: v for k, v in json.loads((HERE / "cities.json").read_text(encoding="utf-8")).items() if k in have}


def snapshot():
    return json.loads((HERE / "snapshot.json").read_text())


def included(snap):
    """(pipelines whose data passed publish-check, is in this edition's list as open, is not marked as blocked in areas/ (a source whose number was ours is taken back there) and is not replaced by a newer edition, the ids of their records). The page, its figures and the map all have these."""
    taken_back = coverage.access_blocked()
    ok = {i: e for i, e in snap["sources"].items() if e["passes"] and i not in taken_back and not e.get("later") and e["replaced"] != "whole" and any(t["rows"] for t in e["tables"].values())}
    return ok, {r for e in ok.values() for r in e["records"]}


def by_place(led, total):
    """What the files of the included sources hold in one place, for one theme. The page shows it only where one_count() says so."""
    real, other = [r for r in led if r["class"] in coverage.REAL], [r for r in led if r["class"] not in coverage.REAL]
    s = coverage.km_by_basis(real)
    measured, _ = coverage.covered(real, total)
    return {"km": s["measured"], "capped": measured, "share": measured / total if total else 0, "other": coverage.km_by_basis(other)["measured"],
            "no_length": bool(led) and not s["measured"] and not coverage.km_by_basis(other)["measured"], "any": bool(led)}


LEDGER, ATTRIBUTE_LEDGER = HERE / "coverage.csv", HERE / "attributes.csv"  # areas/coverage.csv and areas/attributes.csv as they were for the edition on the page; snapshot.py writes them


def attribute_rows(ids):
    """The rows on surface, lanes and width of the sources in `ids`. Ramps are in no figure, as in COVERAGE.md."""
    with open(ATTRIBUTE_LEDGER, newline="", encoding="utf-8") as f:
        return [r for r in csv.DictReader(f) if r["source"] in ids and r["class"] != "ramp"]


def attributes_of(led, total):
    """{theme: what one place has}, from its rows of attribute_rows(). A width that is only a class, and what only tracks have, is neither in `km` nor in `other` here; the map has classes among what does not count, and remarks() has the words."""
    counts = lambda th: [r for r in led if r["theme"] == th and r["class"] in (*coverage.REAL, "default")]
    return {th: by_place(counts(th), total) | {"no_length": False, "any": any(r["theme"] == th for r in led)} for th in ROAD_THEMES}


def remarks(ids, rows):
    """{"AU n": [[sentence, km], ...]}, where the figure alone would mislead. rows: all places, with states. {km} stands for a length, which page.js writes in the units of the place."""
    out, by = collections.defaultdict(list), collections.defaultdict(int)
    for r in attribute_rows(ids):
        for k in {r["country"], r["area"]}:
            if r["class"] in ("class", "track"): by[k, r["theme"], r["class"]] += int(r["km"])
            if r["theme"] == "lanes" and r["area"] in coverage.ONE_LANE_ONLY and r["class"] in coverage.REAL: by[k, "lanes", "one"] += int(r["km"])
    letter = {t: a for a, (t, *_) in ATTRIBUTES.items()}
    # lengths of the files, so only where the sentence says so and compares them with nothing
    text = {"class": "A class is a range, such as 3.5 to 7 meters.", "track": "One file has it only for tracks and minor roads, and most of those are not in our total.",
            "one": "New South Wales and the Australian Capital Territory give a number only where it is one."}
    for (k, th, what), km in sorted(by.items()):
        if k in rows and km: out[f"{k} {letter[th]}"].append([text[what], km if "{km}" in text[what] else 0])
    for k, r in rows.items():
        for a, (th, *_) in ATTRIBUTES.items():
            if r[th]["km"] > r["road"]: out[f"{k} {a}"].append([OVER, 0])
    return dict(out)


def ledger(path=LEDGER):
    """(rows of a table of coverage, each with its state; rows of areas/road_totals.csv)."""
    led, totals = coverage.load(path)
    return coverage.as_switched(led), totals


def places(snap, ids, path=LEDGER):
    """(rows of the ledger, {country: what the files of the sources hold there}). one_count() makes the figures of the page from it."""
    led, _ = ledger(path)
    led, attributes = [r for r in led if r["source"] in ids and r["state"] == "open"], attribute_rows(ids)
    out = {}
    for k, t in road_totals().items():
        if k.startswith("US-"): continue
        mine = [r for r in led if r["country"] == k]
        out[k] = {"name": t["name"], "continent": t["continent"], "road": t["km"], **{th: by_place([r for r in mine if r["theme"] == th], t["km"]) for th in THEMES}, **attributes_of([r for r in attributes if r["country"] == k], t["km"])}
    return led, out


def states(snap, led, ids=()):
    """US states: HPMS by state from the snapshot, and the other sources of areas/coverage.csv; surface, lanes and width of the sources in `ids`."""
    road, attributes, out = road_totals(), attribute_rows(ids), {}
    for area, h in snap["us_states"].items():
        name, total = road[area]["name"], road[area]["km"]
        more = lambda th, real: sum(int(r["km"] or 0) for r in led if r["area"] == area and r["theme"] == th and (r["class"] in coverage.REAL) == real and r["basis"] == "measured")
        out[area] = {"name": name, "road": total, **attributes_of([r for r in attributes if r["area"] == area], total)}
        for th, km, other in (("limits", h["limits_real"], h["limits_default"]), ("volumes", h["volumes"], h["volumes_grouped"])):
            km, other = km + more(th, True), other + more(th, False)
            out[area][th] = {"km": km, "capped": min(km, total), "share": min(km, total) / total, "other": other, "no_length": False, "any": bool(km or other)}
    return out


# ---- one count. The shares on the page are what the map measures: of the roads in the total, those that have a line of ours beside them (coverage_map/README.md). Until December 2026 they were the lengths of the agencies' files, which
# also hold roads that the total leaves out, and the map said something else. Where the map cannot find a source's roads, the length in its file stays: own_length.yaml has these sources, with the reason that the page gives.
OWN_LENGTH = HERE / "own_length.yaml"
# A place has the length of the file for a kind of data if more than this part of the length comes from such sources. Half, because then the map misses more than it finds. No place is near it: in December 2026 they made up 27% or less, or 91% or more
GOOD_PART = 0.5
# But not where the map finds nearly all of that length. The World Bank's lines, for example, lie on the roads in Namibia and Zambia, and far from them in most of Africa
FOUND = 0.9


def own_length(snap, said=None):
    """{record: the reason}: the sources of own_length.yaml. An id that is no pipeline stops the build; one that this edition does not have is no fault."""
    out = {}
    for group in yaml.safe_load(OWN_LENGTH.read_text(encoding="utf-8")) if said is None else said:
        for i in group["sources"]:
            if not (REPO / "pipelines" / f"{i}.yaml").exists(): raise SystemExit(f"own_length.yaml: {i} is no pipeline")
            out |= dict.fromkeys((i, *(snap["sources"].get(i, {}).get("records") or ())), group["reason"])
    return out


def with_own_length(rows, led, reasons, on_map):
    """{"NZ s": the reason}: the figures that stay the length in the file. rows: what the files hold; led: the rows of both ledgers; on_map: the map's km by place. Of several reasons the one with the most km. Where nothing counts, the km that do not count decide."""
    letter, km = {t: a for a, (t, *_) in ATTRIBUTES.items()}, collections.defaultdict(collections.Counter)
    for r in led:
        if r["source"] in reasons and r["basis"] == "measured" and r["class"] not in ("class", "track"):
            for k in {r["country"], r["area"]}: km[k, r["theme"], r["class"] in coverage.REAL][reasons[r["source"]]] += int(r["km"] or 0)
    out = {}
    for k, r in rows.items():
        for th, a in letter.items():
            whole, its = r[th]["km"] or r[th]["other"], km[k, th, bool(r[th]["km"])]
            at = on_map.get(k.replace("US-PR", "PR"), {}); found = at.get(a + "a", 0) + (0 if r[th]["km"] else at.get(a + "x", 0))
            if whole and its.total() > GOOD_PART * whole and found < FOUND * min(whole, r["road"]): out[f"{k} {a}"] = its.most_common(1)[0][0]
    return out


def one_count(rows, us, led, ids, snap, on_map=None, said=None):
    """Puts the map's count into every place, in place of the lengths in the files, and adds `any`. Gives the places that keep the length of the file, from with_own_length().
    A kind that no source of a place has stays empty, also where the map has a few km of it: a square on a border belongs to one country, with the roads of the other. check.py stops if that is more than a little.
    Any data: the map counts a road with several kinds once. Where one of the kinds has the length of the file, the larger of the two; they are never added up."""
    on_map = json.loads(COVERAGE_JSON.read_text(encoding="utf-8"))["km"] if on_map is None else on_map
    if not any(ANY + "a" in p for p in on_map.values()): raise SystemExit("coverage.json has no km of any data; run website/map_files.py with a map that has them; it leaves them out if the map draws a source that is not listed")
    every = [*led, *attribute_rows(ids)]
    own = with_own_length({**rows, **us}, every, own_length(snap, said), on_map)
    more = {(k, r["theme"]) for i, there in ALSO_IN.items() if i in snap["sources"] for r in every if r["source"] in (i, *(snap["sources"][i].get("records") or ())) for k in there}
    classes = {(k, r["theme"]) for r in every if r.get("class") == "class" for k in (r["country"], r["area"])}  # only a class of width: nothing counts, but the page says how much there is
    for k, r in {**rows, **us}.items():
        at, road = on_map.get(k.replace("US-PR", "PR"), {}), r["road"]
        for a, (th, *_) in ATTRIBUTES.items():
            its, km, other = r[th], at.get(a + "a", 0), at.get(a + "x", 0)
            if f"{k} {a}" in own or not (its["km"] or its["other"] or (k, th) in classes or (k, th) in more and km + other): continue
            if not its["km"] and (k, th) not in more: km, other = 0, km + other  # areas/ says that none of its values count, so neither do those that the map has as real
            r[th] = its | {"km": km, "capped": km, "share": km / road if road else 0, "other": other, "any": True}
        kinds = [r[th] for th, *_ in ATTRIBUTES.values()]
        most, found = max(p["capped"] for p in kinds), at.get(ANY + "a", 0) if any(p["km"] for p in kinds) else 0
        km = max(most, found)
        r[SHOWN[ANY][0]] = {"km": km, "capped": km, "share": km / road if road else 0, "other": at.get(ANY + "x", 0) if km and km == found else 0 if km else max(p["other"] for p in kinds), "no_length": False, "any": any(p["any"] for p in kinds)}
        if any(p["any"] for p in kinds) and most > found: own[f"{k} {ANY}"] = next(own[f"{k} {a}"] for a, (th, *_) in ATTRIBUTES.items() if r[th]["capped"] == most and f"{k} {a}" in own)
    return own


def world(rows):
    """The sum of the countries. Km no more than the roads of each, so that km and share are of the same roads."""
    road = sum(p["road"] for p in rows.values())
    return {"road": road, **{th: {"km": sum(p[th]["capped"] for p in rows.values()), "share": sum(p[th]["capped"] for p in rows.values()) / road,
                                  "other": sum(p[th]["other"] for p in rows.values()), "countries": sum(bool(p[th]["km"]) for p in rows.values())} for th, *_ in SHOWN.values() if all(th in p for p in rows.values())}}


def kinds(led):
    """Km of limits by what is known about them."""
    s = collections.Counter()
    for r in led:
        if r["theme"] == "limits" and r["basis"] == "measured":
            s["set" if r["class"] == "set" else "unsaid" if r["class"] in coverage.REAL else "filled"] += int(r["km"] or 0)
    return s


YEAR = {"us_fhwa_hpms_2024": "2024"}  # the values are for 2024, published in 2025


def year_of(entry, record):
    """The year the values are for (traffic), or else the first year in the publisher's date."""
    if record["id"] in YEAR: return YEAR[record["id"]]
    if entry.get("years"):
        a, b = entry["years"]
        return str(b) if a == b else f"{a} to {b}"
    found = re.search(r"\b(19|20)\d\d\b", str(record.get("updated") or ""))
    return found[0] if found else ""


# The ministry's page answers 404 since; the terms were read in this copy
LICENCE_LINK = {"es_mitma_mapa_trafico_2022": "https://web.archive.org/web/20261017104336/https://www.transportes.gob.es/ministerio/aviso-legal"}


def credit(rec):
    """The credit line, without the remark "not required", which some records add to it."""
    return re.sub(r"\s*\((?:credit )?not required\)$", "", rec["license"]["attribution"])


# How often the publisher renews the data: the first pattern found in the catalogue's `cadence` decides. A new wording that fits none stops the build.
FREQUENCY = ((r"discontinued|deprecated|^stopped in|^closed|final monthly|^none since", "ended"), (r"one-off|^once$", "one-off"), (r"continuous|continual|all the time|^live$|every 15 minutes", "continuous"), (r"daily|nightly|(business|working) day", "daily"), (r"weekly", "weekly"),
             (r"times a year|twice a year|two months", "several times a year"), (r"quarterly", "quarterly"), (r"^on order", "on request"), (r"monthly|every month", "monthly"), (r"^(yearly|annual|every year)|each year|a set a year", "yearly"), (r"^two years", "every two years"), (r"four years", "every four years"), (r"(five|5) years", "every five years"),
             (r"^(None$|not stated|irregular|regular|frequent|as decrees change)|how often was not read|^none seen|^kept up (to date|by)|no rhythm stated|^a new decree|^\d{4}, \d{4}|from time to time|^none; not changed since|now and then", "unknown"))
FORMATS = (("ArcGIS service", r"arcgis"), ("WFS", r"\bwfs\b"), ("OGC API", r"ogc api"), ("Socrata API", r"socrata"), ("Opendatasoft API", r"opendatasoft"), ("GeoJSON", r"geojson"), ("GeoPackage", r"geopackage|\bgpkg\b"), ("Shapefile", r"shapefile"), ("Geodatabase", r"geodatabase|filegdb"),
           ("CSV", r"\bcsv\b"), ("PDF", r"\bpdf\b"), ("Excel", r"xlsx"), ("OpenDocument", r"\bods\b"), ("JSON", r"\bjson\b"), ("GML", r"\bgml\b"), ("JavaScript", r"javascript"), ("Parquet", r"parquet"))
# Where the date in the catalogue's text is not the publisher's date of the data
UPDATED = {"kr_seoul_link_speeds_monthly": "",  # the months measured
           **dict.fromkeys(("se_trafikverket_adt", "se_trafikverket_korfalt"), ""),  # the day of our order, for which the agency made the file
           "pl_mkis_noise_major_roads_2020": "2021-03"}  # "updated March 2021"
# The publisher's own file, where `data_url` has remarks, is missing, or is not that file. Empty: no single address holds what we list, and the info page leads to the files
DOWNLOAD = {
    "au_sa_traffic_volumes": "https://data.sa.gov.au/data/dataset/e5d6588a-f163-4f6a-bc57-25e95c87b5bd/resource/0f8ace99-aa5e-4869-99eb-72d42992f86a/download/trafficvolumeestimates2026_shp.zip",
    "au_vic_historical_aadt": "https://opendata.transport.vic.gov.au/dataset/26fafd1a-8d59-4da0-93cd-29f371147d8f/resource/425799c9-658c-41cf-b9b0-6c9a145856cf/download/yearly_aadt_volume_2019.geojson",
    "fr_alpes_haute_provence_vitesse": "https://www.datasud.fr/fr/dataset/datasets/803/resource/956/download/",
    "fr_alpes_maritimes_vitesse": "https://www.datasud.fr/fr/dataset/datasets/3904/resource/6742/download/",
    "fr_loir_et_cher_vitesse": "https://atom.geo-ide.developpement-durable.gouv.fr/atomArchive/GetResource?id=bdecc82f-25d3-4771-aeca-578e0bf307cb&dataType=dataset",
    "kr_seoul_link_speeds_monthly": "https://t-data.seoul.go.kr/dataprovide/download.do?id=10225",
    "tw_freeway_daily_volume_reference": "https://www.freeway.gov.tw/Download_File.ashx?id=23650&FileConditionsID=1",
    # one file of several
    **dict.fromkeys(("africa_wb_aicd_roads", "africa_wb_aicd_road_attributes", "br_antt_sat_volume_speed", "ca_statcan_nrn", "de_bast_svz_2021", "fi_digiroad_nopeusrajoitus", "jp_jartic_traffic_regulations", "jp_mlit_road_census_2021", "pe_sutran_speed_cameras"), ""),
    # a copy that somebody else made: data.gouv.fr or the Internet Archive
    **dict.fromkeys(("fr_aude_trafics", "fr_eure_et_loir_trafics", "fr_isere_trafics", "fr_mayenne_limitations", "fr_mayenne_trafics", "fr_toulouse_zones_30", "th_drr_aadt"), ""),
    # an address with a signature in it
    "fr_loiret_trafics": "", "nl_fl_verkeersintensiteiten": ""}
SECRET = r"[?&;](api_?key|key|token|access_token|sig|signature|password|pwd|subscription-key)="


def frequency(rec):
    text = str(rec.get("cadence"))
    for rx, word in FREQUENCY:
        if re.search(rx, text, re.I):
            return word
    raise SystemExit(f"{rec['id']}: no plain word yet for the cadence {text!r}; add it to FREQUENCY in website/figures.py")


def formats(rec):
    """Short names of the formats in the catalogue's text, without addresses and remarks on other data sets."""
    text = re.sub(r"https?://\S+", "", str(rec.get("format") or "")).split("; the road register")[0].split("Parquet made by")[0].replace("_", " ")
    found = [name for name, rx in FORMATS if re.search(rx, text, re.I)]
    return ", ".join(found or (["ZIP"] if re.search(r"\bzip\b", text) else []))


def updated(i, rec, entry):
    """Day, month or nothing: the publisher's date of the data or its record. A year alone is the year of the values, not a date.
    Where the catalogue has none, the date that the service itself gave when the data was fetched."""
    if i in UPDATED: return UPDATED[i]
    if rec.get("updated") is None: return entry["modified"] if entry["modified"] <= entry["fetched_on"] else ""
    found = re.findall(r"\b(?:19|20)\d\d-(?:0[1-9]|1[0-2])(?:-\d\d)?\b", str(rec["updated"]))
    return found[-1] if found and found[-1] <= entry["fetched_on"] else ""  # a service that says the day on which it is asked, and that day began earlier there


def candidate(i, rec):
    """The address of the publisher's own file or service, or nothing where there is none to show. Not yet tested."""
    url = DOWNLOAD[i] if i in DOWNLOAD else str(rec.get("data_url") or "")
    url = re.sub(r"(/(?:Feature|Map)Server/\d+)/query(\?.*)?$", r"\1", url)  # the page of the layer, not a question to it
    url = re.sub(r"&(count|startIndex)=\d+", "", url)
    if re.search(r"/resource/\w{4}-\w{4}\.\w+\?", url): url = re.sub(r"[?&]\$(select|order|limit)=[^&]*", "", url)  # the whole table, and not our choice of columns
    if re.search(r"\s|<|" + SECRET, url, re.I):
        raise SystemExit(f"{i}: {url!r} is no plain address; add the right one, or none, to DOWNLOAD in website/figures.py")
    return "" if url == rec["landing_url"] else url


def tested():
    """What website/links.py --downloads found: {id: {url, answers, said, tested_on}}."""
    path = HERE / "downloads.json"
    return json.loads(path.read_text()) if path.exists() else {}


def beside_osm():
    """Speed limits of agencies beside those of OpenStreetMap: {place: {name, in, a: figures on all roads, m: on main roads}}. The credit stands at the foot of the page.
    Figures: [km of road, km with both, only from an agency, only in OpenStreetMap, km where two values can be compared, % of those with the same value, % at most 10 km/h apart]; the last two are null under 100 km compared.
    osm_comparison.json comes from the map (coverage_map/README.md) and explains its fields. Neither filled-in nor general limits count as an agency's."""
    file = json.loads((HERE / "osm_comparison.json").read_text(encoding="utf-8"))
    of = lambda p: [p[x] for x in ("roads_km", "both_km", "only_agency_km", "only_osm_km")] + [p.get(x) for x in ("compared_km", "same_pct", "within_10_pct")]
    return {k: {"name": p["name"], "in": p.get("in", ""), "a": of(p["all"]), "m": of(p["main"])} for k, p in file["places"].items()}


def our_files():
    """Our own tables, {edition, checked_on, checked_at, files: {id: [...]}}, or None: the switch is off. website/our_files.py turns it on and off. The file has paths, and what comes from here has addresses."""
    path = HERE / "our_files.json"
    if not path.exists():
        return None
    ours, at = json.loads(path.read_text(encoding="utf-8")), lambda path: f"{hosting.BASE}/{path}"
    return ours | {"combined": at(ours["combined"]) if ours.get("combined") else "", "readme": at(ours["readme"]), "index": at(ours["index"]), "papers": {i: at(p) for i, p in ours["papers"].items()}, "files": {i: [f | {"url": at(f["path"])} for f in fs] for i, fs in ours["files"].items()}}


def example():
    """The query over the index on the page, for the release that is online: releases up to 2026-12-26.0 call the column `theme`."""
    ours = our_files()
    return (HERE / "example.sql").read_text(encoding="utf-8").strip().replace("{{base}}", hosting.BASE).replace("{{release}}", ours["edition"]).replace("{{type}}", ours.get("type_column", "theme"))


def attribute_words(columns):
    if unknown := sorted(set(columns) - set(COLUMNS)): raise SystemExit(f"no plain word yet for {', '.join(unknown)}; add it to COLUMNS in website/figures.py")
    return ", ".join(w for c, w in COLUMNS.items() if w and c in columns)


def sources(ok):
    cat, out, seen = provenance.catalogue(REPO), [], tested()
    switch = our_files() or {"files": {}}
    ours, papers, faults, has = (switch.get(k, {}) for k in ("files", "papers", "faults", "attributes"))
    unnamed = lambda t: re.sub(r" `(\w+)`", lambda m: "" if m[1] in cat and m[1] not in ok else m[0], t)  # a note may name a source that is not on the page: nobody could find it there
    faults = {i: {a: unnamed(t) for a, t in by.items()} for i, by in faults.items()}
    for i, e in ok.items():
        config = provenance.config(REPO / "pipelines" / f"{i}.yaml")
        rec, _ = provenance.records_of(config, cat)
        lic, held = rec["license"], collections.defaultdict(lambda: {"km": 0, "rows": 0})
        for t, n in ((t, n) for t, n in e["tables"].items() if n["rows"]):
            for k in n:
                held[TABLE[t]][k] += n[k]
        if i in EACH_ONCE:
            if held["attributes"]["km"] != EACH_ONCE[i][0]: raise SystemExit(f"{i}: the snapshot has new km; measure again or take it out of EACH_ONCE in website/figures.py")
            held["attributes"]["km"] = EACH_ONCE[i][1]
        url, test = candidate(i, rec), seen.get(i, {})
        areas = sorted({x for y in (*e["areas"], *ALSO_IN.get(i, ())) for a in (PART_OF.get(y, y),) for x in (a.partition("-")[0], a)})
        out.append({"id": i, "title": rec["name"], "publisher": rec["publisher"], "region": rec["region"].split("; ")[0].replace("catalogue", "catalog"), "areas": areas,
                    "holds": dict(held), "year": year_of(e, rec), "of_values": bool(e.get("years")) or rec["id"] in YEAR, "link": rec["landing_url"], "credit": credit(rec), "asked": lic["attribution_required"] != "no", "conditions": provenance.american(lic.get("other_conditions") or ""), "warranty_page": disclaimers.page_of(REPO, rec["id"]) or "", "licence": lic["name"], "licence_link": LICENCE_LINK.get(i, lic["url"]), **license_use.facts(rec["id"], lic["spdx"]),
                    "download": url if url and test.get("url") == url and test["answers"] else "", "pulled": e["fetched_on"], "updated": updated(i, rec, e), "frequency": frequency(rec), "terms_checked": str(lic["read_on"]),
                    "format": formats(rec), "kinds": {} if i in OUR_READING else e["kinds"], "tests": e["tests"], "origin": OUR_READING.get(i) or (rec.get("origin_of_values") or {}).get("page", ""), "ours": ours.get(i, []), "papers": papers.get(i, ""), "faults": faults.get(i, {}), "has": attribute_words(has.get(i, [])), "columns": has.get(i, []), "kept": e.get("kept"), "records": e["records"], "files": read_from(config)})
    return out


def read_from(config):
    """The files and layers that a pipeline reads, by their addresses. What a query asks of a layer does not matter, which layer it asks does. `by_hand` is a page with many files, not a file."""
    found = re.findall(r'(?:https?|file)://[^"\s\\]+', json.dumps([{k: v for k, v in (config.get("fetch") or {}).items() if k != "by_hand"}, config.get("areas")], default=str))
    return {url.partition("?")[0] + "".join(sorted(re.findall(r"(?i)[?&](?:typenames?|layers?)=[^&]+", url))) for url in found}


def same_source(a, b):
    """The rule by which two of our data sets are one entry on the page: the same agency, license and credit line, and either the same downloaded file, or the same info page and values up to the same year."""
    alike = all(a[k] == b[k] for k in ("publisher", "licence", "licence_link", "credit", "asked"))
    return alike and bool(a["files"] & b["files"] or a["link"] == b["link"] and a["year"][-4:] == b["year"][-4:])


def beginning(texts):
    """What all titles begin with, cut at the end of a word: "Road Inventory 2025" from "Road Inventory 2025" and "Road Inventory 2025: lanes, surface". Nothing where that is not a name of its own."""
    first = os.path.commonprefix(texts)
    if first in texts: return first
    while first and any(re.match(r"\w", t[len(first):]) for t in texts) and re.search(r"\w$", first): first = first[:-1]
    first = re.sub(r"( (of|with|on|for|and|as|in|the))+$", "", re.sub(r"[\s,:;(-]+$", "", first))
    return first if len(first.split()) > 1 else ""


ORDER = ("limits", "volumes", "observed", "attributes")


def entries(src):
    """The list on the page: [{id, parts}], the parts being our data sets of one source, limits first, in the order of `src`. The entry has the id of its first part; the other ids lead to it too."""
    group = {s["id"]: [s] for s in src}
    for a, b in itertools.combinations(src, 2):
        if group[a["id"]] is not group[b["id"]] and same_source(a, b):
            group[a["id"]] += group[b["id"]]
            for s in group[b["id"]]: group[s["id"]] = group[a["id"]]
    out, seen = [], set()
    for s in src:
        if s["id"] in seen: continue
        parts = sorted(group[s["id"]], key=lambda x: min(map(ORDER.index, x["holds"])))
        seen |= {x["id"] for x in parts}
        out.append({"id": parts[0]["id"], "parts": parts})
    return out


THEME = {"limits": ("speed_limits", "speed_limit_areas"), "volumes": ("traffic",), "observed": ("observed_speeds",), "attributes": ("road_attributes",)}  # the kinds of our files that hold a kind of data
IN_COLUMNS = {"surface": ("surface",), "lanes": ("lane_count", "lane_count_forward", "lane_count_backward", "lane_count_one_direction"), "width": ("road_width_m", "paved_width_m", "carriageway_width_m", "width_unspecified_m")}


def not_in_download(parts):
    """The kinds of data that an entry shows and none of its downloads has: ["volumes", "surface", ...]. parts: from sources(), with `road` from on_the_road()."""
    files = {f["theme"] for s in parts for f in s["ours"]}
    gone = [t for t in ORDER if any(t in s["holds"] for s in parts) and not files & set(THEME[t])]
    columns = {c for s in parts for c in s["columns"]}
    return gone + [t for t in ROAD_THEMES if any((x := s["road"].get(t)) and (x["real"] or x["default"]) and not (x["extra"] and s["ours"]) for s in parts) and not columns & set(IN_COLUMNS[t])]


# Tables of attributes with a row for each kind of value, so that a stretch of road is in several rows. The snapshot adds the rows up; the page shows the km of road, each stretch once.
# {source: (km in the snapshot, km of road)}. The km of road are `km_once` in the index of the edition of 2026-12-24. The snapshot counts tables converted since then once by itself
EACH_ONCE = {"no_nvdb_attributes": (317999, 248908), "fi_digiroad_attributes": (709231, 511546)}
WIDTH_TWICE = {"sk_ssc_road_attributes"}  # the width stands in two rows of a stretch, so the note in attributes.csv has it twice; its column `km` has each road once


def on_the_road(records):
    """What one source holds of surface, lanes and width: {theme: {class: km with a value, places: {codes}, extra: its table has it only in the column `extra`}}. The km are those of the source itself, also where another source counts for the same road."""
    out = {}
    for r in attribute_rows(set(records)):
        x = out.setdefault(r["theme"], {"real": 0, "default": 0, "class": 0, "track": 0, "places": set(), "extra": False})
        x["real" if r["class"] in coverage.REAL else r["class"]] += int(r["km"]) if r["theme"] == "width" and r["source"] in WIDTH_TWICE else int(re.match(r"([\d,]+) km with a value", r["note"])[1].replace(",", ""))
        x["places"] |= {r["country"], r["area"]}
        x["extra"] |= "from `extra` of" in r["note"]
    return out
