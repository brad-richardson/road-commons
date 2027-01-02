"""Limits of trucks in the Japanese rules: which rules count, and the number that is mostly only in the words."""
import pytest

from rst import jartic_limits
from tests.test_jartic import row

GOODS, CARS = {"対象車両コード1_C": "1"}, {"対象車両コード1_A": "1000"}


def limit(code="5", words="", weight="", points="139.0 35.0;139.01 35.0", shape="2", **more):
    return jartic_limits.limit(row("k", code, shape, points, 規制条件=words, 規制内容="", 制限重量=weight, **{"路線名(代表)": ""}, **more))


@pytest.mark.parametrize("words, weight, want", [
    ("最大積載量３０００キログラム以上の貨物自動車", "", ("payload", "kg", 3000, "value_from_text")), ("最大積載量3.000キログラム以上", "", ("payload", "kg", 3000, "value_from_text,point_for_thousands")),
    ("最大積載量2.5トン以上", "0", ("payload", "t", 2.5, "value_from_text")), ("最大積載量3,000kg以上", "8", ("payload", "t", 8, "number_and_text_differ")), ("終日", "3", ("payload", "t", 3, ""))])
def test_the_payload_comes_from_the_field_or_the_words(words, weight, want):
    r = limit(words=words, weight=weight, **GOODS)
    assert (r["kind"], r["unit"], r["value"], r["flags"]) == want


def test_which_rules_without_a_number_count():
    assert limit(**GOODS)["kind"] == "ban" and limit(**GOODS)["unit"] is None
    assert limit(**CARS) is None and limit(**GOODS, **CARS) is None and limit() is None  # closed to traffic, or nobody named
    assert limit(code="112", **GOODS) is None
    assert limit(words="最積量2.5t以上の貨物自動車", **GOODS)["flags"] == "weight_in_words"
    r = limit(code="9", words="対象車両1:[その他:10トン以上]")
    assert (r["kind"], r["value"]) == ("weight", 10) and limit(code="9")["value"] is None


def test_places():
    assert limit(points="139.0 35.0", shape="1", **GOODS)["geometry"] == "POINT (139.0 35.0)"
    assert limit(points="139.0 35.0;139.1 35.0", shape="1", **GOODS)["geometry"].startswith("MULTIPOINT")
    r = limit(points="139.0 35.0;139.1 35.0;139.1 35.1", shape="3", **GOODS)
    assert r["place"] == "area" and r["geometry"].startswith("POLYGON") and r["flags"] == "outline_not_closed"
