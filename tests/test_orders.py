"""Tables from official orders (rst/orders.py): how the printed cells are read, and what is refused."""
import pathlib

import pytest

from rst import orders

REPO = pathlib.Path(__file__).resolve().parent.parent
yaml = pytest.importorskip("yaml")
VIETNAM = yaml.safe_load((REPO / "pipelines/vn_road_decisions.yaml").read_text(encoding="utf-8"))
EGYPT = yaml.safe_load((REPO / "pipelines/eg_article_49_speed_limits.yaml").read_text(encoding="utf-8"))
EMPTY = dict.fromkeys(("page", "number", "road", "branch", "section", "place", "class_plain", "class_mountain", "length_km", "width_m", "lanes", "surface", "note", "text"), "")


def read(not_a_length=(), **cells):
    return orders.section(1, EMPTY | cells, {"table": "t", "lanes": "one_direction", "order": "1/QĐ", "date": "2026-01-01"}, not_a_length)


@pytest.mark.parametrize("text, value", [("5,5", 5.5), ("14.00", 14), ("02", 2), ("2,058.00", None), ("7,0*2", None), ("5,5-7", None), ("Đư", None), ("", None)])
def test_number_is_one_plain_number(text, value):
    assert orders.number(text) == value


def test_ends_of_a_range():
    assert orders.ends("4-7,5-10") == (4, 10)
    assert orders.ends("7,0*2") == orders.ends("5,5") == (None, None)


@pytest.mark.parametrize("text, ends", [
    ("Km289+950 - Km290+200", (289.95, 290.2)), ("Km329+77,46 - Km330", (329.07746, 330)), ("Km791A+500 - Km792+0", (791.5, 792)),
    ("Km64+1136 - Km64+1382", (65.136, 65.382)), ("Km9+500 - Km9+8000", (None, None)), ("Km5+100", (None, None)), ("- Điểm đầu Km10+000, cầu tại Km12+300; điểm cuối Km20+500", (10, 20.5)), ("- cầu Km1+000 và Km2+000", (None, None))])
def test_kilometer_posts(text, ends):
    assert orders.between(text) == ends


@pytest.mark.parametrize("road, ref", [("Quốc lộ 6", "QL.6"), ("QL.17B", "QL.17B"), ("Đường tỉnh 102", "ĐT.102"), ("ĐT.639", "ĐT.639"), ("Mạc Đỉnh Chi", None)])
def test_road_number_in_one_spelling(road, ref):
    assert orders.road_ref(road) == ref


def test_lanes_by_direction_and_in_total_are_never_mixed():
    by_direction = orders.values("", "", "2", "", "one_direction")
    both = orders.values("", "", "1 (cho cả hai chiều)", "", "one_direction")
    not_said = orders.values("", "", "02", "", "not_said")
    assert (by_direction["lanes_per_direction"], by_direction["lanes_total"]) == ("2", None)
    assert (both["lanes_per_direction"], both["lanes_total"]) == (None, "1")
    assert (not_said["lanes_per_direction"], not_said["lanes_total"]) == (None, None)


def test_a_length_that_cannot_be_right_is_left_empty_and_kept_as_text():
    assert (read(length_km="2,058.00")["length_km"], read(length_km="2,058.00")["length_printed"]) == (None, "2,058.00")
    assert read(length_km="27.00", number="2678", not_a_length=["2678"])["length_km"] is None
    assert read(length_km="1,48")["length_km"] == 1.48


def test_widths_that_change_within_a_section_are_not_given():
    r = read(width_m="7", text="mặt đường 7 m, cục bộ 11 m")
    assert r["varies"] and r["width"] is None


def test_another_file_than_the_one_read_stops(tmp_path):
    (tmp_path / "decision.pdf").write_bytes(b"a new edition")
    with pytest.raises(ValueError, match="not the file that was read"):
        orders.same_files(tmp_path, {"decision.pdf": "0" * 64})


@pytest.mark.parametrize("area", VIETNAM["areas"])
def test_both_readings_of_a_decision_agree(area):
    o = orders.settings(VIETNAM, area)
    for i, r in enumerate(orders.rows(o["table"]), 1):
        assert r["second"] == "|".join((r["length_km"], r["width_m"], r["lanes"], r["surface"])), (area, i)


def test_both_readings_of_the_egyptian_orders_agree_and_replaced_limits_stay_out():
    rows = orders.rows(EGYPT["orders"]["table"])
    assert all(r["limit"] == r["second"] for r in rows)
    assert {r["order"] for r in rows if r["state"] == "replaced"} == {"1613/2008"}
    assert {r["road_en"] for r in rows if r["state"] == "replaced"} <= {r["road_en"] for r in rows if r["order"] == "140/2016"}
    assert EGYPT["tables"]["speed_limits"]["where"] == "state <> 'replaced'"


def test_both_readings_of_the_novgorod_order_agree_and_every_sign_goes_to_one_table():
    rows = orders.rows("ru_novgorod_214_2024")
    assert all(r["limit"] == r["second"] for r in rows)
    assert {(r["sign"], r["state"], r["unit"]) for r in rows} == {("3.24", "speed", "км/ч"), ("3.11", "weight", "т"), ("3.12", "axle_weight", "т"), ("3.14", "width", "м"), ("3.16", "distance", "м")}
    assert {int(r["number"]) for r in rows} == set(range(1, 107))
    assert all(abs(float(r["km"]) - int(r["post"].split("+")[0]) - int(r["post"].split("+")[1]) / 1000) < 1e-9 for r in rows)


def test_both_readings_of_the_sri_lankan_gazette_agree_on_every_kilometer():
    rows = [r for r in orders.rows("lk_1763_26_2012") if r["state"] != "no_section"]
    assert len(rows) == 1001 and {(r["limit"], r["second"]) for r in rows} == {("50", "50")}
    assert all(r["second_km"] == "|".join((r["km_from"], r["km_to"], r["length_km"])) for r in rows)
    assert all((r["km_from"] and r["km_to"]) or (r["part"] == "IV" and r["place_from"]) for r in rows)
    for r in rows:
        fits = not r["km_from"] or abs(float(r["km_to"]) - float(r["km_from"]) - float(r["length_km"])) < 0.011
        assert fits == (r["state"] != "km_do_not_fit"), r


def test_a_table_can_have_the_roadbed_a_class_of_its_own_and_the_road_number():
    r = read(width_m="7,0", roadbed_m="9,0", class_other="Đường đô thị", road="Tuyến đường Võ Văn Kiệt (ĐT.984B)", road_ref="ĐT.984B")
    assert (r["width"], r["roadbed"], r["class"], r["road_ref"]) == ("7.0", 9.0, "Đường đô thị", "ĐT.984B")
    r = read(class_plain="IV", road="Tuyến đường ĐT.976 (Bạc Liêu - Hưng Thành)")
    assert (r["roadbed"], r["class"], r["road_ref"]) == (None, "IV đồng bằng", "ĐT.976")
    assert read(width_m="7", text="B nền từ 5m - 9m; B mặt từ 3,5m - 7m")["width"] is None


def test_every_record_from_an_order_names_the_law():
    records = yaml.safe_load((REPO / "sources/official_orders.yaml").read_text(encoding="utf-8"))
    assert {r["id"] for r in records} == {a["record"] for a in VIETNAM["areas"].values()} | {EGYPT["id"]}
    for r in records:
        assert "Article" in r["license"]["name"] and r["license"]["spdx"].startswith("LicenseRef-"), r["id"]


def test_kind_of_document():
    cfg = {"id": "x", "orders": {"of": "sections", "table": "t"}, "fetch": {"files": {}}, "areas": {"A": {}, "B": {"kind": "letter"}, "C": {"kind": "notice"}}}
    assert [orders.settings(cfg, a)["kind"] for a in "AB"] == ["decision", "letter"]
    with pytest.raises(ValueError, match="kind"):
        orders.settings(cfg, "C")


def test_a_name_that_only_begins_with_a_number_has_none():
    assert read(road="QL.47 - HCM", road_ref="-")["road_ref"] is None


def test_a_width_that_the_text_changes_for_one_part_is_not_given():
    assert read(width_m="10,5", text="Bm=10,5m. Riêng đoạn Km66+000 - Km66+300 Bm=13,75m")["width"] is None


def test_both_readings_of_the_decree_of_parana_agree():
    cfg = yaml.safe_load((REPO / "pipelines/br_pr_decreto_9774_road_surface.yaml").read_text(encoding="utf-8"))
    rows = orders.rows(cfg["orders"]["table"])
    assert all(r["pista"] == r["second"] for r in rows)
    assert all(abs(float(r["km_to"]) - float(r["km_from"]) - float(r["length_km"])) < 0.011 for r in rows)
    assert len({(r["road"], r["code"]) for r in rows}) == len(rows)
