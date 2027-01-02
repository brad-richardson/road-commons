"""How the km count that may be only a state's general rule, as LIVE in rst/general_limits.py has it: COVERAGE.md and the site."""
import pathlib, sys

REPO = pathlib.Path(__file__).resolve().parents[1]
sys.path += [str(REPO / "areas"), str(REPO / "website")]
import coverage, snapshot  # noqa: E402
from rst import general_limits as G  # noqa: E402


def test_how_the_km_count(monkeypatch):
    led = coverage.rows("coverage.csv")
    km = lambda x, *classes: sum(int(r["km"] or 0) for r in x if r["theme"] == "limits" and r["source"] in ("us_fhwa_hpms_2025", "us_fhwa_hpms_2024") and r["class"] in classes)
    for mode in ("off", "beside"):
        monkeypatch.setattr(G, "LIVE", mode)
        assert coverage.as_switched(led) == led
    monkeypatch.setattr(G, "LIVE", "left_out")
    then, moved = coverage.as_switched(led), sum(a - b for a, b in G.effect().values())
    assert km(led, "mixed") - km(then, "mixed") == km(then, "default") - km(led, "default") == moved > 300_000
    assert [r for r in then if r["source"] not in ("us_fhwa_hpms_2025", "us_fhwa_hpms_2024")] == [r for r in led if r["source"] not in ("us_fhwa_hpms_2025", "us_fhwa_hpms_2024")]
    states = {"US-AK": {"limits_real": 4644, "limits_default": 10}, "US-KY": {"limits_real": 31603, "limits_default": 0}}
    snapshot.with_general(states, {"US-AK": 1383, "US-KY": 25538})
    known = G.effect()["us_fhwa_hpms_2025", "US-KY"][1]
    assert states == {"US-AK": {"limits_real": 3261, "limits_default": 1393, "limits_may_be_general": 1383}, "US-KY": {"limits_real": 31603 - 25538 + known, "limits_default": 25538 - known, "limits_may_be_general": 25538}}
    assert snapshot.general_rule(states)["general_rule"]["switch"] == "left_out"
    monkeypatch.setattr(G, "LIVE", "off")
    assert snapshot.general_rule(states) == {}
