"""Build the coverage tables in COVERAGE.md from areas/coverage.csv, areas/attributes.csv (made by areas/attribute_measure.py) and areas/road_totals.csv.

uv run --with pyyaml python areas/coverage.py          print the tables
uv run --with pyyaml python areas/coverage.py --write  put them into COVERAGE.md; needed after a change of areas/, sources/ or the km. check.py says when
"""
import collections, csv, functools, pathlib, re, sys
import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.append(str(ROOT))
from rst import general_limits  # noqa: E402
START_3, END_3 = "<!-- attribute tables: made by areas/coverage.py, do not edit -->", "<!-- end of attribute tables -->"
START, END = "<!-- coverage tables: made by areas/coverage.py, do not edit -->", "<!-- end of coverage tables -->"
BASIS = {"measured": "", "sampled": " s", "extrapolated": " e", "read": " r", "reach": " l", "guess": " g"}  # letters used in the tables
REAL = ("set", "inferred", "mixed", "official")
CONTINENTS = ["North America", "South America", "Europe", "Africa", "Asia", "Oceania"]


def rows(name):
    with open(ROOT / "areas" / name, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


@functools.cache
def records():
    return {r["id"]: r for p in ROOT.glob("sources/*.yaml") for r in yaml.safe_load(p.read_text()) or []}


@functools.cache
def access_blocked():
    """Sources that every plan using them marks as blocked."""
    seen = collections.defaultdict(set)
    for p in ROOT.glob("areas/*.yaml"):
        for a in yaml.safe_load(p.read_text()) or []:
            for t in a.get("themes", {}).values():
                for s in ([dict(t["primary"], status=t["status"])] if t.get("primary") else []) + (t.get("fill") or []):
                    seen[s["id"]].add(s["status"])
    return {i for i, s in seen.items() if s == {"blocked"}}


def state(rec, blocked):
    """open: can be published now. apart: open, but share-alike, so not republished. later: needs an answer or a login. held: needs a decision."""
    lic = rec["license"]
    if lic["redistribute"] in ("no", "non_commercial"): return "never"
    if lic.get("hold"): return "held"
    if lic["redistribute"] == "unclear" or rec["id"] in blocked or str(lic.get("how") or "").startswith("first reading only"): return "later"
    return "apart" if lic["redistribute"] == "share_alike" else "open"


def km_by_basis(led):
    s = collections.Counter()
    for r in led: s[r["basis"]] += int(r["km"] or 0)
    return s


def cell(led):
    """Every method on its own: 785,098 + 34,245 s"""
    s = km_by_basis(led)
    return " + ".join(f"{s[b]:,}{m}" for b, m in BASIS.items() if s[b]) or ("yes, km unknown" if led else "")


def later(led):
    real, other = cell([r for r in led if r["class"] in REAL]), cell([r for r in led if r["class"] not in REAL])
    return "; ".join(x for x in (real, f"default or modelled {other}" if other else "") if x)


def covered(led, total):
    """Km that count towards a share, capped at the road total: measured only, and with the estimates. Sign reach never counts."""
    s = km_by_basis(led); s.pop("reach", None)
    return min(s["measured"], total), min(sum(s.values()), total)


def share(m, e, total):
    f = lambda v: "0" if not v else "<1%" if 100 * v / total < 1 else f"{100 * v / total:.0f}%"
    if not e: return ""
    return f"{f(e)} estimated" if not m else f(m) if f(m) == f(e) else f"{f(m)}, {f(e)} with estimates"


def as_switched(led):
    """The rows of coverage.csv as LIVE in rst/general_limits.py has them. With `left_out` the km of HPMS 2025 and 2024 that may be only the general limit move from the real limits to the defaults, but for those
    that another open source has too: they count there."""
    if not general_limits.live() or general_limits.LIVE != "left_out": return led
    move, out = collections.Counter(), []
    for (source, state), (km, elsewhere) in general_limits.effect().items(): move[source, "US" if source == "us_fhwa_hpms_2025" else state] += km - elsewhere
    for r in led:
        km = move.pop((r["source"], r["area"]), 0) if (r["theme"], r["class"]) == ("limits", "mixed") else 0
        if km and km > int(r["km"]): raise SystemExit(f"{r['source']} {r['area']}: {km:,} km may be the general limit, of {r['km']}; run areas/general_limits_effect.py again")
        out.append(r | {"km": str(int(r["km"]) - km)} if km else r)
        if km: out.append(r | {"class": "default", "km": str(km), "note": "may be only the general limit of the state's law, flag may_be_general_limit (areas/general_limits_effect.csv)"})
    if any(move.values()): raise SystemExit(f"no line in coverage.csv for {[k for k, v in move.items() if v]}")
    return out


def load(file="coverage.csv"):
    recs, blocked = records(), access_blocked()
    led = as_switched(rows(file)) if file == "coverage.csv" else rows(file)
    for r in led: r["state"] = state(recs[r["source"]], blocked)
    return led, rows("road_totals.csv")


HEAD = ["Roads, km", "Limits, real, open", "Share", "Limits, only default or modelled, open", "Limits, more after an answer or a login",
        "Volumes, official, open", "Share", "Volumes, only modelled, open", "Volumes, more after an answer or a login"]
line = lambda c: "| " + " | ".join(str(x) for x in c) + " |"


def cells(led, shares):
    out = []
    for th in ("limits", "volumes"):
        x = [r for r in led if r["theme"] == th]; now = [r for r in x if r["state"] == "open"]
        out += [cell([r for r in now if r["class"] in REAL]), shares[th], cell([r for r in now if r["class"] not in REAL]), later([r for r in x if r["state"] == "later"])]
    return out


def tables():
    led, totals = load()
    by = collections.defaultdict(list)
    for r in led: by[r["country"]].append(r)
    out, detail, world = [line(["Continent", *HEAD]), "|---|" + "--:|" * len(HEAD)], [], collections.Counter()
    for c in CONTINENTS:
        t = sorted((r for r in totals if r["continent"] == c), key=lambda r: -int(r["km"])); rest = [r for r in t if r["country"] not in by]
        detail += ["", f"**{c}**", "", line(["Country", *HEAD]), "|---|" + "--:|" * len(HEAD)]
        cont = collections.Counter(km=sum(int(r["km"]) for r in t))
        for r in t:
            if r in rest: continue
            km, sh = int(r["km"]), {}
            for th in ("limits", "volumes"):
                m, e = covered([x for x in by[r["country"]] if x["theme"] == th and x["state"] == "open" and x["class"] in REAL], km)
                sh[th] = share(m, e, km); cont[th, 0] += m; cont[th, 1] += e
            detail.append(line([r["name"], f"{km:,} ({r['year'] or 'no year'})", *cells(by[r["country"]], sh)]))
        if rest: detail.append(line([f"{len(rest)} others", f"{sum(int(r['km']) for r in rest):,}", *[""] * 8]))
        world.update(cont)
        x = [r for k in t for r in by.get(k["country"], [])]
        out.append(line([c, f"{cont['km']:,}", *cells(x, {th: share(cont[th, 0], cont[th, 1], cont["km"]) for th in ("limits", "volumes")})]))
    f = lambda th: f"**{100 * world[th, 0] / world['km']:.1f}%, {100 * world[th, 1] / world['km']:.1f}% with estimates**"
    out.append(line(["**World**", f"{world['km']:,}", *cells(led, {th: f(th) for th in ("limits", "volumes")})]))
    names = {r["country"]: r["name"] for r in totals}
    for s, text in (("apart", "Open but share-alike, so not republished (DECISIONS.md, 3), and not in the tables"), ("held", "Held for a decision, and not in the tables")):
        x = [r for r in led if r["state"] == s]
        if x: out += ["", f"{text}: " + "; ".join(f"{names[r['country']]} {r['theme']} `{r['source']}` {cell([r])}" for r in x) + "."]
    return "\n".join(out), "\n".join(detail).strip()


def short_answer():
    """The two sentences at the top of COVERAGE.md: shares of the world now, and with every question answered and the logins opened."""
    led, totals = load(); world = sum(int(r["km"]) for r in totals)
    def pct(th, states):
        c = [covered([x for x in led if x["country"] == r["country"] and x["theme"] == th and x["state"] in states and x["class"] in REAL], int(r["km"])) for r in totals]
        return [f"{100 * sum(x[i] for x in c) / world:.1f}%" for i in (0, 1)]
    (a, b), (c, d) = pct("limits", ("open",)), pct("volumes", ("open",))
    (e, g), (h, i) = pct("limits", ("open", "later")), pct("volumes", ("open", "later"))
    return (f"**Short answer.** Measured km of open, real speed limits reach {a} of the world's listed road length, and {b} with estimates. Official traffic volumes reach "
            f"{c}, and {d} with estimates. If every open question were answered with yes and the logins opened, that would be {e} ({g} with estimates) for limits and {h} ({i}) for volumes.")


def real_km():
    """The line under "How to read the figures": measured km of limits that are open, set by the authority and not told apart."""
    led, _ = load(); km = lambda c: km_by_basis([r for r in led if r["theme"] == "limits" and r["state"] == "open" and r["class"] == c])["measured"]
    return (f"- **Real** limits are set or posted by the road authority ({km('set'):,} km of the measured total) or come from a source that does not tell posted "
            f"from statutory ones ({km('inferred') + km('mixed'):,} km).")


def inferred_km():
    """The line after it: the part of the last figure whose value is no general limit there, by place."""
    led, _ = load(); x = [r for r in led if r["theme"] == "limits" and r["state"] == "open" and r["class"] == "inferred"]
    by = collections.Counter()
    for r in x: by[r["area"]] += int(r["km"])
    return (f"- **Set by inference** (class `inferred`): of the {sum(int(r['km']) for r in led if r['theme'] == 'limits' and r['state'] == 'open' and r['class'] in ('inferred', 'mixed') and r['basis'] == 'measured'):,} km "
            f"not told apart, {km_by_basis(x)['measured']:,} km have a value that is no general limit there (`areas/general_limits.csv`, flag `differs_from_general_limit`), so somebody must have set it: "
            + ", ".join(f"{a} {n:,}" for a, n in by.most_common()) + ". The publisher does not say so. Without the flag a limit may still be set.")


def general_km():
    """The line after that: limits with the value of the general rule, in places where some of them may have been set all the same."""
    led, _ = load(); by = collections.Counter()
    for r in led:
        if r["theme"] == "limits" and r["state"] == "open" and r["class"] == "default" and re.search("flag (?:may_be_general_limit|general_limit_likely)", r["note"]): by[r["area"]] += int(r["km"])
    beside = "" if general_limits.LIVE != "beside" else f" {general_limits.sentence(sum(km for km, _ in general_limits.effect().values()))} These (HPMS 2025 and 2024) are among the real ones all the same."
    return (f"- **May be the general limit** (class `default`, so not among the real ones): {sum(by.values()):,} km have the value that the law gives such a road where nobody set another one, and nothing says for the single road whether somebody did "
            f"(flags `general_limit_likely` and `may_be_general_limit`): " + ", ".join(f"{a} {n:,}" for a, n in by.most_common()) + ". Some of them are on a sign." + beside)


def converted(source):
    """A pipeline exists and was run: one that waits for its data says PREPARED in its first comment. Two pipelines make more than one source."""
    one = "africa_wb_aicd_roads" if source.endswith("_wb_aicd_roads") else source.removesuffix("_traffic") if source.startswith("us_fhwa_hpms") else source
    return any(p.exists() and "PREPARED" not in p.read_text().split("\nid:")[0] for p in (ROOT / "pipelines" / f"{x}.yaml" for x in (one, source)))


def waiting(source):
    """A pipeline is ready, but a person has to download the file, or the publisher has to finish it. Neither is work for a script."""
    p = ROOT / "pipelines" / f"{source}.yaml"
    return p.exists() and not converted(source)


def to_convert(least=300):
    """Open sources that count in the tables and have not been converted, by km: first those without a pipeline, then those whose pipeline waits for its data."""
    led, totals = load(); names = {r["country"]: r["name"] for r in totals}
    by = collections.defaultdict(list)
    for r in led:
        if r["state"] in ("open", "apart") and not converted(r["source"]): by[r["source"], r["country"], r["theme"]].append(r)
    x = sorted(by.items(), key=lambda kv: -sum(int(r["km"] or 0) for r in kv[1])); km = lambda v: sum(int(r["km"] or 0) for r in v)
    def table(x):
        out = [line(["Source", "Country", "Theme", "New km", "Remark"]), "|---|---|---|--:|---|"]
        out += [line([f"`{s}`", names.get(c, c), th, cell(v), "only default or modelled" if all(r["class"] not in REAL for r in v) else ""]) for (s, c, th), v in x if km(v) >= least]
        return "\n".join(out) + f"\n\n{sum(km(v) < least for _, v in x)} more have less than {least} km or no known length."
    return (table([kv for kv in x if not waiting(kv[0][0])])
            + "\n\n**Pipeline ready, waiting for its data.** Most need a person to download a file, because the host closes it to scripts (`areas/browser_pages.csv`); "
              "the first comment in each `pipelines/<source>.yaml` says what it waits for.\n\n" + table([kv for kv in x if waiting(kv[0][0])]))


ATTRIBUTES = ("surface", "lanes", "width")
ATTRIBUTE_HEAD = ["Roads, km"] + [f"{a.capitalize()}{x}" for a in ATTRIBUTES for x in (", real, open", ", share", ", only filled in by a rule, open")] + ["Width, only as a class, open"]
ONE_LANE_ONLY = ("AU-NSW", "AU-ACT")  # the publisher gives a number of lanes only where it is one


def attribute_cells(led, km, shares=None):
    """Surface, lanes and width of one place: real km, their share of its roads, and km whose value a rule filled in."""
    out, share_of = [], {}
    for a in ATTRIBUTES:
        x = [r for r in led if r["theme"] == a and r["state"] == "open" and r["class"] != "ramp"]; real = [r for r in x if r["class"] in REAL]
        share_of[a] = covered(real, km)[0]; got = shares[a] if shares else share_of[a]
        out += [cell(real), share(got, got, km) if cell(real) else "", cell([r for r in x if r["class"] == "default"])]
    return [*out, cell([r for r in led if r["state"] == "open" and r["class"] == "class"])], share_of


def attribute_tables():
    """The third table: surface, lanes and width by continent, country and US state, with its warnings."""
    led, totals = load("attributes.csv"); by, dash = collections.defaultdict(list), "|---|" + "--:|" * len(ATTRIBUTE_HEAD)
    for r in led: by[r["country"]].append(r)
    out, detail, world, all_km = [line(["Continent", *ATTRIBUTE_HEAD]), dash], [line(["Country", *ATTRIBUTE_HEAD]), dash], collections.Counter(), sum(int(r["km"]) for r in totals)
    for c in CONTINENTS:
        here = [r for r in totals if r["continent"] == c]; km = sum(int(r["km"]) for r in here); sums = collections.Counter()
        for r in sorted(here, key=lambda r: -int(r["km"])):
            cells_, got = attribute_cells(by.get(r["country"], []), int(r["km"])); sums.update(got)
            if any(cells_): detail.append(line([r["name"], f"{int(r['km']):,}", *cells_]))
        world.update(sums); out.append(line([c, f"{km:,}", *attribute_cells([x for r in here for x in by.get(r["country"], [])], km, sums)[0]]))
    whole = attribute_cells(led, all_km, world)[0]
    for i, a in enumerate(ATTRIBUTES): whole[3 * i + 1] = f"**{100 * world[a] / all_km:.1f}%**"
    out.append(line(["**World**", f"{all_km:,}", *whole]))
    km_of = lambda x, a: sum(int(r["km"]) for r in x if r["theme"] == a); one = [r for r in led if r["area"] in ONE_LANE_ONLY and r["state"] == "open" and r["class"] in REAL]
    now = [r for r in led if r["state"] == "open"]; filled = [r for r in now if r["class"] == "default"]; ramps = [r for r in now if r["class"] == "ramp"]; names = {r["country"]: r["name"] for r in totals}
    three = lambda x: ", ".join(f"{a} {km_of(x, a):,} km" for a in ATTRIBUTES)
    warn = [f"- **Filled in by a rule**: {three(filled)}. One value on 99% of a road class in an area, the publisher's own default, or a rule that its figures show (two lanes on Germany's undivided roads, also where they are 3 m wide). It may be right, but nobody can tell, so it is in no share.",
            f"- **Lanes only where there is one**: New South Wales and the Australian Capital Territory give a number only for roads of one lane; {km_of(one, 'lanes'):,} km of the real lanes are such. For wider roads there is no number, so an average or a map of them would mislead.",
            f"- **Width only as a class**: {km_of([r for r in now if r['class'] == 'class'], 'width'):,} km, such as \"3.5 to 7 m\", where no source has a width in meters. In no share.",
            f"- **Ramps** are in no figure above: {three(ramps)}."]
    if tracks := [r for r in now if r["class"] == "track"]: warn.append("- **Only tracks and minor roads**, in no figure above: " + "; ".join(f"{names[r['country']]} {r['theme']} {int(r['km']):,} km (`{r['source']}`)" for r in tracks) + ". Nothing there on the numbered roads and the streets.")
    own, wider = {}, []  # the roads our sources hold in a country: the longest of the three attributes, real and filled in
    real_km = lambda c, a: km_of([y for y in by.get(c, []) if y["state"] == "open" and y["class"] in REAL], a)
    for r in totals:
        c, listed = r["country"], int(r["km"]); x = [y for y in by.get(c, []) if y["state"] == "open" and y["class"] not in ("ramp", "track")]; o = own[c] = max(listed, *(km_of(x, a) for a in ATTRIBUTES))
        if o > 1.05 * listed: wider.append((o - listed, f"{r['name']} (" + ", ".join(f"{a} {share(real_km(c, a), real_km(c, a), o) or 0}" for a in ATTRIBUTES if km_of(x, a)) + f" of {o:,} km)"))
    strict = {a: sum(real_km(r["country"], a) / own[r["country"]] * int(r["km"]) for r in totals) / all_km for a in ATTRIBUTES}
    warn.append("- **Shares that are too high**: some sources hold tracks and private roads that the listed length leaves out. Of all the roads of our sources there, a real value stands on: " + "; ".join(t for _, t in sorted(wider, reverse=True)) + ". Counted so, the world's shares would be " + ", ".join(f"{a} {100 * strict[a]:.1f}%" for a in ATTRIBUTES) + ".")
    for s, text in (("apart", "Open but share-alike, so not republished (DECISIONS.md, 3); km beyond the open real values"), ("held", "Held for a decision; km beyond the open real values")):
        x = collections.defaultdict(list)
        for r in led:
            if r["state"] == s and r["class"] != "ramp": x[r["source"]].append(r)
        if x: warn.append(f"- {text}: " + "; ".join(f"{names[v[0]['country']]} `{k}` " + ", ".join(f"{a} {km_of(v, a):,}" for a in ATTRIBUTES if km_of(v, a)) for k, v in sorted(x.items(), key=lambda kv: -sum(int(r["km"]) for r in kv[1]))) + ".")
    with open(ROOT / "handback/us-local-states.csv", newline="", encoding="utf-8") as f: states = {f"US-{r['state']}": (r["name"], int(r["road_km"])) for r in csv.DictReader(f)}  # as website/figures.py
    us = collections.defaultdict(list)
    for r in by["US"]: us[r["area"]].append(r)
    table = [line(["State", *ATTRIBUTE_HEAD]), dash] + [line([n, f"{km:,}", *attribute_cells(us.get(k, []), km)[0]]) for k, (n, km) in sorted(states.items(), key=lambda kv: -kv[1][1])]
    return "\n".join([*out, "", *warn]), "\n".join(detail), "\n".join(table)


def attribute_block():
    a, b, c = attribute_tables()
    return f"{START_3}\n\n{a}\n\n### Surface, lanes and width by country\n\n{b}\n\n### Surface, lanes and width by US state\n\nRoad length of the states: FHWA, Highway Statistics 2022, table HM-20 (`handback/us-local-states.csv`). Puerto Rico is empty because the lines of its HPMS table are OpenStreetMap's, whose license is not that of the table (`rst/release_known.yaml`).\n\n{c}\n\n{END_3}"


def block():
    a, b = tables()
    return f"{START}\n\n{a}\n\n### By country\n\n{b}\n\n{END}"


def page(t):
    """COVERAGE.md with every part that is made here; the text itself if it is current."""
    t = re.sub(re.escape(START) + ".*" + re.escape(END), lambda _: block(), t, flags=re.S)
    t = re.sub(re.escape(START_3) + ".*" + re.escape(END_3), lambda _: attribute_block(), t, flags=re.S)
    t = re.sub(r"(<!-- to convert: made by areas/coverage.py, do not edit -->).*?(<!-- end to convert -->)", lambda m: f"{m[1]}\n\n{to_convert()}\n\n{m[2]}", t, flags=re.S)
    t = re.sub(r"- \*\*Real\*\* limits are set or posted.*?\([\d,]+ km\)\.", lambda _: real_km(), t, flags=re.S)
    t = re.sub(r"(- \*\*Set by inference\*\*[^\n]*)(\n- \*\*May be the general limit\*\*[^\n]*)?", lambda _: inferred_km() + "\n" + general_km(), t)
    return re.sub(r"\*\*Short answer\.\*\*.*?for volumes\.", lambda _: short_answer(), t, count=1, flags=re.S)


if __name__ == "__main__":
    if "--write" in sys.argv:
        p = ROOT / "COVERAGE.md"; p.write_text(page(p.read_text()))
    else: print(block() + "\n\n" + attribute_block())
