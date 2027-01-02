"""The catalogue's own rules: area statuses follow the licence, and every km in the coverage table can be traced."""
import collections, csv, importlib.util, re

import yaml

import check

spec = importlib.util.spec_from_file_location("coverage_tables", check.ROOT / "areas" / "coverage.py")
coverage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(coverage)

YES = {"redistribute": "yes", "how": "independent check: publisher's page"}
ROW = dict(country="NL", area="NL", theme="limits", source="x", km="10", basis="measured", overlap="none", note="") | {"class": "mixed"}


def rec(kind="speed_limit", **lic):
    return {"id": "x", "kind": [kind], "license": YES | lic}


def test_tables_stay_in_the_box_of_their_area():
    boxes = {"AT": dict(west=9.52, south=46.38, east=17.15, north=49.01)}
    def errors(xmin, area="AT", **more):
        return check.box_errors("x", {area: {"speed_limits": dict(xmin=xmin, ymin=46.4, xmax=17.16, ymax=49.0)}}, boxes, **more)
    assert errors(9.5) == [] and errors(None) == []
    assert errors(9.33) == ["x speed_limits AT: reaches 0.19 degrees beyond its area in the west"]  # Austria before its rows in Switzerland were left out
    assert errors(9.33, known={"AT"}) == []
    assert errors(9.33, area="AT-9") and "no box" in errors(9.5, area="XX")[0]  # a state without a box is compared with its country


def test_status_follows_the_licence():
    assert check.status_error("ready", YES) is None
    assert check.status_error("blocked", YES) is None
    assert "not redistribute yes" in check.status_error("ready", YES | {"redistribute": "unclear"})
    assert "only once" in check.status_error("ready", YES | {"how": "first reading only, not independently checked"})
    assert "on hold" in check.status_error("ready", YES | {"hold": "unlimited indemnity"})
    assert check.status_error("share_alike", YES) and check.status_error("share_alike", {"redistribute": "share_alike"}) is None
    assert "blocked" in check.status_error("check_licence", {"redistribute": "non_commercial"})


def test_the_origin_of_the_values_is_said_in_full_or_not_at_all():
    good = {"verdict": "own", "said": "Counted by the city.", "url": "https://example.org/a", "read_on": "2026-12-22"}
    errors = lambda o, **lic: check.origin_errors({"license": YES | lic, "origin_of_values": o})
    assert check.origin_errors({}) == errors(good) == errors(good | {"page": "The city counted it."}) == []
    assert "needs verdict" in errors({"verdict": "own"})[0] and "needs verdict" in errors(good | {"note": "x"})[0] and "needs verdict" in errors("own")[0]
    assert "must be one of" in errors(good | {"verdict": "probably own"})[0]
    assert "a sentence" in errors(good | {"said": ""})[0] and "a sentence" in errors(good | {"page": None})[0]
    assert "not one address" in errors(good | {"url": "https://a.org p. 12"})[0] and "not a date" in errors(good | {"read_on": "today"})[0]
    assert "need a license.hold" in errors(good | {"verdict": "bought"})[0] and errors(good | {"verdict": "bought"}, hold="bought") == []


def test_general_limits_table_and_configs_agree():
    """The flag differs_from_general_limit uses the values of areas/general_limits.csv, and each of those has its law and the page it was read on."""
    with open(check.ROOT / "areas" / "general_limits.csv", newline="", encoding="utf-8") as f: rows = list(csv.DictReader(f))
    assert all(v for r in rows for v in r.values()) and all(r["url"].startswith("https://") for r in rows)
    table = collections.defaultdict(set)
    for r in rows: table[r["area"]].add(int(r["limit"]))
    assert {r["unit"] for r in rows} == {"km/h", "mph"}
    seen = set()
    for p in (check.ROOT / "pipelines").glob("*.yaml"):
        cfg = yaml.safe_load(p.read_text(encoding="utf-8"))
        limits = cfg["tables"].get("speed_limits") or {}
        if rule := ((cfg.get("flags") or {}) | (limits.get("flags") or {})).get("differs_from_general_limit"):
            place = next(iter(cfg["areas"])); place = place if place in table else {"RE": "FR"}.get(place, place.split("-")[0])  # the French road code holds on Réunion
            assert {int(v) for v in re.findall(r"\d+", re.findall(r"not in \(([\d, ]+)\)", rule)[-1])} == table[place], p.name
            assert {r["unit"] for r in rows if r["area"] == place} == {limits["unit"]}, p.name
            seen.add(place)
    assert set(table) - seen == {"IE"}  # no Irish config needs the flag: the one source says itself which limits are special


def test_coverage_rows_are_checked():
    errors = lambda row={}, r=None: check.coverage_errors([ROW | row], {"NL"}, {"x": r or rec()})
    assert errors() == [] and errors({"km": "", "basis": ""}) == []
    assert "unknown source" in errors({"source": "y"})[0]
    assert "no road total" in errors({"country": "XX"})[0]
    assert "go together" in errors({"basis": ""})[0]
    assert "whole number" in errors({"km": "1.5"})[0]
    assert "bad theme or class" in errors({"class": "official"})[0]
    assert "has no limits" in errors(r=rec("traffic_volume"))[0]
    assert "does not count" in errors(r=rec(redistribute="no"))[0]
    assert "listed twice" in check.coverage_errors([ROW, ROW], {"NL"}, {"x": rec()})[0]


def test_only_open_sources_count_as_open():
    state = lambda blocked=(), **lic: coverage.state(rec(**lic), set(blocked))
    assert state() == "open"
    assert state(redistribute="share_alike") == "apart"
    assert state(redistribute="unclear") == state(["x"]) == state(how="first reading only, not independently checked") == "later"
    assert state(hold="unlimited indemnity") == "held"


def test_methods_are_not_added_up_silently():
    led = [ROW, ROW | {"km": "5", "basis": "guess"}, ROW | {"km": "7", "basis": "reach"}]
    assert coverage.cell(led) == "10 + 7 l + 5 g"
    assert coverage.covered(led, 100) == (10, 15)  # signs along 7 km are not 7 km with a limit
    assert coverage.covered(led, 12) == (10, 12)
    assert coverage.share(10, 15, 100) == "10%, 15% with estimates"
    assert coverage.share(0, 15, 100) == "15% estimated"
    assert coverage.cell([ROW | {"km": "", "basis": ""}]) == "yes, km unknown"


def test_michigan_stays_on_hold():
    recs = coverage.records()
    for i in ("us_mi_aadt", "us_mi_mdot_speed_limits"):
        assert recs[i]["license"]["redistribute"] == "yes" and coverage.state(recs[i], set()) == "held"


def test_tables_in_coverage_md_are_current():
    """check.py says the same in seconds; it stands before the work on an edition (handback/on-linux/edition.sh)."""
    text = (check.ROOT / "COVERAGE.md").read_text(encoding="utf-8")
    assert coverage.page(text) == text, "run: python areas/coverage.py --write"
    old = coverage.page(text.replace("**Short answer.** ", "**Short answer.** Once ", 1).replace(coverage.block(), f"{coverage.START}\n\nold\n\n{coverage.END}"))
    assert old == text


def test_the_origin_of_the_values_can_be_read_by_anybody():
    """Every release prints it beside the table."""
    from rst import provenance, release
    for i, r in provenance.catalogue(release.REPO).items():
        if o := r.get("origin_of_values"):
            text = release.origin(r)
            assert not re.search(r"(?i)\b(likely|probably|seems?|apparently|presumably|suspect\w*|Navteq|StreetLight)\b", text), i
            assert len(text) < 520 and text.endswith(o["url"]) and not re.search(release.INTERNAL, text) and not re.search(release.BRITISH, re.sub(provenance.NOT_OURS, "", text)), (i, text)
