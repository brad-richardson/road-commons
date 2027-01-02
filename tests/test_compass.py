"""compass(line, word) of rst/convert.py: along the line or against it, from the publisher's word for the direction of travel."""
import pytest

from rst.convert import connect

EAST = "LINESTRING(145 -37, 145.1 -37)"


@pytest.mark.parametrize("line, word, way", [
    (EAST, "East", "forward"), (EAST, "west", "backward"), (EAST, "NORTH EAST", "forward"), (EAST, "south west", "backward"),
    (EAST, "north", None), (EAST, "south", None),  # across the line: not clear
    (EAST, "up", None), (EAST, None, None), (None, "east", None), ("LINESTRING EMPTY", "east", None),
    ("LINESTRING(145 -37, 145 -36.9)", "north", "forward"), ("LINESTRING(145 -37, 145 -37.1)", "north", "backward"), ("LINESTRING(145 -37, 144.99 -36.9)", "north", "forward"),  # over 0 degrees
    ("LINESTRING(145 -37, 145.1 -37, 145 -37)", "east", None),  # ends where it began
    ("MULTILINESTRING((145 -37, 145.1 -37), (145.1 -37, 145.2 -37))", "west", "backward"),
    ("MULTILINESTRING((145 -37, 145.1 -37), (145.2 -37, 145.1 -37))", "east", None),  # parts that do not follow each other have no one way
    ("MULTILINESTRING((145.1 -37, 145.2 -37), (145 -37, 145.1 -37))", "east", None)])
def test_compass(line, word, way):
    assert connect().execute("select compass(?::varchar::geometry, ?::varchar)", [line, word]).fetchone()[0] == way
