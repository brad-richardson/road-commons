"""The second set of Vietnamese decisions (pipelines/vn_road_decisions_2.yaml): the two readings agree, and nothing is there twice."""
import pathlib

import pytest

from rst import orders

REPO = pathlib.Path(__file__).resolve().parent.parent
yaml = pytest.importorskip("yaml")
CONFIG = yaml.safe_load((REPO / "pipelines/vn_road_decisions_2.yaml").read_text(encoding="utf-8"))
FIRST = yaml.safe_load((REPO / "pipelines/vn_road_decisions.yaml").read_text(encoding="utf-8"))


@pytest.mark.parametrize("area", CONFIG["areas"])
def test_both_readings_agree(area):
    for i, r in enumerate(orders.rows(orders.settings(CONFIG, area)["table"]), 1):
        assert r["second"] == "|".join(r[c] for c in ("length_km", "width_m", "lanes", "surface", "roadbed_m")), (area, i)


def test_ha_tinh_has_only_what_the_first_decision_does_not_have():
    def roads(cfg):
        o = orders.settings(cfg, "VN-23")
        return {(s["road_ref"], s["branch"]) for i, r in enumerate(orders.rows(o["table"]), 1) for s in [orders.section(i, r, o)]}
    assert roads(CONFIG) & roads(FIRST) == set()
    assert {ref for ref, _ in roads(CONFIG)} & {ref for ref, _ in roads(FIRST)} == {"ĐT.550"}    # its new branch to the motorway


def test_ca_mau_has_parts_and_not_the_whole_road_too():
    """No row whose number is that of a road with parts of its own; and the commune that is printed twice is there once."""
    numbers = [r["number"] for r in orders.rows("vn_59_827_2026")]
    assert not [n for n in numbers if "." in n and any(other.startswith((n + ".", n + "*")) for other in numbers if other != n and not n.endswith("*"))]
    assert not [n for n in numbers if n.startswith("XXXII.")] and [n for n in numbers if n.startswith("XXIV.")]


def test_every_record_names_the_law():
    records = yaml.safe_load((REPO / "sources/vietnam_orders.yaml").read_text(encoding="utf-8"))
    assert {r["id"] for r in records} == {a["record"] for a in CONFIG["areas"].values()}
    assert all("Article 15(2)" in r["license"]["name"] and r["license"]["hold"] for r in records)
