"""The Vietnamese letters (pipelines/vn_road_letters.yaml): marked as letters, the two readings agree, and nothing is there that a decision has."""
import pathlib

import pytest

from rst import orders

REPO = pathlib.Path(__file__).resolve().parent.parent
yaml = pytest.importorskip("yaml")
LETTERS, *DECISIONS = (yaml.safe_load((REPO / f"pipelines/{name}.yaml").read_text(encoding="utf-8")) for name in ("vn_road_letters", "vn_road_decisions", "vn_road_decisions_2"))


def sections(cfg, area):
    o = orders.settings(cfg, area)
    return [orders.section(i, r, o) for i, r in enumerate(orders.rows(o["table"]), 1)]


@pytest.mark.parametrize("area", LETTERS["areas"])
def test_both_readings_agree(area):
    for i, r in enumerate(orders.rows(orders.settings(LETTERS, area)["table"]), 1):
        assert r["second"].split("|") == [r[c] for c in ("length_km", "width_m", "lanes", "surface", "roadbed_m") if c in r], (area, i)


def test_a_letter_is_marked_on_every_row_and_a_decision_too():
    assert {s["order_kind"] for a in LETTERS["areas"] for s in sections(LETTERS, a)} == {"letter"}
    assert {s["order_kind"] for cfg in DECISIONS for a in cfg["areas"] for s in sections(cfg, a)} == {"decision"}
    assert LETTERS["tables"]["road_attributes"]["extra"]["order_kind"] == "order_kind"


def test_every_record_says_in_words_that_it_is_a_letter():
    records = yaml.safe_load((REPO / "sources/vietnam_letters.yaml").read_text(encoding="utf-8"))
    assert {r["id"] for r in records} == {a["record"] for a in LETTERS["areas"].values()}
    for r in records:
        assert "Article 15(2)" in r["license"]["name"] and r["license"]["hold"] and "letter" in r["name"] and r["quality_notes"].startswith("The values come from a letter, not from a decision")


def test_a_letter_gives_up_what_a_newer_decision_has():
    """QL.25 is the one road that a letter (Đắk Lắk) and a decision (Gia Lai, a month newer) have with the same posts."""
    dak_lak = max(s["km_to"] for s in sections(LETTERS, "VN-33") if s["road_ref"] == "QL.25")
    gia_lai = min(s["km_from"] for s in sections(DECISIONS[0], "VN-30") if s["road_ref"] == "QL.25")
    assert dak_lak == gia_lai == 69


def test_thanh_hoa_stretches_that_are_printed_twice_are_there_once():
    rows = {(s["road"], s["km_from"]) for s in sections(LETTERS, "VN-21")}
    assert not rows & {("Pù Nhi - Mường Chanh", 0), ("ĐT.520", 20.95), ("ĐT.522B", 12.55)} and ("Tuần tra biên giới", 0) in rows
