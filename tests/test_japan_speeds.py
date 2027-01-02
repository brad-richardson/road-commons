"""Japan's road census fills gaps with speeds of 2015, partly from private companies. Only what was measured in 2021 may come through."""
import pathlib

import duckdb
import yaml

CFG = yaml.safe_load((pathlib.Path(__file__).parents[1] / "pipelines/jp_mlit_road_census_2021.yaml").read_text())
PEAK, OFF = "朝夕（混雑時）", "昼間（非混雑時）"


def speeds(peak, off):
    """The converted speeds for (code, number of records) of the peak and off-peak hours towards the start; the other direction has nothing."""
    row = {}
    for hours, (code, records), speed in ((PEAK, peak, "30.5"), (OFF, off, "40")):
        for way in ("上り", "下り"):
            up = way == "上り"
            row |= {f"{hours}／{way}／旅行速度計測・非計測の別": code if up else None, f"{hours}／{way}／取得件数／合計（件）": records if up else None,
                    f"{hours}／{way}／旅行速度／合計（ｋｍ／ｈ）": speed if up and code else None}
    row |= {f"昼間１２時間平均旅行速度（時間帯別交通量加重）／{way}（ｋｍ／ｈ）": "36" if way == "上り" else None for way in ("上り", "下り")}
    given = ", ".join(f"{'null' if v is None else repr(v)}::varchar as \"{k}\"" for k, v in row.items())
    names = ("speed_peak_kmh", "speed_offpeak_kmh", "speed_12h_kmh")
    return duckdb.sql(f"select {', '.join(CFG['extra'][n] for n in names)} from (select {given})").fetchall()[0]


def test_only_speeds_measured_in_2021_come_through():
    assert speeds(("1", "12"), ("1", "50")) == ([30.5, None], [40.0, None], [36.0, None])
    assert speeds(("3", None), ("3", None)) == (None, None, None)              # the census of 2015
    assert speeds(("2", None), ("1", "50")) == (None, [40.0, None], None)      # the 12 h mean holds both, so it goes too
    assert speeds(("1", None), ("1", "50")) == (None, [40.0, None], None)      # a test drive
    assert speeds((None, None), (None, None)) == (None, None, None)
