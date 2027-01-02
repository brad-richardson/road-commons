"""areas/progress.py: the history of the coverage, read out of COVERAGE.md as it was on each day."""
import csv, importlib.util, pathlib, re

ROOT = pathlib.Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("progress", ROOT / "areas/progress.py")
progress = importlib.util.module_from_spec(spec)
spec.loader.exec_module(progress)

TEXT = """| Continent | Roads, km | Limits, real, open | Share | Volumes, official, open |
|---|--:|--:|--:|--:|
| Asia | 18,162,054 |  |  | 12 s |
| **World** | 42,253,899 | 2,470,346 + 330 s + 49,067 l | **5.8%** | 3,616,205 + 989 r |

| Continent | Roads, km | Surface, real, open |
|---|--:|--:|
| **World** | 42,253,899 | 8,364,920 |

| Country | Roads, km | Limits, real, open |
|---|--:|--:|
| Peru | 175,589 | yes, km unknown |
"""


def test_only_measured_km_count():
    assert [progress.km(c) for c in ("2,470,346 + 330 s", "**8,364,920**", "12 s", "yes, km unknown", "")] == ["2470346", "8364920", "", "", ""]


def test_both_tables_of_continents_go_into_one_row_and_countries_into_none():
    got = progress.by_area(TEXT)
    assert set(got) == {"Asia", "World"}
    assert got["World"] == {"roads_km": "42253899", "limits_km": "2470346", "volumes_km": "3616205", "surface_km": "8364920"}
    assert got["Asia"]["limits_km"] == got["Asia"]["volumes_km"] == ""


def test_the_tables_of_today_can_still_be_read():
    """A column of COVERAGE.md with another name would leave the history empty from that day on."""
    world = progress.by_area((ROOT / "COVERAGE.md").read_text(encoding="utf-8"))["World"]
    assert set(world) == {"roads_km", *progress.COLUMNS}
    assert all(world[c] for c in progress.SHOWN)


def test_each_day_is_there_once_and_in_order():
    with open(ROOT / "areas/progress.csv", newline="", encoding="utf-8") as f: rows = list(csv.DictReader(f))
    keys = [(r["date"], r["area"]) for r in rows]
    assert len(set(keys)) == len(keys) and [d for d, _ in keys] == sorted(d for d, _ in keys)
    assert all(re.fullmatch(r"20\d\d-\d\d-\d\d", d) for d, _ in keys)
