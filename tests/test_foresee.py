"""What the check of an edition will say of its tables is said before the build (rst/foresee.py), with lines for release_known.yaml that a person completes."""
import json, multiprocessing, shutil

import pytest, yaml

from rst import convert, edition_jumps, foresee, provenance, release
from tests.in_processes import begin
from tests.test_build_faster import change, in_folder
from tests.test_provenance import CFG, REPO, con, done  # noqa: F401  (fixtures)
from tests.test_release import released, three, with_known  # noqa: F401  (fixtures)

LATER = "2027-01"


@pytest.fixture(autouse=True)
def in_other_processes_too(monkeypatch):
    monkeypatch.setattr(release, "at_work", begin)


@pytest.fixture
def night(three, tmp_path, monkeypatch):
    """The night of 2026-12-24 in small. aa has other limits on its lines; bb has directions that it did not have, so its rows get new keys; cc was converted by code that was not committed; dd is new, with lanes that nothing
    shows to be right; and there is a reason for a jump of bb that did not come."""
    rel, repo, data, source = three
    lines = "".join(f'{n},50,"LINESTRING (5 {52 + n / 50}, 5 {52.01 + n / 50})"\n' for n in range(200))
    (data / "raw/aa/XX/a.csv").write_text("id,speed,wkt\n" + lines), source("aa")
    shutil.rmtree(rel)
    release.build(rel, "2026-12", repo, data, "x")
    (data / "raw/aa/XX/a.csv").write_text("id,speed,wkt\n" + lines.replace(",50,", ",60,", 80)), source("aa")

    def again(i, cfg, raw_from="aa", **stats):
        raw, out, record = data / "raw" / i, data / "out" / i, yaml.safe_load((repo / "sources/a.yaml").read_text())[0] | {"id": i, "quality_notes": "Kerbs are missing."}
        if not raw.exists():
            shutil.copytree(data / "raw" / raw_from, raw)
        (repo / f"pipelines/{i}.yaml").write_text(yaml.safe_dump(cfg))
        records = {r["id"]: r for r in yaml.safe_load((repo / "sources/a.yaml").read_text())} | {i: record}
        (repo / "sources/a.yaml").write_text(yaml.safe_dump(list(records.values())))
        def run():
            convert.convert(cfg, raw, out, ["XX"], tmp_path, lambda a: provenance.file_metadata(cfg, record, repo, raw, a))
            if stats:
                (out / "stats.json").write_text(json.dumps({"total": stats, "problems": [], "by_area": {"XX": stats}}))
            provenance.describe(cfg, record, [record], repo, raw, out)
        run()
        return run
    again("bb", CFG | {"id": "bb", "columns": CFG["columns"] | {"direction": "'forward'"}})
    shutil.copytree(data / "raw/bb", data / "raw/dd")
    (data / "raw/dd/XX/a.csv").write_text("id,n,side,wkt\n" + "".join(f'{n}{side},{4 if side == "two_way" else 2},{side},"LINESTRING ({x} {52 + n / 50}, {x} {52.01 + n / 50})"\n' for n in range(12) for side, x in (("two_way", 5), ("non_inventory_direction", 5.0002))))
    again("dd", CFG | {"id": "dd", "columns": CFG["columns"] | {"road_type": "side"}, "tables": {"road_attributes": {"attributes": {"lanes": {"value": "n", "valid_range": [1, 9]}}}}}, road_attributes={"rows_all": 24, "ok_rows": 24, "ok_km": 26.4, "ok_km_once": 13.2})
    monkeypatch.setattr(provenance, "commit", lambda _: "abc+uncommitted")
    cc = again("cc", CFG | {"id": "cc"})
    monkeypatch.setattr(provenance, "commit", lambda _: "abc")
    with_known(repo, edition_jumps=[{"edition": LATER, "source": "bb", "area": "XX", "theme": "speed_limits", "signs": ["year"], "reason": "foreseen, and it did not come"}])
    batch = repo / "batch.csv"
    batch.write_text("source,take,reason,terms_read_again_on\n" + "".join(f"{i},yes,,\n" for i in ("aa", "bb", "cc", "dd")))
    return rel, repo, data, batch, cc


def ask(night, workers=1, **more):
    rel, repo, data, batch, _ = night
    lines = {}
    return release.ready(rel, LATER, repo, data, batch, batch, rel / "2026-12/index.csv", workers, to_fill=lines, **more)[2], lines


def checked(night):
    """What the check of the finished edition says of its tables."""
    rel, repo, data, batch, _ = night
    release.build(rel, LATER, repo, data, "x", release.chosen(batch), previous=rel / "2026-12/index.csv")
    known = yaml.safe_load((repo / "rst/release_known.yaml").read_text())
    return {name: f for name, _, f in release.check(rel / LATER, known=known) if f and "their country" not in name}


def fill(repo, lines, reason):
    """As a person does it: the printed lines go into the file, each under its list, with a reason."""
    known = yaml.safe_load((repo / "rst/release_known.yaml").read_text())
    for kind, new in lines.items():
        for x in new:
            known.setdefault(kind, []).append(yaml.safe_load(x.replace('reason: ""', f'reason: "{reason}"'))[0])
    (repo / "rst/release_known.yaml").write_text(yaml.safe_dump(known))


@pytest.mark.parametrize("n", [1, 3])
def test_all_that_the_check_will_say_is_said_before_the_build(night, n):
    rel, repo, data, batch, cc = night
    before = in_folder(rel)
    wrong, lines = ask(night, n)
    assert {k: v for k, v in in_folder(rel).items() if not k.startswith("ahead/")} == before and not multiprocessing.active_children()
    said = checked(night)
    assert set(said) == {"no odd jump against the edition before", "rows keep their row_key", "written by committed code", "lanes on the other side of divided roads are that side's own"}
    table = lambda i, theme="speed_limits": f"{LATER}/open/europe/xx/countrywide/{i}/{theme}.parquet"
    assert said.pop("written by committed code") == [table("cc")] and "cc XX speed_limits: converted by code that was not committed; commit it and convert the source again" in wrong
    assert sorted(x for f in said.values() for x in f) == sorted(x for x in wrong if "not committed" not in x)  # the same words
    assert any(x.startswith("aa XX speed_limits, values:") for x in wrong) and any("bb XX speed_limits does not jump in year; take it out" in x for x in wrong) and len(wrong) == 6
    assert {k: len(v) for k, v in lines.items()} == {"edition_jumps": 1, "keys": 1, "own_lanes": 1}
    jump, = yaml.safe_load(lines["edition_jumps"][0])
    assert jump == {"edition": LATER, "source": "aa", "area": "XX", "theme": "speed_limits", "signs": jump["signs"], "reason": ""} and set(jump["signs"]) == {"values", "same_line"} and "40% of the values" in lines["edition_jumps"][0]


def test_a_line_without_a_reason_fails_and_with_one_the_check_agrees(night):
    rel, repo, data, batch, cc = night
    wrong, lines = ask(night)
    with_known(repo)  # the reason that nothing needs is taken out
    cc()
    fill(repo, lines, "")
    empty, again = ask(night)
    assert not again and {f"release_known.yaml, {x}: no reason" for x in ("edition_jumps, aa XX speed_limits", "keys, bb XX speed_limits", "own_lanes, dd")} <= set(empty)
    assert {"what may stay has a reason", "no odd jump against the edition before", "rows keep their row_key"} <= set(checked(night))
    shutil.rmtree(rel / LATER)
    with_known(repo), fill(repo, lines, "somebody looked")
    assert ask(night) == ([], {}) and checked(night) == {}


def test_what_did_not_change_is_not_looked_at_twice(night, monkeypatch, capsys):
    rel, repo, data, batch, cc = night
    first = ask(night)
    capsys.readouterr()
    looked = []
    monkeypatch.setattr(release, "lay_out", lambda w, p, real=release.lay_out: (looked.append(p["source"]), real(w, p))[1])
    assert ask(night) == first and looked == [] and "0 of 4 areas" in capsys.readouterr().out
    cc()  # one source is converted again: only that one
    wrong, _ = ask(night)
    assert looked == ["cc"] and not any("not committed" in x for x in wrong) and len(list((rel / "ahead").iterdir())) == 4
    with_known(repo, leave_out=[{"source": "aa", "area": "XX", "theme": "speed_limits", "rows": "speed_limit = 60", "name": "x", "reason": "y"}])
    wrong, _ = ask(night)
    assert sorted(looked[1:]) == ["aa", "bb", "cc", "dd"] and not any("values" in x for x in wrong)


def test_a_source_that_is_refused_is_looked_at_too(night, capsys):
    """Or its other faults come up only in the next run, as on 2026-12-24."""
    rel, repo, data, batch, _ = night
    evidence = data / "raw/aa/licence/evidence.json"
    kept = evidence.read_text()
    evidence.write_text("[]")
    wrong, _ = ask(night)
    out = capsys.readouterr().out
    assert any(x.startswith("aa is on the list and cannot go") for x in wrong) and any(x.startswith("aa XX speed_limits, values") for x in wrong)
    assert out.index("already known: aa is on the list and cannot go") < out.index("held against the edition before")
    assert not any("speed_limits" in x for x in ask(night, quick=True)[0])
    evidence.write_text(kept)
    (data / "out/aa/stats.json").write_text(json.dumps({"total": {}, "problems": [], "by_area": {}}))
    wrong, _ = ask(night)
    assert [x for x in wrong if "aa" in x.split(":")[0]] == ["aa, XX: KeyError: 'XX'"] and any("bb" in x and "keys kept" in x for x in wrong)  # what cannot be laid out is named once, and nothing is guessed about it


def test_a_table_that_is_gone_needs_a_reason_before_the_build(night):
    rel, repo, data, batch, _ = night
    batch.write_text(batch.read_text().replace("aa,yes,,", "aa,no,later,"))
    wrong, lines = ask(night)
    said = [x for f in checked(night).values() for x in f]
    assert "aa XX speed_limits, gone: 200 rows and 223 km with a value in the edition before, not in this one" in wrong and set(wrong) - {x for x in wrong if "not committed" in x} <= set(said)
    assert any("signs: [gone]" in x for x in lines["edition_jumps"])


def test_lines_can_be_read_back():
    """Norway's code is `false` in YAML 1.1 and a day is a date."""
    of = {"edition": "2026-12-25", "source": "no_x", "area": "NO", "theme": "traffic", "signs": ["km", "values"]}
    assert yaml.safe_load(foresee.entry(of) + "  # 1,000 km: before") == [of | {"reason": ""}]
    assert foresee.to_fill({}) == "" and yaml.safe_load(foresee.to_fill({"keys": [foresee.entry(of)]}).split("may stay or go.\n")[1]) == {"keys": [of | {"reason": ""}]}


def test_every_entry_of_ours_has_a_reason():
    known = yaml.safe_load((REPO / "rst/release_known.yaml").read_text())
    assert foresee.without_reason(known) == []
    assert foresee.without_reason({"keys": [{"source": "a", "area": "XX", "theme": "traffic", "reason": "  "}], "split": [{"source": "b"}], "thin": [{"source": "c", "reason": ""}]}) == [
        "release_known.yaml, keys, a XX traffic: no reason", "release_known.yaml, thin, c: no reason"]
    assert set(foresee.JUDGED) & set(known) == set(foresee.JUDGED) and edition_jumps.left_home({}) == {}
