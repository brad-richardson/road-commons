"""The tables of the noise directive are read the same, however a country spells the columns."""
import json, pytest

duckdb = pytest.importorskip("duckdb")
from rst import noise_report

FLOWS = [3_000_008, 3_000_008, 3_000_200, 6_000_000, 6_000_000, 3_000_301, 3_000_301, 5_000_000, 5_000_000, None]


def read(create):
    con = duckdb.connect(config={"geometry_minimum_shredding_size": -1})
    con.execute(create)
    con.execute("create or replace temp view raw as select * from given")
    noise_report.prepare(con, {}, "XX", None)
    return con


@pytest.mark.parametrize("names", [("roadId_identifier", "roadNationalCode", "roadName_localName", "annualTrafficFlow", "length"), ("ROADID_IDENTIFIER", "ROADNATIONALCODE", "ROADNAME_LOCALNAME", "ANNUALTRAFFICFLOW", "ROADLENGTH"),
                                   ("unroad_id", "nroadid", "nroadname", "anualtflow", "length"), ("UNROADID", "NROADID", "NROADNAME", "ANUALTFLOW", "LENGTH")])
@pytest.mark.parametrize("packed", [False, True])
def test_every_spelling_reads_the_same(names, packed):
    rows = [dict(zip(names, (f"r{i}", "A1", "-2", flow, 12.5))) for i, flow in enumerate(FLOWS)]
    if packed:
        create = "create temp table given as select unnest([" + ", ".join(f"'{json.dumps(r)}'::json" for r in rows) + "]) as properties, 'x' as line"
    else:
        create = "create temp table given as " + " union all ".join("select " + ", ".join(f"{'null::bigint' if v is None else repr(v)} as \"{k}\"" for k, v in r.items()) + ", 'x' as line" for r in rows)
    got = read(create).execute("select report_id, national_code, local_name, european_code, reported_length_m, vehicles_per_year, at_threshold, line from raw order by report_id").fetchall()
    assert got == [(f"r{i}", "A1", None, None, 12.5, flow, i in (0, 1, 3, 4), "x") for i, flow in enumerate(FLOWS)]  # once is a count, 301 above is a count


def test_a_table_that_cannot_be_told_stops():
    with pytest.raises(ValueError, match="no column of the table is it"):
        read("create temp table given as select 'r' as roadId_identifier, 5 as aadt")
    with pytest.raises(ValueError, match="more than one"):
        read("create temp table given as select 'r' as unroad_id, 5 as anualtflow, 6 as annualTrafficFlow")
