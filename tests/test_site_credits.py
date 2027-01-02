"""Map credits on credits.html, and the credit in the corner of the online map."""
import pathlib, sys

import pytest

SITE = pathlib.Path(__file__).resolve().parent.parent / "website"
sys.path.insert(0, str(SITE))
import build  # noqa: E402

ROWS = {"FR": {"name": "France"}, "US": {"name": "United States"}}


def source(i, entry=None, areas=("FR",), credit="Ville & Co"): return {"id": i, "records": [f"{i}_record"], "entry": entry or i, "areas": list(areas), "credit": credit, "licence": "CC BY 4.0", "licence_link": "https://by"}


def record(spdx="CC-BY-4.0", alike="no"): return {"license": {"spdx": spdx, "share_alike": alike}}


CAT = {**{i + r: record() for i in "abcd" for r in ("", "_record")}, "oh": record("ODbL-1.0", "yes"), "co": record("CC-BY-SA-4.0", "no")}


def test_one_line_for_each_entry_that_the_map_draws():
    src = [source("a"), source("b", entry="a"), source("c", areas=("US", "US-OH"), credit="Ohio"), source("d", areas=("US", "FR"), credit="Both")]
    got = build.map_credits(src, ROWS, CAT, {"b_record", "c", "d"}, True)
    assert got["map_sources_count"] == "3" and got["map_sources"].count('index.html#a"') == 1 and "Ville &amp; Co</a> (<a href=\"https://by\">CC BY 4.0</a>)" in got["map_sources"]
    assert [x.partition("<")[0] for x in got["map_sources"].split("<h3>")[1:]] == ["France", "United States", "Several countries"]
    assert "index.html#c" not in build.map_credits(src, ROWS, CAT, {"a"}, False)["map_sources"]  # not drawn, so not named


def test_the_build_stops_at_share_alike_and_at_what_the_page_does_not_have():
    with pytest.raises(SystemExit, match="share-alike sources do not go on the map: co, oh"): build.map_credits([source("a"), source("oh")], ROWS, CAT, {"a", "oh", "co"}, True)
    with pytest.raises(SystemExit, match="not on the page: b"): build.map_credits([source("a")], ROWS, CAT, {"a", "b"}, True)


def test_what_is_drawn_comes_from_the_files_of_the_map():
    squares = {"lines": {"l": ["a"], "v": ["b"]}}
    assert build.on_the_map(squares, {"by": {"n": {"c": ["US"]}}}) == {"a", "b", "c"} and build.on_the_map(squares | {"streets": {"sources": ["d"]}}, {"by": {}}) == {"a", "b", "d"}


PAGE = """<!doctype html><meta name="viewport" content="width=device-width, initial-scale=1"><link rel="stylesheet" href="/style.css"><div style="height:%dpx"></div><div id="box" style="position:relative;height:300px"><div class="zoom"><button>+</button></div>%s</div>
<script type="module">import { credited } from "/roads.js"; window.on = {}; credited(document.getElementById("box"), { on: (what, f) => { (window.on[what] ||= []).push(f); } }); window.ready = 1;</script>"""
CREDIT = (SITE / "public/roads.js").read_text(encoding="utf-8"); CREDIT = CREDIT[(a := CREDIT.index('<p class="credit">')):CREDIT.index("</button>", CREDIT.index('class="credit-more"')) + 9]


@pytest.mark.parametrize("wide, high, touch", [(1280, 800, False), (375, 700, True)])
def test_the_credit_is_seen_first_may_fold_and_comes_back(wide, high, touch):
    """The Attribution Guidelines of the OpenStreetMap Foundation: visible without a tap, may fold on the first use of the map or after five seconds, and a button brings it back."""
    api = pytest.importorskip("playwright.sync_api")
    with api.sync_playwright() as p:
        try: browser = p.chromium.launch(channel="chrome")
        except api.Error as e: pytest.skip(f"no Chrome here: {e}")
        def opened(above=0):
            context = browser.new_context(viewport={"width": wide, "height": high}, has_touch=touch, is_mobile=touch); page = context.new_page(); page.clock.install()
            def give(route):
                f = SITE / "public" / route.request.url.removeprefix("http://site/").partition("?")[0]
                route.fulfill(body=PAGE % (above, CREDIT), content_type="text/html") if f == SITE / "public" else route.fulfill(path=f) if f.is_file() else route.fulfill(status=404)
            page.route("**/*", give); page.goto("http://site/"); page.wait_for_function("window.ready"); return page, page.locator(".credit"), page.locator(".credit-more")
        page, credit, more = opened()
        assert credit.is_visible() and [a.get_attribute("href") for a in credit.locator("a").all()] == ["https://www.openstreetmap.org/copyright", "https://docs.overturemaps.org/attribution/", "credits.html#map-credits"]
        box = credit.bounding_box(); assert box["x"] >= 0 and box["x"] + box["width"] <= wide  # nothing is cut off on a phone
        page.wait_for_timeout(200); page.clock.run_for(4000); assert credit.is_visible()
        page.mouse.move(5, 5); page.clock.run_for(1500); assert credit.is_hidden() and more.get_attribute("aria-expanded") == "false"
        more.click(); assert credit.is_visible() and more.get_attribute("aria-expanded") == "true"
        page.clock.run_for(20000); assert credit.is_visible()  # whoever asked for it can read it
        page.mouse.move(5, 5); page.evaluate("window.on.movestart.forEach((f) => f({}))"); assert credit.is_visible()  # the map moved by itself
        page.evaluate("window.on.movestart.forEach((f) => f({ originalEvent: {} }))"); assert credit.is_hidden()
        page, credit, more = opened(above=3000); page.wait_for_timeout(200); page.clock.run_for(20000); assert credit.is_visible()  # it waits until it has been in view
        browser.close()
