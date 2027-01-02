"""The page on using the data and the page for agencies: counts by license, the menu, and other languages."""
import pathlib, re, sys

import pytest

SITE = pathlib.Path(__file__).resolve().parent.parent / "website"
sys.path.insert(0, str(SITE))
import build  # noqa: E402


def entry(i, osm="yes", alike="false", licence="CC BY 4.0", asked=True):
    return {"parts": [{"id": i, "records": [i], "osm_import": x, "share_alike": alike, "licence": licence, "asked": asked} for x in osm.split("|")]}


def test_counts():
    entries = [entry("a", "yes|needs permission"), entry("b", "yes, permission on file"), entry("c", licence="CC0 1.0", asked=False), entry("d", licence="Public Domain U.S. Government")]
    got = build.reuse(entries, {"alike": [], "index": "https://i"})
    assert [got[k] for k in ("all_sources", "osm_yes", "osm_given", "osm_ask", "osm_open", "osm_no")] == ["4", "2", "1", "1", "", ""]
    assert (got["combined"], got["no_combined"], got["files_index"]) == ("", True, "https://i") and "--p:100" in got["use_sign"]


def test_a_share_alike_source_on_the_page_stops_the_build():
    with pytest.raises(SystemExit, match="share-alike, so not for the page: co"):
        build.reuse([entry("a"), entry("co", "no", "true", "CC BY-SA 4.0")], None)


def test_the_page_is_not_for_an_edition_that_still_has_share_alike_files():
    ours = {"edition": "2026-12-25.0", "alike": ["co", "oh"], "combined": "https://a.test/2027-01/combined.json"}
    with pytest.raises(SystemExit, match="not for the edition 2026-12-25.0, which still has share-alike files: co, oh"):
        build.reuse([entry("a")], ours)
    for got in (build.reuse([entry("a")], ours, ahead=True), build.reuse([entry("a")], ours | {"alike": []})):
        assert "https://a.test/2027-01/combined.json" in got["look_up"] and "{{" not in got["look_up"] and got["short"] == ""
    file = {"path": "2027-01/open/europe/no/03/no_nvdb_fartsgrense/speed_limits.parquet", "theme": "speed_limits", "area": "NO-03"}
    assert file["path"] in build.reuse([entry("a")], ours | {"alike": [], "files": {"no_nvdb_fartsgrense": [file]}})["short"]
    assert "--ahead" not in (SITE / "release.py").read_text(encoding="utf-8")


def test_the_menu_leads_to_the_same_places_from_everywhere():
    links = lambda *a: re.findall(r'href="([^"]*)"', build.nav(*a))
    assert links("index.html") == ["#map", "#regions", "#sources", "use.html", "license-request.html", build.REPO]
    assert links("404.html", "/") == ["/#map", "/#regions", "/#sources", "/use.html", "/license-request.html", build.REPO]
    assert links("license-request.html", "../")[1] == "../index.html#regions" and links("license-request.html", "../")[3] == "../use.html"
    assert build.nav("use.html").count("aria-current") == 1


def test_github_has_its_mark_in_the_menu():
    for page in ("index.html", "use.html", "404.html"):
        menu = build.nav(page)
        assert menu.count("<svg") == 1 and f'<a href="{build.REPO}">{build.MARK}GitHub</a>' in menu and 'aria-hidden="true"' in build.MARK


def test_the_guides_have_all_gaps_filled_and_lead_nowhere_inside_the_repo_of_ours():
    for key, name in build.GUIDES.items():
        template, text = ((SITE / f"repo/guides/{name}{x}.md").read_text(encoding="utf-8") for x in (".template", ""))
        assert "{{" in template and "{{" not in text and not re.search(r"&\w+;|&#", text) and "\n\n\n" not in text
        assert build.guide_at(name) == f"{build.REPO}/blob/main/guides/{name}.md"
    assert sorted(re.findall(r"\{\{(guide_\w+)\}\}", "".join(p.read_text(encoding="utf-8") for p in SITE.glob("*.html")))) == sorted(build.GUIDES)


def test_languages():
    alone = build.in_languages("license-request.html", "en", {"en": 0})
    assert [alone[k] for k in ("lang", "folder", "root", "alternates", "languages")] == ["en", "", "", "", ""]
    pt = build.in_languages("license-request.html", "pt", {"en": 0, "pt": 0})
    assert [pt[k] for k in ("lang", "folder", "root")] == ["pt", "pt/", "../"]
    assert re.findall(r'hreflang="([\w-]+)" href="[^"]*org/([^"]*)"', pt["alternates"]) == [("en", "license-request.html"), ("pt", "pt/license-request.html"), ("x-default", "license-request.html")]
    assert 'href="../license-request.html"' in pt["languages"] and 'href="pt/license-request.html"' in build.in_languages("license-request.html", "en", {"en": 0, "pt": 0})["languages"]
