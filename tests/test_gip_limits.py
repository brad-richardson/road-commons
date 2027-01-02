"""Limits and bans of lorries in the Austrian GIP: two files with the same limits, and three kinds of bans."""
import gzip

import pytest

from rst import convert, gip_limits

HEAD = ["OBJECT_ID", "SHORT_ID", "MAX_WIDTH", "MAX_HEIGHT", "MAX_WEIGHT", "MAX_LENGTH", *(f"ACCESS_TRUCK{n}_{w}" for n in (3500, 7500, 16000) for w in ("TOW", "BKW")), *(f"ABUTTER_TRUCK{n}" for n in (3500, 7500, 16000))]


def write(folder, name, head, rows):
    lines = ["tbl;X", ";".join(["atr", *head]), "frm;" + ";".join("s" for _ in head), f"num;{len(rows)}", *(";".join(["rec", *map(str, r)]) for r in rows)]
    (folder / name).write_bytes(gzip.compress(("\ufeff" + "\r\n".join(lines) + "\r\n").encode()))


def run(tmp_path, trucks, links, bans=(), parts=()):
    write(tmp_path, "truck.txt.gz", HEAD, trucks)
    write(tmp_path, "zone_bans.txt.gz", ["OBJECT_ID", "TRUCK_RESTRICTION_ID", "FEATURE_NAME", "NAME_TEXT", "TRUCK_TYPE"], bans)
    write(tmp_path, "zone_links.txt.gz", ["SHORT_ID", "REFERENCE_OBJECT_ID", "LINK_SHORT_ID", "EDGE_DIRECTION", "TRUCK_RESTRICTION_DIRECTION"], parts)
    con = convert.connect()
    values = ", ".join(f"({i}, 'x', 'AT3', {tow}, {bkw}, {ab}, {h}, {w})" for i, tow, bkw, ab, h, w in links)
    con.execute(f"create temp view raw as select *, -1.0 as max_width from (values {values}) t(short_id, object_id, regional_code, access_tow, access_bkw, abutter_car, max_height, max_weight)")
    gip_limits.prepare(con, {}, "AT", tmp_path)
    return {r[0]: r[1:] for r in con.execute("select rid, value, way, differ from raw").fetchall()}


FREE, NONE = [1] * 6, [-1] * 3


def test_the_lower_of_two_files_counts(tmp_path):
    r = run(tmp_path, [["a", 1, -1, 3.8, -1, 12, *FREE, *NONE], ["b", 2, -1, -1, 16, -1, *FREE, *NONE]], [(1, 4, 4, 0, 3.5, -1), (2, 4, 4, 0, 0, 16), (3, 4, 4, 0, 4.0, -1)])
    assert r == {"height:1": (3.5, "unknown", True), "length:1": (12, "unknown", False), "weight:2": (16, "unknown", False), "height:3": (4, "unknown", True)}


def test_bans(tmp_path):
    trucks = [["a", 1, *[-1] * 4, *[-1] * 6, *NONE], ["b", 2, *[-1] * 4, 1, -1, 1, -1, 1, -1, *NONE], ["c", 3, *[-1] * 4, *FREE, -1, 1, 1], ["d", 4, *[-1] * 4, *[-1] * 6, *NONE], ["e", 5, -1, -1, 7.5, -1, *[-1] * 6, *NONE]]
    links = [(1, 4, 4, 0, -1, -1), (2, 4, 4, 0, -1, -1), (3, 4, 4, 0, -1, -1), (4, 0, 0, 0, -1, -1), (5, 4, 4, 0, -1, 7.5)]
    r = run(tmp_path, trucks, links, [["z", 9, "", "LKW Ausnahme 26t", 2], ["y", 8, "", "BN - LKW Verbot", 1]], [[70, "z", 1, 1, 1], [71, "y", 2, 0, 1], [72, "y", 3, 0, 2]])
    assert {k: v[:2] for k, v in r.items()} == {"access:both:1": (3.5, "both"), "access:backward:2": (3.5, "backward"), "through:3": (7.5, "unknown"), "weight:5": (7.5, "unknown"),  # 4: closed to cars too; 5: a weight limit says why
                                                "zone:70": (None, "forward"), "zone:71": (3.5, "backward"), "zone:72": (3.5, "both")}


def test_a_table_with_rows_missing_is_refused(tmp_path):
    write(tmp_path, "truck.txt.gz", ["SHORT_ID"], [[1]])
    text = gzip.decompress((tmp_path / "truck.txt.gz").read_bytes()).replace(b"num;1", b"num;2")
    (tmp_path / "truck.txt.gz").write_bytes(gzip.compress(text))
    with pytest.raises(ValueError, match="1 rows, it says 2"):
        gip_limits.table(convert.connect(), "truck_", tmp_path / "truck.txt.gz")
