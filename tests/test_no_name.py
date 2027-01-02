"""Texts that stand where a road has no name or number: gone from Overture's columns, kept in `extra`, and real roads with such names left alone."""
import json

import pytest

from rst import no_name, overture_form, provenance
from rst.convert import connect
from tests.test_provenance import REPO

NRN, HPMS = "ca_statcan_nrn_attributes", "us_fhwa_hpms_2025_attributes"


@pytest.mark.parametrize("source, name, gone", [
    (NRN, "None", True), (NRN, "unsigned", True), (HPMS, "None", False), ("us_santa_ana_ca_streets", "*****", True), ("x", "-", True), ("x", "?", True), ("us_blm_public_roads_attributes", "<Null>", True),
    ("us_blm_public_roads_attributes", " Unknown ", True), ("x", "Unnamed Rd 12", True), (HPMS, "UNKNOWN11", True), ("br_rio_logradouros", "Rua Sem Nome", True), ("at_gip_ogd", "(No nameText)", True),
    ("fr_lyon_vitesse", "VOIE SANS DÉNOMINATION", True), ("ca_qc_montreal_speed_limits", "Voie Non-nommée", True),
    (HPMS, "No Name Rd", False), ("us_co_cdot_local_roads_attributes", "NO NAME LN", False), ("x", "Null Rd", False), ("x", "Null", False), ("x", "Unnamed Creek Rd", True), ("x", "Private Road", False), ("x", "0105", False),
    ("x", "Unknown Soldier Way", False), ("nl_wkd_maximumsnelheden", "FIETSPAD", False), ("br_rio_logradouros", "TRAVESSA SEM NOME CL 1234", True), ("br_rio_logradouros", "Rua Sem Nome da Silva", False), (NRN, "Dryweather", True), ("us_co_cdot_local_roads_attributes", "X", False), ("us_co_cdot_local_roads_attributes", "0.00", False),
    ("fr_ign_bdtopo_attributes", "Rue Sans Nom", False), ("x", "無名", False), ("x", "D'", False)])
def test_names(source, name, gone):
    assert connect().execute(f"select {no_name.is_none(source, 'names', 'x')} from (select ? as x)", [name]).fetchone()[0] is gone


@pytest.mark.parametrize("source, area, text, left", [
    (HPMS, "US-AZ", "~~I~010~~~~~~~~~~~~~~~~~~~~~~~~~", None), (HPMS, "US-AZ", "09S~PINE~LAKE~~~~~~~~~~~RD~~~~~~", "PINE LAKE RD"), (HPMS, "US-AZ", "15~~AVENUE~49~~~~~~~~~~~~~~~E~~~", "AVENUE 49 E"),
    (HPMS, "US-AZ", "14S~GISS~~~~~~~~~~~~~~~~PKWYSB~~", "GISS PKWY"), (HPMS, "US-AZ", "07~~10TH~~~~~~~~~~~~~~~~ST~~~~~B", "10TH ST"), (HPMS, "US-NM", "A ~ B", "A ~ B"), (HPMS, "US-MI", "Old US 27 None", "Old US 27"),
    (HPMS, "US-OH", "Old US 27 None", "Old US 27 None"), ("us_blm_public_roads_attributes", "US-UT", "Lower San Rafael <Null>", "Lower San Rafael"), (HPMS, "US-MI", " Main St ", "Main St"), (HPMS, "US-MI", "", None)])
def test_a_part_that_is_none(source, area, text, left):
    assert connect().execute(f"select {no_name.name(source)} from (select ? as road_name, ? as area)", [text, area]).fetchone()[0] == left


@pytest.mark.parametrize("area, kind, route, ref, want", [
    ("US-TN", "interstate", "01I007501P00000", "US-75", "I-75"), ("US-TN", "other_principal_arterial", "01I007501P00000", "US-75", "US-75"), ("US-TN", "interstate", "01U007501P00000", "US-75", "US-75"),
    ("US-TN", "interstate", "01I007501P00000", "US-11", "US-11"), ("US-GA", "interstate", "01I007501P00000", "US-75", "US-75"), ("US-TN", "interstate", "01I007501P00000", None, None),
    ("US-TN", "other_principal_arterial", "18S002401P00000", "US-24", None), ("US-TN", "other_principal_arterial", "18S002401P00000", "TN-24", "TN-24"), ("US-TN", "other_principal_arterial", "18S002401P00000", "US-70", "US-70"),
    ("US-GA", "other_principal_arterial", "18S002401P00000", "US-24", "US-24")])
def test_both_have_to_say_interstate(area, kind, route, ref, want):
    sql = no_name.ref("us_fhwa_hpms_2025")
    assert connect().execute(f"select {sql} from (select ? as area, ? as functional_class, ? as route_id, ?::varchar as road_ref)", [area, kind, route, ref]).fetchone()[0] == want


@pytest.mark.parametrize("ref, left", [("0", None), ("-1", None), ("OH-", None), ("US-23;OH-", ["US-23"]), ("10", ["10"]), ("A-0", ["A-0"]), ("QEW", ["QEW"]), ("20;132", ["20", "132"]), ("EM-D", ["EM-D"]), (None, None), ("", None)])
def test_released(ref, left):
    """What goes, what stays, and that the old table can be made again."""
    con = connect()
    con.execute("create table t as select 'x' as source_id, 'a' as source_record_id, 'XX' as area, null::varchar as county, 'Main St' as road_name, ?::varchar as road_ref, 'two_way' as road_type, []::varchar[] as flags, 'CC0-1.0' as licence, date '2026-12-23' as retrieved_on, '{\"b\":1,\"a\":null}'::json as extra", [ref])
    made = overture_form.select(con, "t", "x")
    routes, extra = con.execute(f"select list_transform(routes, lambda r: r.ref), extra from ({made})").fetchone()
    kept = json.loads(extra).get("road_ref_original")
    assert routes == left and kept == (ref if ref and (left is None or ";" in ref and len(left) == 1) else None)
    assert con.execute(f"select road_ref, road_name, extra::varchar from ({overture_form.back(con, f'({made})')})").fetchone() == (ref or None, "Main St", con.execute("select extra::varchar from t").fetchone()[0])


def test_the_table_is_sound():
    """Every source exists, every word is written once, and none that stands for one source already holds everywhere."""
    known, rules, con = provenance.catalogue(REPO), no_name.table(), connect()
    assert not [s for s in rules["only_in"] if s not in known and not (REPO / f"pipelines/{s}.yaml").exists()]
    for source, by in rules["only_in"].items():
        for what, rule in by.items():
            assert what in no_name.KEPT and set(rule) <= {"is", "like"} and len(set(rule.get("is", []))) == len(rule.get("is", []))
            assert not [w for w in rule.get("is", []) if con.execute(f"select {no_name.is_none('nobody', what, 'x')} from (select ? as x)", [str(w)]).fetchone()[0]], source


@pytest.mark.parametrize("area, route, ref, left", [("US-TN", "18S002401P00000", "US-24", None), ("US-TN", "01I007501P00000", "US-75", ["I-75"]), ("US-TN", "18S000301P00000", "TN-3", ["TN-3"]), ("US-TX", "x", "US-1634774632", None),
    ("US-TX", "x", "I-11058", None), ("US-TX", "x", "TX-32545", None), ("US-TX", "x", "US-290", ["US-290"]), ("US-VA", "x", "VA-90005", ["VA-90005"])])
def test_hpms_numbers_that_are_not_on_the_sign(area, route, ref, left):
    """What goes out, and that the publisher's text stays and the old table can be made again."""
    con = connect()
    con.execute("create table t as select 'us_fhwa_hpms_2025' as source_id, 'a' as source_record_id, ? as area, null::varchar as county, null::varchar as road_name, ? as road_ref, ? as route_id, 'interstate' as functional_class, 'two_way' as road_type, []::varchar[] as flags, 'CC0-1.0' as licence, date '2026-12-23' as retrieved_on, null::json as extra", [area, ref, route])
    made = overture_form.select(con, "t", "us_fhwa_hpms_2025")
    assert con.execute(f"select list_transform(routes, lambda r: r.ref), extra->>'road_ref_original' from ({made})").fetchone() == (left, None if left == [ref] else ref)
    assert con.execute(f"select road_ref, extra from ({overture_form.back(con, f'({made})')})").fetchone() == (ref, None)
