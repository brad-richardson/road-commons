"""Two codes of a publisher may mean the same thing; both have to be flagged."""
import pathlib

import duckdb, yaml

from rst import convert

REPO = pathlib.Path(__file__).resolve().parent.parent


def test_codes_that_share_a_flag_are_all_flagged():
    t = {"value": "v", "valid_range": [5, 130], "no_value_codes": {"none": "no_limit", "ramp, none": "no_limit", "?": "missing"}}
    value, rules = convert.value_sql(t)
    rows = duckdb.sql(f"""select v, {value}, {rules['no_limit']}, {rules['missing']}
                          from (values ('none'), ('ramp, none'), ('?'), ('50')) t(v)""").fetchall()
    assert rows == [("none", None, True, False), ("ramp, none", None, True, False), ("?", None, False, True), ("50", 50.0, False, False)]


def test_fribourg_says_outside():
    """Its "de " is the French one of "de 22h00 à 6h00", not the end of our own "outside "."""
    cfg = yaml.safe_load((REPO / "pipelines/ch_fr_limitations_vitesse.yaml").read_text())
    rule = cfg["tables"]["speed_limits"]["applies_when"]
    got = duckdb.sql(f"select {rule} from (values ({{'at': 'outside de 22h00 à 6h00'}}), ({{'at': 'de 22h00 à 6h00'}}), ({{'at': 'outside 22h00 à 6h00'}}), ({{'at': null}})) t(l)").fetchall()
    assert got == [("outside 22:00-6:00",), ("22:00-6:00",), ("outside 22:00-6:00",), (None,)]
