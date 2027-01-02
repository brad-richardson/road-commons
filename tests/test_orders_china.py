"""China's six orders (rst/orders/cn_speed_limit_orders.csv): the two readings, the sums that the orders print, and that no place goes out as a coordinate."""
import pathlib

import pytest

from rst import orders

REPO = pathlib.Path(__file__).resolve().parent.parent
yaml = pytest.importorskip("yaml")
CHINA = yaml.safe_load((REPO / "pipelines/cn_speed_limit_orders.yaml").read_text(encoding="utf-8"))
ROWS = orders.rows(CHINA["orders"]["table"])


def km(r):
    return float(r["printed_km"]) if r["printed_km"] else float(r["km_to"]) - float(r["km_from"]) if r["km_to"] else 0


def test_both_readings_agree_and_every_page_is_in_the_config():
    assert len(ROWS) == 108 and all(r["limit"] == r["second"] for r in ROWS)
    assert {r["page"] for r in ROWS} == set(CHINA["fetch"]["files"]) == set(CHINA["orders"]["pdf"])


@pytest.mark.parametrize("province, total", [("Shandong", 848.092), ("Inner Mongolia", 1232)])  # printed in Shandong's order; the sum of the printed lengths
def test_sections_add_up(province, total):
    once = {(r["page"], r["road_ref"], r["km_from"]): km(r) for r in ROWS if r["province"] == province and "隧道" not in r["part"]}
    assert round(sum(once.values()), 3) == total


def test_a_printed_length_is_the_difference_of_the_posts():
    assert all(abs(float(r["km_to"]) - float(r["km_from"]) - float(r["printed_km"])) < 0.002 for r in ROWS if r["printed_km"] and r["km_to"])


def test_no_lines_and_no_coordinates():
    assert CHINA["geometry"] == "none" and not {"lon", "lat", "x", "y", "geometry"} & set(ROWS[0])
