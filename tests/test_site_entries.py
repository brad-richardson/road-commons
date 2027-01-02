"""The Regions view: which data sets are one source on the page, the figures of each attribute, the road total, and the comparison with OpenStreetMap."""
import json, pathlib, re, sys

SITE = pathlib.Path(__file__).resolve().parent.parent / "website"
sys.path.insert(0, str(SITE))
import build, edition, figures as F, private_text  # noqa: E402


def source(i, **more):
    return {"id": i, "publisher": "Agency", "licence": "CC BY 4.0", "licence_link": "https://l", "credit": "© Agency", "asked": True, "files": {f"https://x/{i}"}, "link": "https://info", "year": "2025", "holds": {"limits": {}}} | more


def test_the_rule_for_one_source():
    a = source("a")
    assert F.same_source(a, source("b"))  # the same info page and year
    assert F.same_source(a, source("b", year="2019 to 2025"))
    assert not F.same_source(a, source("b", year="2024"))
    assert F.same_source(a, source("b", year="2024", link="https://other", files={"https://x/a"}))  # the same file
    assert not F.same_source(a, source("b", link="https://other"))
    for k in ("publisher", "licence", "licence_link", "credit"): assert not F.same_source(a, source("b", **{k: "another"})), k
    assert not F.same_source(a, source("b", asked=False))


def test_a_layer_is_a_file_and_a_question_is_not():
    read = lambda url: F.read_from({"fetch": {"url": url}})
    assert read("https://x/wfs?typeNames=a&count=5") == read("https://x/wfs?typeNames=a&count=9") != read("https://x/wfs?typeNames=b")
    assert F.read_from({"fetch": {"by_hand": "https://x/page"}}) == set()


def test_entries_keep_the_order_and_lose_nothing():
    src = [source("attributes", holds={"attributes": {}}), source("other", link="https://other"), source("limits"), source("volumes", holds={"volumes": {}})]
    got = [(x["id"], [s["id"] for s in x["parts"]]) for x in F.entries(src)]
    assert got == [("limits", ["limits", "volumes", "attributes"]), ("other", ["other"])]  # where the longest of its parts stands, limits first


def test_what_the_titles_share():
    assert F.beginning(["Road Inventory 2025", "Road Inventory 2025: lanes"]) == "Road Inventory 2025"
    assert F.beginning(["Road traffic of 2025", "Road traffic of 2024"]) == "Road traffic"
    assert F.beginning(["Roads", "Traffic"]) == ""


def test_every_old_address_leads_to_an_entry():
    page = (SITE / "public/index.html").read_text(encoding="utf-8")
    listed = re.search(r'<ol class="list" id="list">(.*?)</ol>', page, re.S)[1]
    for i in F.included(F.snapshot())[0]: assert listed.count(f'id="{i}"') == 1, i
    assert all(f'id="{x}"' in page for x in ("regions", "places"))


def test_only_values_that_count_are_covered():
    row = lambda theme, sort, km: {"theme": theme, "class": sort, "km": str(km), "basis": "measured", "overlap": "none", "source": sort, "state": "open"}
    got = F.attributes_of([row("surface", "set", 30), row("surface", "default", 20), row("width", "class", 9), row("lanes", "track", 5)], 100)
    assert (got["surface"]["km"], got["surface"]["share"], got["surface"]["other"]) == (30, 0.3, 20)
    assert [(got[t]["km"], got[t]["other"], got[t]["any"]) for t in ("width", "lanes")] == [(0, 0, True)] * 2


def test_the_road_total_is_that_of_the_map():
    km = json.loads(F.COVERAGE_JSON.read_text(encoding="utf-8"))["km"]
    totals = F.road_totals()
    assert all(t["km"] == km[k]["a"] for k, t in totals.items() if k in km and k != "US-PR") and totals["US-PR"]["km"] == km["PR"]["a"]
    assert sum(t["km"] for k, t in totals.items() if k not in km and not k.startswith("US-")) < 300
    assert not set(F.without_total(totals)) & set(totals)


def test_a_share_over_the_total_stops_and_says_so():
    snap = F.snapshot(); ids = F.included(snap)[1]
    _, rows = F.places(snap, ids)
    over = {f"{k} {a}" for k, r in rows.items() for a, (t, *_) in F.ATTRIBUTES.items() if r[t]["km"] > r["road"]}
    assert over and over == {k for k, v in F.remarks(ids, rows).items() if [F.OVER, 0] in v}
    assert all(r[t]["share"] <= 1 for r in rows.values() for t, *_ in F.ATTRIBUTES.values())
    km, one, us = {"XX": {"road": 100} | {t: F.by_place([], 100) for t, *_ in F.ATTRIBUTES.values()}}, F.by_place([{"class": "set", "km": "130", "basis": "measured", "overlap": "none", "source": "x", "state": "open"}], 100), {}
    km["XX"]["surface"] = one; assert F.world(km)["surface"]["km"] == 100  # the world has no more km of a place than its roads


def test_agencies_beside_openstreetmap():
    p = [1000, 100, 50, 250, 100, 86, 92]
    assert build.three(p) == [("40%", 40), ("15%", 15), ("35%", 35)] and [x for x, _ in build.three(p, 1)] == ["40.0%", "15.0%", "35.0%"]
    assert build.apart(p) == (86, 6, 8)
    osm = {"world": {"name": "World", "in": "", "a": p, "m": p}, "XX": {"name": "Small", "in": "", "a": [10, 0, 5, 1, 0, None, None], "m": p}, "XX-A": {"name": "A part", "in": "XX", "a": [100_000, *p[1:]], "m": p}}
    have, agree = build.osm_rows(osm, {"XX": {"name": "Small"}})
    for rows in (have, agree):
        assert re.findall(r'data-k="([^"]+)"', rows) == ["world", "XX", "XX-A"]
        assert '<a href="#XX">Small</a>' in rows and "#XX-A" not in rows and "A part, Small" in rows
    world, small, part = agree.split("</tr>")[:3]
    assert re.findall(r"<td[^>]*>([^<]*)", world) == ["86%", "6%", "8%", "100 km compared"] and re.findall(r"--x:(\d+)", world) == ["86", "6", "8"] and "thin" not in world
    assert "too little for a comparison" in small and "thin" in small and "--x" not in small
    assert "under 1% of its roads" in part and "thin" in part and "--x" not in part


def test_page_js_has_the_same_rules_for_openstreetmap():
    js = (SITE / "public/page.js").read_text(encoding="utf-8")
    assert f"p[4] < {build.THIN} * p[0]" in js and f"at >= {build.FIRST};" in js and f'$$("tbody tr", t.box)[{build.FIRST + 1}]' in js


def test_regions_with_little_are_behind_a_fold():
    js, of = (SITE / "public/page.js").read_text(encoding="utf-8"), lambda name, km, any_=True: {"name": name, "continent": "Asia", F.SHOWN[F.START][0]: {"km": km, "share": km / 1000, "any": any_}}
    assert f"OPEN_FROM = {build.OPEN_FROM};" in js
    for words in ("regions have minimal or no coverage", "with minimal or no coverage", "with fewer km"): assert words in js and words in build.fold_line(0, 2, 2) + build.fold_line(1, 2, 9)
    assert f"many = states ? {build.OPEN_ROWS['North America']} : 6" in js
    asia = lambda rows: re.search(r"<h2>Asia</h2>(.*?)</section>", build.wall(rows, {}))[1]
    codes = lambda x: re.findall(r'<a href="#(\w+)"', x)
    page = asia({"AA": of("A", 9.9), "BB": of("B", 10), "CC": of("C", 0), "DD": of("D", 0, False)})
    stands, fold = page.split('<details class="rest">')
    assert codes(stands) == ["BB"] and codes(fold) == ["AA", "CC", "DD"] and "3 regions with minimal or no coverage" in fold and fold.count("<h3>") == 3
    many = {f"X{i}": of(f"X{i}", 100 + i) for i in range(8)} | {"DD": of("D", 0, False)}
    stands, fold = asia(many).split('<details class="rest">')  # the six with the most km, highest share first
    assert codes(stands) == [f"X{i}" for i in (7, 6, 5, 4, 3, 2)] and codes(fold) == ["X1", "X0", "DD"] and "2 with fewer km, 1 with minimal or no coverage" in fold
    assert "<details" not in asia({"BB": of("B", 10)})  # nothing to fold


def test_the_page_starts_with_one_choice_everywhere_and_does_not_call_it_open_data():
    page, js = ((SITE / x).read_text(encoding="utf-8") for x in ("page.html", "public/page.js"))
    assert 'data-show="{{start}}"' in page and "START = root.dataset.show" in js and build.switch().count(" checked") == 1 and f'value="{F.START}" checked' in build.switch()
    assert f"html:not(.js) .post figcaption>:not(.{F.START}){{display:none}}" in build.attribute_css()
    assert '<div class="versus">' in page.partition('id="regions"')[0]  # the comparison with OpenStreetMap stands on the front page, whatever is chosen
    ours = [one for _, _, one in F.SHOWN.values()] + re.findall(r'"([^"\n]*)"', js)
    assert not [x for x in ours if re.search(r"\bopen (road )?data|\bopen (speed|traffic|surface|lane)", x)]  # OpenStreetMap is open data too


def test_the_row_of_signs_is_one_list_for_the_page_and_for_the_picture():
    page, preview = ((SITE / x).read_text(encoding="utf-8") for x in ("page.html", "preview.py"))
    front = page.partition('id="regions"')[0]
    assert front.count("{{row}}") == 1 and "<details" not in front and front.index("{{world_sign}}") < front.index("{{row}}") < front.index('id="map"') < front.index('class="versus"')
    assert '<div class="row">' in preview and not re.search(r'"NL"', preview)
    first = F.SHOWN[F.START][0]
    rows = {k: {"name": k, first: {"km": 5, "share": 0.5, "any": True}} for k in F.ROW}
    row = build.row(rows)
    assert re.findall(r'<a href="#(\w+)"', row) == list(F.ROW)
    for i, few in enumerate(F.ROW_NARROW):  # each width leaves out more
        assert set(few) < set(F.ROW if not i else F.ROW_NARROW[i - 1])
        left = [k for k, tag in re.findall(r'<a href="#(\w+)"([^>]*)>', row) if not any(f"cut{j}" in tag for j in range(i + 1))]
        assert left == [k for k in F.ROW if k in few]


def test_cities_are_few_and_every_country_has_one():
    text = (SITE / "cities.json").read_text(encoding="utf-8")
    cities, totals = json.loads(text), F.road_totals()
    assert not [k for k, t in totals.items() if k not in cities and t["km"] > 5000 and k not in ("US", "PR")]
    assert len(json.dumps(F.cities(totals), ensure_ascii=False).encode()) <= 15_000


def test_what_may_be_public_of_our_names():
    assert private_text.find("index.html", '"US-TX":"Dallas|Richardson|Waco"') == []
    assert private_text.find("index.html", "Richardson") != []
    assert private_text.find("about.html", private_text.RUN_BY) == private_text.find("docs/about.html in the history", private_text.RUN_BY) == [] and private_text.find("docs/credits.html in the history", private_text.RUN_BY) == []
    assert private_text.find("index.html", private_text.RUN_BY) != [] and private_text.find("credits.html", private_text.RUN_BY) != [] and private_text.find("about.html", private_text.RUN_BY + " Ask Brad.") != []
    assert private_text.find("use.html", "guides/FOR-AGENCIES.md") == [] and private_text.find("use.html", "see AGENCIES.md") != []
    assert private_text.find("sources.csv", "\ufeffid,title,entry\nmy_roads,Roads,my_roads\n", ["my_roads"]) == []
    assert private_text.find("sources.csv", "\ufeffid,title,entry\nmy_roads,of my_roads,my_roads\n", ["my_roads"]) != []


def test_a_new_attribute_is_told_as_a_change():
    ours = {"edition": "e", "files": {}}
    side = lambda world, place: {"ours": ours, "listed": {"a": {}}, "world": world, "places": {"XX": place}, "menu": [], "weight": 1}
    got = list(edition.changes(side({"Speed limits": [1, "1%"]}, {"n": "Old", "r": 9, "l": [1, "1%", 0, 1]}), side({"Speed limits": [1, "1%"], "Surface": [5, "5%"]}, {"name": "New", "road": 9, "l": [1, "1%", 0, 1], **{a: [5, "5%", 0, 1] for a in "vsnw"}})))
    assert ("Surface", "not shown", "5 km, 5%") in got and ("  New, surface", "nothing", "5 km, 5%") in got and not [x for x in got if "limits" in x[0] and x[1] != x[2]]


def one(files, on_map, said=(), areas=("XX",)):
    """one_count() for made places with 100 km of road. files: {place: {letter: (source, km that count, km that do not)}}"""
    theme = {a: t for a, (t, *_) in F.ATTRIBUTES.items()}
    led = [{"country": k[:2], "area": k, "theme": theme[a], "class": c, "km": str(km), "basis": "measured", "overlap": "none", "source": i, "state": "open"} for k, kinds in files.items() for a, (i, *both) in kinds.items() for c, km in zip(("set", "default"), both) if km]
    rows = {k: {"road": 100} | {t: F.by_place([r for r in led if r["area"] == k and r["theme"] == t], 100) for t in theme.values()} for k in {*files, *areas}}
    own = F.one_count(rows, {}, led, set(), {"sources": {}}, on_map, [{"reason": "Why.", "sources": list(said)}])
    return {k: {a: (r[t]["km"], r[t]["other"]) for a, (t, *_) in F.SHOWN.items()} for k, r in rows.items()}, own


def test_a_figure_is_the_count_of_the_map():
    got, own = one({"XX": {"s": ("a", 70, 5), "l": ("a", 0, 30)}}, {"XX": {"sa": 47, "sx": 52, "la": 3, "lx": 20, "ua": 55, "ux": 40, "va": 4}})
    assert got["XX"] == {"u": (55, 40), "l": (0, 23), "v": (0, 0), "s": (47, 52), "n": (0, 0), "w": (0, 0)} and own == {}  # limits: areas/ says that none count; volumes: no source has any, so they lie across the border


def test_a_place_keeps_the_length_of_the_file_where_the_map_cannot_match_it():
    bad, sure = "nz_rca_carriageway_attributes", "se_nvdb_slitlager"
    look = lambda share, found, km=80: one({"XX": {"s": (bad, km * share, 0), "w": (sure, 10, 0)}} if share == 1 else {"XX": {"s": (bad, km * share, 0), "w": (sure, 10, 0)}, "YY": {}}, {"XX": {"sa": found, "wa": 9, "ua": found + 5}}, [bad])
    got, own = look(1, 30); assert got["XX"]["s"] == (80, 0) and got["XX"]["w"] == (9, 0) and got["XX"]["u"] == (80, 0) and own == {"XX s": "Why.", "XX u": "Why."}  # the larger of the two, not 80 + 9
    got, own = look(1, 78); assert got["XX"]["s"] == (78, 0) and own == {}  # the map finds it all the same
    got, own = look(1, 30, km=140); assert got["XX"]["u"] == (100, 0)  # no more than all roads
    got, own = one({"XX": {"s": (bad, 80, 0), "w": (sure, 90, 0)}}, {"XX": {"sa": 30, "wa": 88, "ua": 92}}, [bad])
    assert got["XX"]["u"] == (92, 0) and own == {"XX s": "Why."}
    theme = [{"country": "XX", "area": "XX", "theme": "surface", "class": "set", "basis": "measured", "source": i, "km": km} for i, km in ((bad, 40), (sure, 60))]
    rows = {"XX": {"road": 200} | {t: {"km": 0, "other": 0} for t, *_ in F.ATTRIBUTES.values()} | {"surface": {"km": 100, "other": 0}}}
    assert F.with_own_length(rows, theme, {bad: "Why."}, {}) == {}  # 40% of the length is not a good part of it
    theme[0]["km"] = 60; theme[1]["km"] = 40; assert F.with_own_length(rows, theme, {bad: "Why."}, {}) == {"XX s": "Why."}


def test_the_list_of_sources_that_the_map_cannot_match():
    import pytest, yaml
    said = yaml.safe_load(F.OWN_LENGTH.read_text(encoding="utf-8")); every = [i for g in said for i in g["sources"]]
    assert len(every) == len(set(every)) and len({g["reason"] for g in said}) == len(said)
    for g in said: assert re.fullmatch(r"[a-z][A-Za-z ,]+[a-z]", g["reason"]) and len(g["reason"].split()) < 20, g["reason"]  # it ends a sentence of page.js
    assert set(every) <= F.own_length(F.snapshot()).keys()
    with pytest.raises(SystemExit, match="no_such"): F.own_length({"sources": {}}, [{"reason": "x", "sources": ["no_such"]}])
    with pytest.raises(SystemExit, match="any data"): F.one_count({}, {}, [], set(), {"sources": {}}, {"XX": {"a": 1, "la": 1}})


def test_the_words_of_the_one_count():
    page, short, how, js = ((SITE / x).read_text(encoding="utf-8") for x in ("page.html", "how-we-count.html", "repo/guides/HOW-WE-COUNT.template.md", "public/page.js"))
    for text in (page, short, how, js, (SITE / "build.py").read_text(encoding="utf-8")):
        assert not re.search(r"“or more”|} or more|or more of the world|for each kind(?! of)|, at most|largest of the five|more than our total, which", text)
    assert "This is the length in the agency’s file: ${why}." in js and "said.has(why)" in js and f'ANY = "{F.ANY}"' in js and f'{F.ANY}: "any"' in js
    assert "The figures are what the map finds." in how and "we use the length in the agency’s file and say so" in how and "<details" not in short + how
    assert page.index('<div id="listing">') < page.index("The length of a source is that of the agency’s file") < page.index('id="lengths"')  # inside the list, so that it also stands under a region


def test_the_map_has_any_data_only_with_tiles_that_have_it():
    import map_files
    facts = lambda shown, **more: {"release": "r", "shown": shown, "world": {"a": 9, "m": 4, "sa": 3, **more}, "places": {}}
    listed = next(iter(F.included(F.snapshot())[0])); lines = {f"{listed}/road_attributes": {"km": {"surface_real": 3}, "areas": []}}
    assert map_files.places(facts(["l", "s"]), lines)["shown"] == ["l", "s"]
    assert map_files.places(facts(["u", "l"], ua=5, wa=2, wx=1, wm=1, la=3, lx=4), lines)["km"]["world"] == {"a": 9, "m": 4, "sa": 3, "la": 3, "lx": 4, "wa": 2, "wx": 1, "ua": 5}  # all that one_count() needs
    got = map_files.places(facts(["u", "l", "s"], ua=5), lines); assert got["shown"] == ["u", "l", "s"] and got["km"]["world"]["ua"] == 5
    got = map_files.places(facts(["u", "l", "s"], ua=5), lines | {"not_listed/road_attributes": {"km": {"width_real": 1}, "areas": []}}); assert got["shown"] == ["l", "s"] and "ua" not in got["km"]["world"]  # it stands for all that is drawn
