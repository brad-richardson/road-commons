"""The two lists behind `share_alike` and `osm_import`: rst/license_use.yaml and rst/osm_permissions.yaml."""
import csv, datetime, re

import pytest

from rst import license_use, provenance, public_names, release
from tests.test_provenance import REPO, con, done  # noqa: F401  (fixtures)
from tests.test_release import released  # noqa: F401
USE, GIVEN = license_use.licenses(), license_use.permissions()
VALUES = {license_use.YES, license_use.ASK, license_use.OPEN, license_use.NO}
ASKED = {"credit line", "link to the license", "note of changes", "set sentence", "date of the data"}


@pytest.fixture(scope="module")
def cat():
    return provenance.catalogue(REPO)


@pytest.fixture(scope="module")
def batch():
    with open(REPO / "rst/release_seventh_batch.csv", newline="", encoding="utf-8-sig") as f:
        return [r["source"] for r in csv.DictReader(f) if r["take"] == "yes"]


def day(text):
    return datetime.date.fromisoformat(text) <= datetime.date.today()


def test_no_license_is_missing(cat, batch):
    """Of the released sources, and of every other one that the catalogue says may be passed on."""
    may = {r["license"].get("spdx") for r in cat.values() if r["license"].get("redistribute") in ("yes", "share_alike")} | {cat[i]["license"]["spdx"] for i in batch}
    assert len(batch) > 200 and may - {None} - set(USE) == set()


def test_each_license_has_an_answer_and_the_page_it_rests_on():
    for name, u in USE.items():
        assert set(u) - {"note", "quote", "with_odbl"} == {"name", "url", "credit", "share_alike", "osm_import", "basis", "read_on"}, name
        assert u["osm_import"] in VALUES and type(u["share_alike"]) is bool and set(u["credit"]) <= ASKED and day(u["read_on"]), name
        assert u["url"].startswith("http") and re.match(r"https://(osmfoundation\.org|wiki\.openstreetmap\.org)/wiki/", u["basis"]), name
        assert ("with_odbl" in u) == u["share_alike"] and u.get("with_odbl") in (None, "yes", "no"), name
        assert len(u.get("quote", "").split()) < 15 and ("quote" in u or u["osm_import"] == license_use.OPEN), name  # an answer needs words that say it
        assert not (u["share_alike"] and u["osm_import"] == license_use.YES), name


def test_no_entry_stands_twice():
    """YAML takes the last of two without a word, and two branches that add the same license merge without a conflict."""
    for file, there in (("license_use.yaml", USE), ("osm_permissions.yaml", GIVEN)):
        assert re.findall(r"(?m)^([\w.-]+):", (REPO / "rst" / file).read_text(encoding="utf-8")) == list(there), file


def test_a_yes_for_a_license_that_asks_for_credit_is_the_foundations_own():
    """The wiki alone is enough only where nothing is asked. Its yes stands in the note, with the link."""
    asked = {name: u for name, u in USE.items() if u["osm_import"] == license_use.YES and u["credit"]}
    assert len(asked) > 10 and [name for name, u in asked.items() if not u["basis"].startswith("https://osmfoundation.org/")] == []
    french = [u for name, u in USE.items() if "etalab" in name or "Licence-Ouverte" in name]
    assert len(french) == 3 and all(u["osm_import"] == license_use.OPEN and "https://wiki.openstreetmap.org/wiki/FR:OpenData" in u["note"] for u in french)


def test_share_alike_is_the_same_in_the_list_and_the_catalogue(cat):
    """Three places say it: the list by license, the answer of a source, and the name. One that is forgotten must not let a source out."""
    some = [(i, r["license"]) for i, r in cat.items() if r["license"].get("spdx") in USE and r["license"].get("share_alike") in ("yes", "no")]
    assert len(some) > 200 and [i for i, lic in some if not USE[lic["spdx"]]["share_alike"] == (lic["share_alike"] == "yes") == license_use.share_alike(lic["spdx"], lic["name"])] == []
    assert license_use.share_alike("Unknown-SA-1.0") and license_use.share_alike(None, "Open license, share-alike") and not license_use.share_alike("Unknown-1.0", "Data sharing terms")


def test_a_permission_names_its_page_and_changes_only_what_is_open(cat):
    for i, p in GIVEN.items():
        lic = cat[i]["license"]["spdx"]
        assert set(p) - {"asks", "note"} == {"by", "what", "given_on", "page", "quote", "read_on"} and p["page"].startswith("https://") and len(p["quote"].split()) < 15 and day(p["read_on"]), i
        assert USE[lic]["osm_import"] in (license_use.ASK, license_use.OPEN), f"{i}: the license has an answer already"
        assert license_use.facts(i, lic) == {"share_alike": "false", "osm_import": license_use.ON_FILE}
        assert license_use.facts("another source", lic)["osm_import"] == USE[lic]["osm_import"]


def test_a_permission_never_turns_a_no_into_a_yes(monkeypatch):
    monkeypatch.setattr(license_use, "permissions", lambda: {"aa": {}})
    assert license_use.facts("aa", "CC-BY-SA-4.0") == {"share_alike": "true", "osm_import": "no"} and license_use.facts("aa", "CC0-1.0")["osm_import"] == "yes"


def test_a_license_that_is_not_on_the_list_stops_the_build():
    with pytest.raises(SystemExit, match="aa: the license X-1.0 is not in rst/license_use.yaml"):
        license_use.facts("aa", "X-1.0")


def test_the_answer_for_openstreetmap_is_in_the_release(released, con):  # noqa: F811
    home, _ = released
    want = {"aa": USE[public_names.read(home / "index.csv")[0]["license"]]["osm_import"], "bb": "yes"}
    for file in ("index.csv", "SOURCES.csv"):
        assert {r["dataset"]: r["osm_import"] for r in csv.DictReader((home / file).open())} == want, file
    assert dict(con.execute(f"select dataset, osm_import from read_parquet('{home}/index.parquet')").fetchall()) == want
    assert not any("osm_import" in p.read_text() for p in home.rglob("metadata.json"))  # the papers beside a table make its fingerprint: a new answer sends no table out again


def test_the_notes_name_the_column_once(released):
    home, _ = released
    index = [r | {"change": "new"} for r in release.read_index(home / "index.csv")]
    without = [{k: v for k, v in r.items() if k not in license_use.COLUMNS} for r in index]
    assert "## Licenses: a new column" in release.news(index, without, [], "2027-01", REPO) and "## Licenses: a new column" not in release.news(index, index, [], "2027-01", REPO)


def test_the_readme_prints_the_credit_lines(released, con):  # noqa: F811
    """The query under "Licenses", run on this edition."""
    home, _ = released
    part = (home / "README.md").read_text().split("## Licenses\n", 1)[1].split("\n## ", 1)[0]
    (sql,) = re.findall(r"```sql\n(.+?)```", part, re.S)
    rows = con.execute(re.sub(r"'https://\S*/index\.parquet'", f"'{home}/index.parquet'", sql)).fetchall()
    index = {r["id"]: r for r in public_names.read(home / "index.csv")}
    assert [r[0] for r in rows] == ["aa", "bb"] and all(r[1:] == tuple(index[r[0]][k] for k in ("attribution", "license_name", "license_url", "osm_import")) for r in rows)
    index = [r | {"rows_with_value": int(r["rows_with_value"])} for r in index.values()]
    assert release.bad_queries(home, index, {"README.md": f"```sql\n{sql}```"}) == []


def test_the_site_has_both_facts(cat):
    with open(REPO / "website/public/sources.csv", newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    assert rows and {r["share_alike"] for r in rows} <= {"yes", "no"} and {r["osm_import"] for r in rows} <= VALUES | {license_use.ON_FILE}
    for r in rows:
        rec = provenance.records_of(provenance.config(REPO / f"pipelines/{r['id']}.yaml"), cat)[0]
        assert r["osm_import"] == license_use.facts(rec["id"], rec["license"]["spdx"])["osm_import"], r["id"]
