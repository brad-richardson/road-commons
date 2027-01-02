"""The public definitions of released sources: one each, complete, and without a word that is only for us."""
import pathlib, re, subprocess, sys

import pytest, yaml

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(REPO / "website"), str(REPO)]
import definitions  # noqa: E402


@pytest.fixture(scope="module")
def all_of_them():
    return definitions.made()


def test_every_released_source_has_a_definition_without_private_text(all_of_them):
    texts, bad = all_of_them
    assert not bad
    assert texts.keys() == definitions.released().keys() and len(texts) > 50


def test_a_definition_says_where_what_and_on_which_terms(all_of_them):
    for i, text in all_of_them[0].items():
        d = yaml.safe_load(text)
        assert d["id"] == i
        assert d["information_page"].startswith("http") and d["download"]["method"], i
        assert d["license"]["name"] and d["license"]["link"].startswith("http") and d["license"]["credit"] and d["license"]["evidence"], i
        assert {"speed_limits", "traffic", "road_attributes"} & d["fields"].keys(), i
        assert "file:/" not in text and not re.search(r"\bnot probed\b", text), i


def test_private_text_is_found():
    for said in ("see /Volumes/disk/x", "ask someone@example.org", "see EMAILS.md 4", "see AGENCIES.md", "Brad decides"):
        assert definitions.findings("x", said), said
    assert definitions.findings("x", "as in xx_secret_source", ["xx_secret_source"])


def test_a_file_that_a_person_downloaded_is_named_without_its_folder():
    d = definitions.download({"method": "file", "files": {"a.zip": "file:///Volumes/disk/a.zip", "b.csv": "https://roads.test/b.csv"}})
    assert d["files"] == {"a.zip": "downloaded by hand from the information page", "b.csv": "https://roads.test/b.csv"}


def test_sentences_about_sources_that_are_not_listed_are_left_out():
    assert definitions.about("It has lanes. Newer than xx_other. Yearly.", ["xx_other"]) == "It has lanes. Yearly."


def test_git_ignores_the_folder():
    assert subprocess.run(["git", "-C", str(REPO), "check-ignore", "-q", "website/definitions/x.yaml"]).returncode == 0


def test_the_signature_of_a_signed_link_stays_home():
    d = definitions.download({"method": "file", "files": {"a.csv": "https://roads.test/a.csv?sv=2024-11-04&sig=abcdefghijklmnop"}})
    assert d["files"] == {"a.csv": "a signed link, see the information page"}
