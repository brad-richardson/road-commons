"""A time of the publisher becomes the same day on every computer."""
import pathlib, re

from rst import convert

PIPELINES = pathlib.Path(__file__).resolve().parent.parent / "pipelines"


def test_the_clock_of_a_conversion_is_utc():
    con = convert.connect()
    assert con.execute("select current_setting('timezone'), strftime(to_timestamp(1276819200), '%Y-%m-%d'), year(timestamptz '2020-01-01 00:00:00+00')").fetchone() == ("UTC", "2010-06-18", 2020)


def test_milliseconds_are_read_as_utc():
    assert [p.name for p in PIPELINES.glob("*.yaml") if re.search(r"\bto_timestamp\(", p.read_text(encoding="utf-8"))] == []  # epoch_ms() knows no time zone
