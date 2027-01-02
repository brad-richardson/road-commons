"""The trial with outlines from Overture: places end at the coast that is drawn, and page and tiles agree on the last zoom with outlines."""
import pathlib, re, sys

import pytest

shapely = pytest.importorskip("shapely"); np = pytest.importorskip("numpy"); pytest.importorskip("duckdb"); pytest.importorskip("pmtiles")
HERE = pathlib.Path(__file__).resolve().parent.parent / "coverage_map"
sys.path.insert(0, str(HERE))
import outlines  # noqa: E402


def test_a_place_ends_at_the_coast():
    ocean = np.array([shapely.box(0, 0, 5, 10), shapely.box(5, 0, 6, 4)], object)
    inland, by_the_sea = shapely.box(20, 0, 22, 2), shapely.box(4, 0, 10, 10)
    got = {k: g for k, _, g in outlines.ashore([("AA", "A", inland), ("BB", "B", by_the_sea)], ocean)}
    assert got["AA"].area == 4
    assert got["BB"].area == 60 - 10 - 4 and not any(got["BB"].overlaps(o) or got["BB"].contains(o) for o in ocean)


def test_page_and_tiles_agree_on_the_last_zoom():
    assert int(re.search(r"OUTLINED = (\d+)", (HERE / "page/coverage-map.js").read_text())[1]) == outlines.DEEPEST


def test_middles_in_the_sea():
    water = [shapely.box(0, 0, 10, 10), shapely.box(20, 0, 30, 10)]
    lon, lat, n = np.array([25, 5, 15, 5, -5]), np.array([5, 5, 5, 40, 5]), 2**20
    x, y = ((lon + 180) / 360 * n).astype(np.int64), ((1 - np.arcsinh(np.tan(np.radians(lat))) / np.pi) / 2 * n).astype(np.int64)
    assert outlines.in_sea(water, x, y, 20).tolist() == outlines.in_sea(water, x, y, 20, most=2).tolist() == [True, True, False, False, False]


def test_marks_of_squares_at_the_sea():
    Y = outlines.Y; side = 1 << Y.FINE; x, y = np.array([8000, 8001, 8003]), np.array([5000, 5000, 5000]); got = {}
    for deep in range(Y.FINEST, Y.FINE - 1, -1):
        for a, b in zip(x >> Y.FINEST - deep, y >> Y.FINEST - deep):
            at = (deep - Y.FINE + Y.COLORS_AT, a >> Y.FINE, b >> Y.FINE); w = got.setdefault(at, np.zeros((side, side), "<u4")); w[b % side, a % side] = 2
    more = bytes(range(256)) * (side * side // 256); got = {at: Y.gz(w.tobytes() + more) for at, w in got.items()}  # after the words the bytes of any data
    outlines.mark(got, x, y, np.array([10., 1., 5.]), np.array([False, True, True]))
    word = lambda deep, a, b: int(np.frombuffer(Y.gzip.decompress(got[deep - Y.FINE + Y.COLORS_AT, a >> Y.FINE, b >> Y.FINE])[:4 * side * side], "<u4").reshape(side, side)[b % side, a % side])
    assert [word(14, a, 5000) >> 30 for a in x] == [2, 3, 3] and word(14, 8000, 5000) & 7 == 2
    assert [word(13, a, 2500) >> 30 for a in (4000, 4001)] == [2, 3]  # most of the road of the first is on land
    assert all(Y.gzip.decompress(b)[4 * side * side:] == more for b in got.values())
