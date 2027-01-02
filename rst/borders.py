"""The borders that `rst.release check` holds every table against: countries and their states or provinces from Overture's divisions, land only, each with a margin of 0.2 degrees around it.

uv run python -m rst.borders [<file or folder of division_area>]     writes $RST_DATA/borders/overture_borders.parquet (11 MB)

Without an address it reads them from Overture's public bucket, 8 files of 4.6 GB together, of which it needs a part. Overture's divisions are under the ODbL and come in part from
OpenStreetMap. The file stays on this computer; what the check prints are numbers of rows. Natural Earth's ne_10m_admin_1_states_provinces.shp (public domain, https://www.naturalearthdata.com/downloads/10m-cultural-vectors/) can be
used in its place, with --borders. It is coarser: small islands are missing, and its Finnish regions are those of before 2021."""
import argparse, contextlib

from . import places, safely
from .convert import connect, lit
from .offline import overture

RELEASE = "2026-12-16.0"
BUCKET = f"s3://overturemaps-us-west-2/release/{RELEASE}/theme=divisions/type=division_area/*"
SLACK = 0.2  # degrees; some coasts and borders are coarse, and a bridge or a ferry quay is not land
OWN_CODE = {"FI-01": "AX", "FR-971": "GP", "FR-972": "MQ", "FR-973": "GF", "FR-974": "RE", "FR-976": "YT", "FR-BL": "BL", "FR-MF": "MF", "FR-PM": "PM", "US-PR": "PR"}  # areas of ours that the borders have as a country of its own


def path():
    return places.folder("RST_DATA") / "borders/overture_borders.parquet"


def make(con, src, dst):
    """One row per country and per state: `country`, `state` (null for the country) and `near`, the land with its margin. ST_Simplify alone would drop every small island."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    safely.table(con, f"""select upper(country) as country, case when subtype = 'region' then upper(region) end as state, ST_Union_Agg(ST_Buffer(ST_SimplifyPreserveTopology(geometry, 0.02), {SLACK})) as near
        from read_parquet({lit(src)}) where is_land and subtype in ('country', 'dependency', 'region') and (subtype <> 'region' or region is not null) group by 1, 2 order by 1, 2""", dst, "format parquet, compression zstd", once=True)


def read(con, file):
    """SQL for the same three columns, from what make() wrote or from Natural Earth's shapefile."""
    if str(file).endswith(".parquet"):
        return f"select country, state, near from read_parquet({lit(file)})"
    shapes = f"(select iso_a2 country, iso_3166_2 state, ST_Buffer(ST_SimplifyPreserveTopology(geom, 0.02), {SLACK}) near from ST_Read({lit(file)}))"
    return f"select country, state, near from {shapes} union all select country, null, near from {shapes}"


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("source", nargs="?", default=BUCKET)
    a = p.parse_args()
    con = connect()
    with overture(con) if a.source.startswith("s3://") else contextlib.nullcontext():
        make(con, a.source, path())
    print(path(), *con.execute(f"select count(distinct country), count(state) from read_parquet({lit(path())})").fetchone(), f"{path().stat().st_size:,} bytes")
