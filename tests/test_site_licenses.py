"""Which licenses keep a source off the page: website/licenses.py and licenses.csv."""
import pathlib, sys

import pytest

SITE = pathlib.Path(__file__).resolve().parent.parent / "website"
sys.path.insert(0, str(SITE))
import figures, licenses, snapshot  # noqa: E402

SAID = {"LicenseRef-yes": {"decided": "yes", "live": ""}, "LicenseRef-no": {"decided": "no", "live": "2026-12-23"},
        "LicenseRef-open-live": {"decided": "open", "live": "2026-12-23"}, "LicenseRef-open": {"decided": "open", "live": ""}}


@pytest.mark.parametrize("name, off, on", [
    ("CC-BY-4.0", "", ""),  # 1: a standard license is not touched
    ("LicenseRef-no", "no", "no"),  # 2: a no counts always, also if the source is live
    ("LicenseRef-open", "", "open"),  # 3: open and not live
    ("LicenseRef-open-live", "", ""),  # 4: open and live today
    ("LicenseRef-yes", "", ""),
    ("LicenseRef-nobody-wrote-a-line", "", "open"),
])
def test_what_a_license_does(name, off, on):
    assert (licenses.out_for({name}, SAID, rule=False), licenses.out_for({name}, SAID, rule=True)) == (off, on)


def test_a_license_that_the_edition_hands_out_is_decided_by_that():
    assert licenses.out_for({"LicenseRef-open"}, SAID, {"LicenseRef-open"}, rule=True) == ""
    assert licenses.handed_out({"a": {"LicenseRef-open"}, "b": {"MIT"}}, {"a"}, SAID) == {"LicenseRef-open"}
    with pytest.raises(SystemExit, match="hands out a"): licenses.handed_out({"a": {"LicenseRef-no"}}, {"a"}, SAID)


def test_the_worst_license_of_a_source_counts():
    assert licenses.out_for({"CC-BY-4.0", "LicenseRef-open", "LicenseRef-no"}, SAID, rule=True) == "no"


@pytest.mark.parametrize("line, why", [("LicenseRef-a,yes,,2026-12-23,,", "needs"), ("LicenseRef-a,no,somebody,today,,", "needs"), ("LicenseRef-a,maybe,,,,", "maybe"), ("CC0-1.0,no,x,2026-12-23,,", "standard"), ("LicenseRef-a,open,,,,\nLicenseRef-a,open,,,,", "twice")])
def test_a_line_that_nobody_can_answer_for_stops(tmp_path, line, why):
    (tmp_path / "l.csv").write_text(f"license,decided,by,on,live,note\n{line}\n")
    with pytest.raises(SystemExit, match=why): licenses.decisions(tmp_path / "l.csv")


def test_every_license_on_the_page_has_a_line_or_is_handed_out():
    """And with the rule on, the sources that go are those with a license that is new and that nobody has decided on, also where the edition's list gives another reason (us_sd_aadt)."""
    cat, said = figures.provenance.catalogue(figures.REPO), licenses.decisions()
    ok = figures.included(figures.snapshot())[0]
    names = {i: licenses.of(figures.provenance.records_of(figures.provenance.config(figures.REPO / "pipelines" / f"{i}.yaml"), cat)[1]) for i in ok}
    ours = licenses.handed_out(names, snapshot.taken() & set(ok), said)
    assert not {n for x in names.values() for n in x if not licenses.standard(n)} - set(said) - ours
    assert not [i for i, x in names.items() if licenses.out_for(x, said, ours) == "no"]
    goes = {i for i, x in names.items() if licenses.out_for(x, said, ours, rule=True)}
    if said["LicenseRef-South-Dakota-DOT"]["decided"] == "open": assert {"us_sd_aadt", "us_sd_local_roads_attributes"} <= goes
    assert not goes & snapshot.taken()


def test_a_no_takes_its_sources_out_of_the_snapshot_without_the_disk():
    e = lambda i, **more: {"passes": True, "replaced": "", "areas": ["A"], "tables": {"traffic": {"rows": 1, "km": 1}}, "records": [i]} | more
    doc, said = {"sources": {"a": e("a"), "b": e("b"), "c": e("c", later=True), "d": e("d")}}, {"LicenseRef-X": {"decided": "no", "live": "2026-12-23"}}
    gone = snapshot.barred(doc, {"a": {"LicenseRef-X"}, "b": {"CC-BY-4.0"}, "d": {"CC0-1.0"}}, said, set())
    assert list(gone) == ["a"]
    snapshot.leave(doc, gone | {"d": None})
    assert doc["sources"]["a"]["license"] == "no" and doc["sources"]["d"] == {"passes": False, "why": ["hold"]} and set(figures.included(doc)[0]) == {"b"}
    with pytest.raises(SystemExit): snapshot.leave({"sources": {"a": e("a"), "b": e("b", kept=[{"else": "a", "rows": "x"}])}}, {"a": None})


def test_only_new_holds_and_named_ones_take_a_source_out():
    good = {"name": "CC0", "spdx": "CC0-1.0", "redistribute": "yes", "commercial_use": "yes", "derivatives": "yes", "share_alike": "no", "attribution": "x", "read_on": "2026-12-24", "evidence": "x", "dataset_terms_url": "x"}
    r = lambda i, **more: [{"id": i, "license": good | more}]
    now = {"new": r("new", hold="x"), "old": r("old", hold="x"), "fine": r("fine"), "changed": r("changed", redistribute="unclear")}
    before = {"new": r("new"), "old": r("old", hold="x"), "fine": r("fine"), "changed": r("changed")}
    goes, others = snapshot.on_hold(now, before)
    assert goes == ["new"] and set(others) == {"old", "changed"}
    assert snapshot.on_hold(now, before, ["old"])[0] == ["new", "old"]
    with pytest.raises(SystemExit): snapshot.on_hold(now, before, ["fine"])


def test_a_source_that_its_license_keeps_out_counts_nowhere_and_says_why():
    e = {"passes": True, "replaced": "", "areas": ["A"], "tables": {"traffic": {"rows": 1, "km": 1}}, "records": ["a"]}
    old, new = {"sources": {"a": e}}, {"sources": {"a": e | {"later": True, "license": "no"}}}
    assert figures.included(new) == ({}, set())
    assert snapshot.losses(old, new) == {"a": "gone from the list: its license is decided: no"}
