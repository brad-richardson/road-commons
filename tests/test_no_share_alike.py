"""Road Commons republishes no share-alike data (DECISIONS.md, 3). A license that rst/license_use.yaml calls share-alike reaches no plan, no index, no combined table and no list of sources.
One place may name such data: datasets.json of the public repo, for programs, which comes from the catalog. How a build refuses it, and what the next edition says of those that left, is in test_release.py; the combined tables are in test_combined.py."""
import csv, json, pathlib, re, sys

import pytest

from rst import license_use, provenance, release

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "website"))
import private_text, registry, snapshot  # noqa: E402

ALIKE = {name for name, u in license_use.licenses().items() if u["share_alike"]}
LEFT = {"ar_pergamino_streets", "ar_salta_provincial_roads", "co_bogota_calzada", "co_bogota_street_regulated_speed_attributes", "co_casanare_roads", "fr_doubs_comptages", "us_co_cdot_local_roads_attributes", "us_oh_cleveland_traffic_counts"}


@pytest.fixture(scope="module")
def cat():
    return provenance.catalogue(REPO)


@pytest.fixture(scope="module")
def alike(cat):
    return {i for i, r in cat.items() if r["license"].get("spdx") in ALIKE}


def test_the_catalog_keeps_them_and_publish_check_refuses_each(cat, alike):
    assert {"ODbL-1.0", "CC-BY-SA-4.0"} <= ALIKE and LEFT <= alike and len(alike) > 30
    assert [i for i in alike if not any("such data is not republished" in p for p in provenance.licence_problems(cat[i]))] == []


def test_none_of_them_is_in_the_next_plan(cat, alike, tmp_path):
    """Of the real catalog, as if every file were in order, and after the list of the edition 2026-12-25.0, which said yes to eight."""
    batch = REPO / "rst/release_fifth_batch.csv"
    assert LEFT <= {i for i, no in release.chosen(batch).items() if no is None}
    records = {cfg["id"]: [r["id"] for r in rs] for cfg, _, rs in release.configs(REPO, cat)}
    problems = {i: [p for r in ids for p in provenance.licence_problems(cat[r])] for i, ids in records.items()}
    rows = {r["source"]: r for r in release.plan(REPO, tmp_path, batch, problems=problems)}
    some = {i for i, ids in records.items() if alike & set(ids)}
    assert LEFT <= some and {(rows[i]["take"], rows[i]["group"]) for i in some} == {("no", "")} and sum(r["take"] == "yes" for r in rows.values()) > 200


def test_none_of_them_is_on_the_list_of_the_site(cat, alike):
    with open(REPO / "website/public/sources.csv", newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    assert rows and not alike & {r["id"] for r in rows} and {r["share_alike"] for r in rows} == {"no"}
    page = (REPO / "website/public/index.html").read_text(encoding="utf-8")
    assert [i for i in alike if f'id="{i}"' in page] == [] and "no-alike" not in page
    assert not alike & snapshot.taken()
    ours = json.loads((REPO / "website/our_files.json").read_text(encoding="utf-8"))
    assert not alike & set(ours["files"]) and (not ours["alike"] or ours["edition"] <= release.LAST_ALIKE)


def listed(*ids):
    """What build.py gives to registry.py for these ids."""
    row = {"place": "Ohio", "publisher": "ODOT", "title": "Roads", "license": "CC BY 4.0", "license_link": "https://a.test/by", "share_alike": "no", "info_page": "https://a.test/item?id=1"}
    return [({"holds": {"volumes": {}, "limits": {}}}, row | {"id": i}) for i in ids]


def test_the_file_for_programs(cat, alike):
    """From the catalog, by a rule: the license was read twice on the publisher's page, the data is of use, and it is not made from OpenStreetMap. Nothing else that is left out is in it."""
    got = {x["id"]: x for x in registry.entries(listed("us_oh_a"))}
    named = set(got) - {"us_oh_a"} - registry.set_aside().keys()
    assert LEFT <= named <= alike and len(named) == len(registry.left_out()) and list(got) == sorted(got)
    assert not [i for i in named if "OpenStreetMap" in str(cat[i]["license"].get("third_party")) or str(cat[i]["license"]["how"]).startswith("first reading only") or cat[i]["license"].get("hold")]
    assert got["us_oh_a"] == {"id": "us_oh_a", "place": "Ohio", "publisher": "ODOT", "title": "Roads", "kinds": ["speed_limits", "traffic_volumes"], "license": {"name": "CC BY 4.0", "link": "https://a.test/by"}, "share_alike": False, "page": "https://a.test/item?id=1", "status": "included"}
    assert {(got[i]["share_alike"], got[i]["status"], got[i]["reason"]) for i in named} == {(True, "not_included", "share_alike")}
    assert all(got[i]["page"] == cat[i]["landing_url"] and got[i]["kinds"] and got[i]["license"]["link"].startswith("https://") for i in named)
    assert got["ar_pergamino_streets"]["place"] == "Pergamino, Buenos Aires province, Argentina" and got["us_oh_cleveland_traffic_counts"]["place"] == "Cleveland, Ohio" and got["co_ani_toll_traffic"]["place"] == "Colombia"


def test_what_the_edition_online_still_has_is_included():
    got = {x["id"]: x for x in registry.entries([], LEFT)}
    assert {i for i, x in got.items() if x["status"] == "included"} == LEFT and all(got[i]["share_alike"] and "reason" not in got[i] for i in LEFT)
    with pytest.raises(SystemExit, match="listed on the site and share-alike or in not_handed_out.csv: fr_doubs_comptages"):
        registry.entries(listed("fr_doubs_comptages"))


@pytest.mark.parametrize("url, bad", [("https://a.test/x?token=abc", True), ("https://a.test/x?a=1&X-Amz-Signature=abc", True), ("https://a.test/x?sig=abc", True), ("https://me:pw@a.test/x", True), ("https://a.test/item.html?id=1f&lang=en", False), ("https://a.test/@agency/roads", False)])
def test_no_address_with_a_key_or_a_signature(url, bad):
    (s, row), = listed("us_oh_a")
    if not bad:
        assert registry.entries([(s, row | {"info_page": url})])
        return
    with pytest.raises(SystemExit, match="carries a key or a signature: us_oh_a"):
        registry.entries([(s, row | {"info_page": url})])


def test_the_file_is_one_data_set_a_line_and_may_name_ids_there_only():
    text = registry.text(listed("us_oh_a"))
    assert json.loads(text) == registry.entries(listed("us_oh_a")) and len(text.splitlines()) == 2 + len(json.loads(text))
    assert private_text.find("docs/datasets.json", text, ["us_oh_a"]) == [] and private_text.find("docs/datasets.json", text.replace("Roads", "us_oh_a"), ["us_oh_a"])


def test_the_site_names_none_of_it():
    """The page for agencies says why such data is not here; no page has a list of it or leads to the file."""
    for name in ("index.html", "use.html", "about.html", "credits.html", "how-we-count.html"):
        text = (REPO / "website/public" / name).read_text(encoding="utf-8")
        assert not re.search(r"(?i)share[- ]?alike|datasets\.json", text), name
    assert "share-alike" in (REPO / "website/license-request.html").read_text(encoding="utf-8")
    for name in ("REUSE", "HOW-WE-COUNT"):
        assert not re.search(r"(?i)share[- ]?alike|datasets\.json", (REPO / f"website/repo/guides/{name}.md").read_text(encoding="utf-8")), name


def test_each_of_them_has_somebody_to_ask():
    import importlib.util
    if not (REPO / "areas/agencies.py").exists():
        pytest.skip("the notes by agency are not in this copy")
    spec = importlib.util.spec_from_file_location("agencies_notes", REPO / "areas/agencies.py")
    agencies = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(agencies)
    asked = {i for e in agencies.load() for i in (e.get("second_license") or {}).get("sources", ())}
    assert set(registry.left_out()) - asked == set()


def test_what_no_edition_hands_out_is_named_with_a_reason_and_nowhere_on_the_site():
    """DECISIONS.md, 6: the site listed 61 such data sets until 2026-12-27; since then only the file for programs has them."""
    aside, got = registry.set_aside(), {x["id"]: x for x in registry.entries(listed("us_oh_a"))}
    assert aside and not aside.keys() & snapshot.taken() and not aside.keys() & set(registry.left_out())
    assert {i: (got[i]["status"], got[i]["reason"], got[i]["share_alike"]) for i in aside} == {i: ("not_included", why, False) for i, why in ((i, r["reason"]) for i, r in aside.items())}
    page = (REPO / "website/public/index.html").read_text(encoding="utf-8")
    assert [i for i in aside if f'id="{i}"' in page] == []
    explained = (REPO / "website/repo/COLUMNS.md").read_text(encoding="utf-8")
    assert all(f"| `{why}` |" in explained for why in (*registry.REASONS, "share_alike"))
    with pytest.raises(SystemExit, match="or in not_handed_out.csv: us_md_aadt"): registry.entries(listed("us_md_aadt"))
