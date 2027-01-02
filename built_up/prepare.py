"""Makes the small files that finland.py and last_signs.py read.

    uv run --with duckdb built_up/prepare.py fi <raw Digiroad folder with FI-xx/*.zip> <out folder> [FI-xx ...]
    uv run --with duckdb built_up/prepare.py nl <converted NL.parquet> <NDW signs.csv.gz> <WEG_CATV2.csv> <out folder>

fi: links_*, signs_*, limits_*.parquet for each region (not Åland, whose file has no signs), then net.parquet and signs.parquet. In Digiroad's signs, LIIKSUUNTA 4 faces traffic along the link and 3 against it (found by comparing C32 with the limit ahead: 8,358 of 8,857 agree).
nl: net.parquet and signs.parquet; net_m.parquet and signs_m.parquet for the second draw (motorway sections and their limit signs).
"""
import glob
import os
import pathlib
import sys
import zipfile

import duckdb

sys.path[:0] = [str(pathlib.Path(__file__).resolve().parent.parent)]
import rst  # noqa: E402, F401  GDAL asks no host by itself (rst/offline.py)

country, *rest = sys.argv[1:]
db = duckdb.connect(config={"geometry_minimum_shredding_size": -1})
db.execute("install spatial; load spatial; set threads = 3; set memory_limit = '4GB'")


def finland(raw, out, *regions):
    os.makedirs(out, exist_ok=True)
    for z in sorted(glob.glob(f"{raw}/FI-*/[A-Z]*.zip")):
        area = z.split("/")[-2]
        if area == "FI-01" or regions and area not in regions:
            continue
        names = zipfile.ZipFile(z).namelist()

        def src(layer):
            return " union all by name ".join(f"select * from ST_Read('/vsizip/{z}/{n}')" for n in names if n.endswith(f"/{layer}.shp"))

        db.execute(f"""copy (select LINK_ID id, KUNTAKOODI muni, TOIMINN_LK::int cls, HALLINN_LK::int adm, LINKKITYYP::int typ, AJOSUUNTA::int way, LINK_TILA::int state, TIENIMI_SU name, TIENUMERO road, len,
            round(ST_X(ST_StartPoint(g)), 1) x1, round(ST_Y(ST_StartPoint(g)), 1) y1, round(ST_X(ST_EndPoint(g)), 1) x2, round(ST_Y(ST_EndPoint(g)), 1) y2
            from (select *, ST_Force2D(geom::geometry) g, ST_Length(geom::geometry) len from ({src('DR_LINKKI')}))) to '{out}/links_{area}.parquet' (format parquet)""")
        db.execute(f"""copy (select TYYPPI t, LINK_ID id, SIJAINTI_M::double m, LIIKSUUNTA::int dir, ARVO::varchar v, TILA::varchar state, ST_X(geom::geometry) x, ST_Y(geom::geometry) y from ({src('DR_LIIKENNEMERKIT')})
            where TYYPPI in ('E22', 'E23') or TYYPPI like 'C3%' or TYYPPI in ('E1', 'E2')) to '{out}/signs_{area}.parquet' (format parquet)""")
        db.execute(f"""copy (select ID lid, LINK_ID id, ALKU_M::double a, LOPPU_M::double b, VAIK_SUUNT::int dir, ARVO::int v from ({src('DR_NOPEUSRAJOITUS')})) to '{out}/limits_{area}.parquet' (format parquet)""")
        print(area, [db.execute(f"select count(*) from '{out}/{k}_{area}.parquet'").fetchone()[0] for k in ("links", "signs", "limits")], flush=True)
    db.execute(f"""copy (select distinct on (id) id, x1, y1, x2, y2, len, name from '{out}/links_*.parquet' where cls not in (7, 8) and typ not in (8, 9, 12, 13) and state not in (1, 2) and len > 0) to '{out}/net.parquet' (format parquet)""")
    db.execute(f"""copy (select distinct id, m, dir = 4 up, case t when 'C32' then 'limit ' || coalesce(v, '?') when 'C33' then 'end of limit ' || coalesce(v, '?') when 'C34' then 'zone ' || coalesce(v, '?')
        when 'C35' then 'end of zone ' || coalesce(v, '?') when 'E22' then 'TOWN' when 'E23' then 'TOWN ENDS' end what
        from '{out}/signs_*.parquet' where dir in (3, 4) and t in ('C32', 'C33', 'C34', 'C35', 'E22', 'E23')) to '{out}/signs.parquet' (format parquet)""")


def netherlands(limits, signs, kinds, out):
    os.makedirs(out, exist_ok=True)
    db.execute(f"""create table p as select route_id::bigint id, route_from a, route_to b, functional_class_original bst, road_name name, round(ST_X(ST_StartPoint(g)), 6) x1, round(ST_Y(ST_StartPoint(g)), 6) y1,
        round(ST_X(ST_EndPoint(g)), 6) x2, round(ST_Y(ST_EndPoint(g)), 6) y2 from (select *, geometry::geometry g from read_parquet('{limits}'))""")
    # no paths for walkers, cyclists, horses, no bus lanes
    db.execute(f"""copy (select id, arg_min(x1, a) x1, arg_min(y1, a) y1, arg_max(x2, b) x2, arg_max(y2, b) y2, max(b)::double len, any_value(name) name from p
        where coalesce(bst, '') not in ('FP', 'VP', 'VZ', 'CADO', 'RP', 'VV', 'BU', 'FB', 'VPP') group by id) to '{out}/net.parquet' (format parquet)""")
    db.execute(f"""copy (select distinct s.id, round(f * len, 1) m, dir = 'H' up, case code when 'H1' then 'TOWN' when 'H2' then 'TOWN ENDS' when 'G1' then 'MOTORWAY' when 'G2' then 'MOTORWAY ENDS' when 'G3' then 'EXPRESSWAY' when 'G4' then 'EXPRESSWAY ENDS'
        else case when code like 'A2%' or zone = 'ZE' then 'end of ' || if(zone = 'ZE' or code = 'A2(Zone)', 'zone ', 'limit ') when zone in ('ZB', 'ZH', 'ZO') then 'zone ' else 'limit ' end || coalesce(v, '?') end what
        from (select rvvCode code, blackCode v, zoneCode zone, roadSectionId::bigint id, fraction::double f, drivingDirection dir from read_csv('{signs}', all_varchar = true)
            where rvvCode in ('A1', 'A2', 'A2(Zone)', 'H1', 'H2', 'G1', 'G2', 'G3', 'G4') and status = 'PLACED' and removedOn is null) s
        join '{out}/net.parquet' n on n.id = s.id where dir in ('H', 'T') and f is not null) to '{out}/signs.parquet' (format parquet)""")
    db.execute(f"copy (select * from '{out}/net.parquet' where id in (select WVK_ID::bigint from read_csv('{kinds}', all_varchar = true) where WEG_CAT = 'autosnelweg')) to '{out}/net_m.parquet' (format parquet)")
    db.execute(f"copy (select * from '{out}/signs.parquet' where id in (select id from '{out}/net_m.parquet') and what like 'limit %' and what <> 'limit ?') to '{out}/signs_m.parquet' (format parquet)")


{"fi": finland, "nl": netherlands}[country](*rest)
