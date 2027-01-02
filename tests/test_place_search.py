"""The search field: our regions and sources at once, and below them places from the geocoder, which is played here. The map has no tiles in this test, so the outlines stand in for it, as without WebGL. Needs Chrome, else it is skipped."""
import json, pathlib, subprocess, sys, time, urllib.parse

import pytest

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
from rst import hosting  # noqa: E402

PUBLIC = REPO / "website/public"
place = lambda name, type, country, region, lat, lon: {"name": name, "type": type, "country": country, "lat": lat, "lon": lon, "bbox": [lon, lat, lon, lat], "importance": 0.5} | ({"region": region} if region else {})
KNOWN = {
    "stoneham": [place("Stoneham, MA", "locality", "US", "US-MA", 42.4802635, -71.0993581)],
    "massachusetts": [place("Massachusetts", "region", "US", "US-MA", 42.4, -71.9), place("Massachusetts Bay, MA", "locality", "US", "US-MA", 42.3, -70.7)],
    "paris": [place("Paris, FR-IDF", "locality", "FR", "FR-IDF", 48.8535, 2.3484), place("Paris, TX", "locality", "US", "US-TX", 33.6618, -95.5555), place("Paris, FR-IDF", "county", "FR", "FR-IDF", 48.8589, 2.32)],
    "boston": [place("Boston, MA", "locality", "US", "US-MA", 42.3554, -71.0605), place("Boston, GB-ENG", "locality", "GB", "GB-ENG", 52.977, -0.024)],
    "munich": [place("München, DE-BY", "locality", "DE", "DE-BY", 48.137, 11.575)],
    "massdot": [place("Massa, IT-52", "locality", "IT", "IT-52", 44.02, 10.11)],
    "columbia": [place("Columbia, MO", "locality", "US", "US-MO", 38.95, -92.33)],
    "京都": [place("京都市, JP-26", "locality", "JP", "JP-26", 35.01, 135.77)], "서울": [place("서울특별시, KR-11", "locality", "KR", "KR-11", 37.57, 126.98)],
    "puerto rico": [place("Puerto Rico, CO-CAQ", "locality", "CO", "CO-CAQ", 1.909, -75.153), place("Puerto Rico, CO-MET", "locality", "CO", "CO-MET", 2.94, -73.205)],
    "sao paulo": [place("São Paulo, BR-SP", "locality", "BR", "BR-SP", -23.55, -46.63), place("São Paulo, BR-SP", "region", "BR", "BR-SP", -23.5, -46.6)],
    "deutschland": [place("Deutschland, DE", "country", "DE", "", 51.1, 10.4)],
    "gaza": [place("غزة, XG", "locality", "XG", "", 31.51, 34.458)],
    "mariehamn": [place("Mariehamn, AX", "locality", "AX", "", 60.1, 19.93)],
    "odd": [place("A&B, =<i>é</i>, MA", "locality", "US", "US-MA", 42.0, -71.0)],
}
DOWN = "Places can’t be searched right now."


def test_the_address_of_the_geocoder_stands_in_one_place():
    files = subprocess.run(["git", "-C", str(REPO), "grep", "-lF", hosting.GEOCODER, "--", "*.py", "*.js", "*.html", "*.yaml", "*.json", ":(exclude)docs"], capture_output=True, text=True).stdout.split()
    assert files == ["rst/hosting.yaml", "website/public/index.html"]  # the second is written by build.py


@pytest.fixture(scope="module")
def chrome():
    api = pytest.importorskip("playwright.sync_api")
    with api.sync_playwright() as p:
        try: browser = p.chromium.launch(channel="chrome")
        except api.Error as e: pytest.skip(f"no Chrome here: {e}")
        yield browser
        browser.close()


@pytest.fixture
def site(chrome):
    """site(path, how, **context): a page, and the texts that the geocoder was asked. how: a status to answer with, "silent" or "gone"."""
    contexts = []

    def opened(path="", how=200, **context):
        c = chrome.new_context(**{"viewport": {"width": 1280, "height": 900}} | context); contexts.append(c)
        page, asked = c.new_page(), []

        def give(route):
            url = urllib.parse.urlsplit(route.request.url)
            if route.request.url.startswith(hosting.GEOCODER + "/"):
                q = urllib.parse.parse_qs(url.query); asked.append(q["q"][0]); assert q["limit"] == ["5"] and "referer" not in route.request.headers
                if how == "silent": return
                if how == "gone": return route.abort()
                return route.fulfill(status=how, headers={"Access-Control-Allow-Origin": "*"}, content_type="application/json", body=json.dumps({"results": KNOWN.get(asked[-1], [])}) if how == 200 else "no")
            f = PUBLIC / (url.path.strip("/") or "index.html")
            return route.fulfill(path=f) if url.netloc == "site" and f.is_file() else route.fulfill(status=404)
        page.route("**/*", give); page.goto(f"http://site/{path}", wait_until="domcontentloaded")
        return page, asked
    yield opened
    for c in contexts: c.close()


rows = lambda page: page.evaluate("[...document.querySelectorAll('#q-list ul')].filter((x) => !x.hidden && x.getClientRects().length).map((x) => [x.getAttribute('aria-label'), [...x.querySelectorAll('[role=option]')].map((o) => o.lastElementChild ? [...o.childNodes].filter((n) => n.nodeType === 3 || n.localName === 'span').map((n) => n.textContent.trim()).filter(Boolean).join(' | ') : o.textContent)])")


def typed(page, text, places=True):
    page.fill("#q", ""); page.locator("#q").press_sequentially(text, delay=15)
    if places: page.wait_for_function("document.querySelector('#q-list').children[1].hidden || !/Searching/.test(document.querySelector('#q-list').textContent)")
    return dict(rows(page))


def test_it_is_asked_once_from_the_third_letter_on(site):
    page, asked = site()
    got = typed(page, "st", places=False); time.sleep(0.6)
    assert asked == [] and list(got) == ["Regions and sources"]
    page.locator("#q").press_sequentially("oneham", delay=15)
    assert dict(rows(page))["Places"] == ["Searching…"]  # ours do not wait for it
    page.wait_for_selector("#q-list .pin")
    assert asked == ["stoneham"] and dict(rows(page)) == {"Places": ["Stoneham | Massachusetts"]} and page.inner_text(".said") == "1 place"
    assert typed(page, "Stoneham ")["Places"] == ["Stoneham | Massachusetts"] and asked == ["stoneham"]  # remembered
    assert typed(page, "qxqxq") == {"Places": ["Nothing by that name. Try another spelling, or the state or country."]}
    assert typed(page, "qx", places=False) == {"Regions and sources": ["No region or source by that name. For a town, type more letters."]}


def test_a_newer_text_takes_the_place_of_the_older_request(site):
    page, asked = site(how="silent"); gone = []
    page.on("requestfailed", lambda r: r.url.startswith(hosting.GEOCODER) and gone.append(r.url))
    typed(page, "stone", places=False); page.wait_for_timeout(500)
    page.locator("#q").press_sequentially("ham"); page.wait_for_timeout(500)
    assert asked == ["stone", "stoneham"] and [u.rpartition("q=")[2] for u in gone] == ["stone&limit=5&ip_location=false"]  # never by the place of the reader, as about.html says
    page.keyboard.press("Escape"); page.wait_for_timeout(100)
    assert len(gone) == 2 and page.locator("#q-list").is_hidden() and page.input_value("#q") == ""


def test_what_stands_among_the_places(site):
    page, _ = site()
    got = typed(page, "massachusetts"); assert got["Regions and sources"][0].startswith("Massachusetts, US") and got["Places"] == ["Massachusetts Bay | Massachusetts"]  # not our region again
    assert typed(page, "paris")["Places"] == ["Paris | France", "Paris | Texas"]  # the city once
    assert typed(page, "puerto rico")["Places"] == ["Puerto Rico | Colombia", "Puerto Rico | Colombia (CO-MET)"]
    assert typed(page, "sao paulo")["Places"] == ["São Paulo | Brazil", "São Paulo | region, Brazil"]
    assert typed(page, "deutschland")["Places"] == ["Deutschland | Germany"]
    page.click("#q-list ul:last-child [role=option]"); assert page.evaluate("location.hash") == "#DE"
    assert typed(page, "gaza")["Places"][0].endswith("| West Bank and Gaza") and typed(page, "mariehamn")["Places"] == ["Mariehamn | Åland Islands"]


arrived = lambda page: (page.wait_for_function("document.querySelector('#sheet .town')"), page.evaluate("decodeURIComponent(location.hash)"))[1]


def test_a_city_stands_once(site):
    page, asked = site()
    page.evaluate("""() => { window.seen = []; new MutationObserver(() => { for (const x of document.querySelectorAll('#q-list ul:first-child [role=option]')) seen.push(x.textContent); }).observe(document.querySelector('#q-list'), { childList: true, subtree: true }); }""")
    page.fill("#q", "bos"); page.wait_for_timeout(450); page.locator("#q").press_sequentially("ton"); page.wait_for_selector("#q-list .pin")
    assert asked == ["bos", "boston"] and dict(rows(page))["Places"] == ["Boston | Massachusetts", "Boston | United Kingdom"]
    assert not [x for x in page.evaluate("seen") if "Boston" in x]  # neither while the answers were on their way nor after them
    assert "Bogota | Colombia" in " ".join(typed(page, "bo", places=False)["Regions and sources"])  # too few letters: as before


@pytest.mark.parametrize("text, end", [("Paris", ",Paris"), ("Boston", ",Boston"), ("Munich", ",München"), ("Columbia", ",Columbia")])
@pytest.mark.parametrize("wait", [False, True])
def test_enter_opens_the_map_at_the_city(site, text, end, wait):
    page, _ = site()
    if wait: typed(page, text)
    else: page.locator("#q").press_sequentially(text)
    page.keyboard.press("Enter"); assert arrived(page).endswith(end)


def test_enter_takes_a_region_of_just_that_name_at_once_and_an_agency_before_a_town_that_is_only_like_it(site):
    page, asked = site()
    page.locator("#q").press_sequentially("massachusetts"); page.keyboard.press("Enter"); assert page.evaluate("location.hash") == "#US-MA" and "massachusetts" not in asked
    page.locator("#q").press_sequentially("massdot"); page.keyboard.press("Enter"); page.wait_for_function("location.hash === '#sources&q=massdot'")


@pytest.mark.parametrize("how", [429, "silent"])
def test_our_cities_stand_in_when_it_is_down(site, how):
    page, _ = site(how=how)
    page.locator("#q").press_sequentially("boston"); page.wait_for_function("/right now/.test(document.querySelector('#q-list').textContent)", timeout=5000)
    got = dict(rows(page)); assert got["Regions and sources"][0] == "Boston | Massachusetts" and got["Places"] == [DOWN]
    page.keyboard.press("Enter"); assert page.evaluate("location.hash") == "#US-MA"
    page.locator("#q").press_sequentially("paris"); page.keyboard.press("Enter"); page.wait_for_function("location.hash === '#FR'")


def test_names_of_two_characters(site):
    page, asked = site()
    assert typed(page, "京都")["Places"] == ["京都市 | Japan"] and typed(page, "서울")["Places"] == ["서울특별시 | South Korea"]
    typed(page, "京", places=False); typed(page, "ab", places=False); typed(page, "áé", places=False); page.wait_for_timeout(500); assert asked == ["京都", "서울"]
    page.fill("#q", "京都"); page.evaluate("document.querySelector('#q').dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', isComposing: true, bubbles: true }))"); page.wait_for_timeout(500)
    assert page.input_value("#q") == "京都"  # that Enter chose the characters


def test_the_keyboard_goes_through_both_groups(site):
    page, _ = site()
    got = typed(page, "paris"); n = len(got["Regions and sources"])
    marked = lambda: page.evaluate("[document.querySelector('#q').getAttribute('aria-activedescendant'), [...document.querySelectorAll('#q-list [aria-selected=true]')].map((x) => [x.id, x.parentNode.getAttribute('role'), x.parentNode.getAttribute('aria-label')])]")
    assert marked() == [None, []]
    for i in range(n + 2):
        page.keyboard.press("ArrowDown"); assert marked() == [f"q-{i}", [[f"q-{i}", "group", "Regions and sources" if i < n else "Places"]]]
    page.keyboard.press("ArrowDown"); assert marked()[0] == "q-0"
    page.keyboard.press("ArrowUp"); assert marked()[0] == f"q-{n + 1}"
    page.keyboard.press("Enter"); page.wait_for_function("document.querySelector('#sheet .town')")
    assert page.evaluate("location.hash").endswith("&at=US-TX&place=33.6618,-95.5555,Paris")


def test_a_mark_in_our_group_stays_when_the_places_come(site):
    page, _ = site()
    page.locator("#q").press_sequentially("paris"); page.keyboard.press("ArrowDown"); page.wait_for_selector("#q-list .pin")
    assert page.get_attribute("#q", "aria-activedescendant") == "q-0" and page.get_attribute("#q-0", "aria-selected") == "true"


@pytest.mark.parametrize("how", [429, 500, "gone", "silent"])
def test_when_it_is_down_ours_stay_and_nothing_asks_again(site, how):
    page, asked = site(how=how)
    page.locator("#q").press_sequentially("france"); page.wait_for_function(f"document.querySelector('#q-list').textContent.includes({json.dumps(DOWN)})", timeout=5000)
    got = dict(rows(page)); assert got["Regions and sources"][0].startswith("France") and got["Places"] == [DOWN] == [page.inner_text(".said")]
    page.wait_for_timeout(700); typed(page, "norway"); assert asked == ["france"] and dict(rows(page))["Places"] == [DOWN]
    assert typed(page, "stoneham") == {"Places": ["No region or source by that name, and places can’t be searched right now."]}
    typed(page, "norway"); page.keyboard.press("Enter"); assert page.evaluate("location.hash") == "#NO"


def test_a_place_without_the_detailed_map_and_its_address(site):
    page, asked = site()
    page.locator("#q").press_sequentially("stoneham"); page.keyboard.press("Enter")  # before the answer is there
    page.wait_for_function("document.querySelector('#sheet .town')")
    said = page.inner_text("#sheet"); assert said.startswith("Stoneham is in\n\nMassachusetts") and "Road Inventory 2025" in said
    address = page.evaluate("location.hash"); assert address.endswith("&at=US-MA&place=42.48026,-71.09936,Stoneham") and page.evaluate("document.activeElement.id") == "sheet"
    page.wait_for_selector(".simple-map #map-box svg")
    again, asked_ = site(address); again.wait_for_function("document.querySelector('#sheet .town')")
    assert again.inner_text("#sheet") == said and asked_ == [] and again.evaluate("location.hash") == address
    page.go_back(); assert page.evaluate("location.hash") == "" and not page.locator("#sheet").is_visible()


def test_an_odd_name_comes_back_as_it_was(site):
    page, _ = site()
    typed(page, "odd"); page.click("#q-list li:has(.pin)"); page.wait_for_function("document.querySelector('#sheet .town')")
    again, _ = site(page.evaluate("location.hash")); again.wait_for_function("document.querySelector('#sheet .town')")
    assert again.inner_text("#sheet .town b") == "A&B, =<i>é</i>"
    for bad in ("#place=95,10,X", "#place=1,2", "#place=1,2,%E0%A4%A"): assert site(bad)[0].evaluate("document.querySelector('#sheet .town')") is None


def test_the_search_of_the_other_pages_leads_to_the_same(site):
    page, asked = site("use.html")
    page.fill("#q", "Stoneham"); page.keyboard.press("Enter"); page.wait_for_function("document.querySelector('#sheet .town')")
    assert asked == ["stoneham"] and "/use.html" not in page.url and "?q=" not in page.url and page.evaluate("location.hash").endswith("place=42.48026,-71.09936,Stoneham")
    page.go_back(); page.wait_for_url("**/use.html")  # and not the front page between them
    page, asked = site("index.html?q=Norway"); assert page.evaluate("location.hash") == "#NO" and asked == []
    page, _ = site("index.html?q=Stoneham", how=500); page.wait_for_function("/right now/.test(document.querySelector('#q-list').textContent)")
    assert page.evaluate("location.hash") == "" and page.input_value("#q") == "Stoneham" and page.locator("#q-list").is_visible()


def test_the_list_ends_above_the_keyboard_of_a_phone(site):
    page, _ = site(viewport={"width": 390, "height": 330}, has_touch=True, is_mobile=True)  # what a keyboard leaves of a small phone
    page.click(".seek"); typed(page, "sa", places=False); box = page.locator("#q-list").bounding_box()
    assert box["y"] + box["height"] <= 330 and page.evaluate("(({ scrollHeight, clientHeight }) => scrollHeight > clientHeight)(document.querySelector('#q-list'))")


def test_the_page_of_a_region_begins_with_any_data(site):
    page, _ = site("#US-MA"); at = json.loads(page.text_content("#figures"))["places"]["US-MA"]["u"]
    assert page.locator("#what .pair h2").first.inner_text() == "Any data" and page.locator("#what .pair text").first.text_content() == at[1]


# a map without data in the place of coverage-map.js: what roads.js does with it is what is tested
MAP = """import * as maplibregl from "./lib/maplibre-gl.mjs";
export async function coverageMap(box, { pick, view }) {
  const data = await (await fetch("/coverage/coverage.json")).json(), none = { type: "vector", tiles: ["http://site/none/{z}/{x}/{y}"] };
  const map = window.themap = new maplibregl.Map({ container: box, attributionControl: false, maxZoom: 17, ...(view && { zoom: view[0], center: [view[2], view[1]] }), style: { version: 8, sources: { tiles: none }, layers: [] } }); await new Promise((ok) => map.once("load", ok)); window.pickIt = (k) => pick(k);
  return { data, map, paint() {}, roads() {}, untap() {}, tap() {}, home() {}, zoom() {}, near: (from = 12) => map.getZoom() >= from, where() { const c = map.getCenter(); return [map.getZoom(), c.lat, c.lng]; }, look([zoom, lat, lng]) { map.stop(); map.jumpTo({ zoom, center: [lng, lat] }); },
    select(k) { const b = data.places[k]?.box; map.fitBounds(b ? [[b[0], b[1]], [b[2], b[3]]] : [[-168, -54], [179, 76]], { duration: 700 }); } };
}"""


@pytest.mark.parametrize("motion", ["no-preference", "reduce"])
def test_the_pin_stands_at_the_same_spot_after_every_way_to_it(site, motion):
    def opened(path=""):
        page, _ = site("404.html", reduced_motion=motion)
        page.route("**/coverage/coverage-map.js", lambda r: r.fulfill(body=MAP, content_type="text/javascript")); page.route("**/*.pmtiles", lambda r: r.fulfill(status=206, body="PMTiles"))
        page.route("http://site/index.html", lambda r: r.fulfill(body=(PUBLIC / "index.html").read_text(encoding="utf-8").replace('id="map-box"', 'id="map-box" data-streets="/streets.json"', 1), content_type="text/html"))
        page.goto(f"http://site/index.html{path}"); page.wait_for_function("window.themap && document.documentElement.classList.contains('detailed-map')", timeout=15000); page.wait_for_timeout(900); return page

    def spot(page):
        page.wait_for_timeout(900)
        return page.evaluate("""() => { const p = document.querySelector("i.pin").getBoundingClientRect(), b = document.querySelector("#map-box").getBoundingClientRect(); return [Math.round((p.left + p.right) / 2 - b.left - b.width / 2), Math.round(p.bottom - b.top), document.querySelector(".atlas").classList.contains("single"), document.querySelector("#sheet .town b").textContent]; }""")

    def go(page, text):
        typed(page, text); page.keyboard.press("Enter"); arrived(page); return spot(page)
    page = opened(); first = go(page, "boston"); assert first[0] == 0 and first[2:] == [True, "Boston"]
    address = page.evaluate("location.hash")
    assert go(page, "paris") == [*first[:3], "Paris"]  # from near to near, in another region
    assert go(page, "stoneham") == [*first[:3], "Stoneham"] and go(page, "boston") == first  # and in the same one
    page.go_back(); assert spot(page) == [*first[:3], "Stoneham"]
    page.evaluate("pickIt({ code: 'US-NY' })"); page.wait_for_timeout(900); assert go(page, "boston") == first and page.evaluate("location.hash") == address
    assert spot(opened(address)) == first
