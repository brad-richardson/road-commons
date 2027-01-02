"""Digiroad's seven layers "Suurin sallittu ...", the vehicle bans (Ajoneuvokohtainen rajoitus) and the traffic signs of the same kinds, of one region -> one row per limit, in the view `raw`.

A region's zip has a folder per part, and a part has only the layers in which it has something, so the layers are looked up in the zip.
Columns of `raw`: record_id (`height:<ID>`; `axle_group_weight:<ID>:2` for two axles; `ban:<ID>:4` for trucks, as one id can ban several kinds; `sign:<ID>`), kind, layer, said (the publisher's number or
text), unit, axles, banned and let_through (codes), in_force, in_words (hours), the place on the road link, the facts of a sign, and the facts of the link. Where a sign has no
number but a text, that is read as it stands on the road: with the unit in it, else metres or tonnes. Some bans of trucks are in the zip of FI-19 twice, alike in every field; they are kept once."""
import pathlib, re, zipfile

from .convert import lit

LAYERS = {"DR_SUURIN_SALLITTU_KORKEUS": ("height", "cm"), "DR_SUURIN_SALLITTU_LEVEYS": ("width", "cm"), "DR_SUURIN_SALLITTU_PITUUS": ("length", "cm"), "DR_SUURIN_SALLITTU_MASSA": ("weight", "kg"),
          "DR_YHDISTELMAN_SUURIN_SALLITTU_MASSA": ("combination_weight", "kg"), "DR_SUURIN_SALLITTU_AKSELIMASSA": ("axle_weight", "kg"), "DR_SUURIN_SALLITTU_TELIMASSA": ("axle_group_weight", "kg"),
          "DR_AJONEUVOKOHTAINEN_RAJOITUS": ("ban", None)}
SIGNS = {"C3": ("ban", None), "C4": ("ban", None), "C21": ("width", "cm"), "C22": ("height", "cm"), "C23": ("length", "cm"), "C24": ("weight", "kg"), "C25": ("combination_weight", "kg"), "C26": ("axle_weight", "kg"), "C27": ("axle_group_weight", "kg")}
LINKS, POINTS = "DR_LINKKI", "DR_LIIKENNEMERKIT"
PLATES = range(1, 6)  # additional plates of a sign


def layers(folder, ending):
    """[(layer, GDAL path)] of the wanted layers in the region's zip."""
    [path] = [p for p in pathlib.Path(folder).glob("*.zip") if not p.name.startswith("._")]
    with zipfile.ZipFile(path) as z:
        names = sorted(z.namelist())
    return [(m[1], f"/vsizip/{path}/{n}") for n in names if (m := re.search(rf"/(DR_\w+)\.{ending}$", n)) and m[1] in (*LAYERS, LINKS, POINTS)]


def rows(folder, ending="shp"):
    """SQL for the rows of all layers; from the attribute tables alone (`dbf`) they have no geometry."""
    out, geom = [], "geom" if ending == "shp" else "null::geometry geom"
    for layer, path in layers(folder, ending):
        same = f"{lit(layer)} layer, ID::varchar id, LINK_ID::varchar link, KUNTAKOODI::varchar municipality, MUOKKAUSPV::varchar edited, {geom} from "
        read = f"ST_Read({lit(path)})"
        if layer == POINTS:
            pick = lambda i: "case TYYPPI " + " ".join(f"when '{c}' then '{v[i]}'" for c, v in SIGNS.items() if v[i]) + " end"
            plates = "nullif(concat_ws('; ', " + ", ".join(f"nullif(concat_ws(' ', KILPITYYP{n}::varchar, nullif(trim(KILPI_TXT{n}::varchar), ''), KILPIARVO{n}::varchar), '')" for n in PLATES) + "), '')"
            out.append(f"""select {pick(0)} kind, 'sign:' || ID record_id, said, coalesce(nullif(lower(regexp_extract(said, '^[0-9., ]+(cm|m|t|kg)[.]?$', 1, 'i')), ''), case when nullif(ARVO::varchar, '') is null then replace(replace({pick(1)}, 'cm', 'm'), 'kg', 't') else {pick(1)} end) unit,
                TYYPPI::varchar sign, nullif(trim(PAAMERKTXT::varchar), '') sign_text, TILA::int state, SIJAINTITR::int stands, LIIKSUUNTA::int side, SIJAINTI_M::double alku, nullif(ENS_VO_PV::varchar, '') from_day, nullif(VIIM_VO_PV::varchar, '') to_day,
                {plates} plates, [{', '.join(f'KILPITYYP{n}::varchar' for n in PLATES)}] plate_kinds, {same} (select *, case when nullif(ARVO::varchar, '') is null then nullif(trim(PAAMERKTXT::varchar), '') else ARVO::varchar end said from {read}) where TYYPPI in {tuple(SIGNS)}""")
        elif layer != LINKS:
            kind, unit = LAYERS[layer]
            place = f"ALKU_M::double alku, LOPPU_M::double loppu, VAIK_SUUNT::int side, {same}{read}"
            if kind == "ban":
                out.append(f"""select distinct 'ban' kind, 'ban:' || ID || ':' || KIELL_AJON record_id, KIELL_AJON::int banned, nullif(trim(POIKKEUS::varchar), '') let_through, VOIM_AIKA::varchar as in_force, VOIM_AIKA_::varchar as in_words, {place}""")
            elif kind == "axle_group_weight":
                out += [f"select '{kind}' kind, '{kind}:' || ID || ':{n}' record_id, M_{n}AKSELI::varchar said, '{unit}' unit, {n} axles, {place} where M_{n}AKSELI is not null" for n in (2, 3)]
            else:
                out.append(f"select '{kind}' kind, '{kind}:' || ID record_id, ARVO::varchar said, '{unit}' unit, {place}")
    blank = """select null::varchar kind, null::varchar record_id, null::varchar said, null::varchar unit, null::int axles, null::int banned, null::varchar let_through, null::varchar as in_force, null::varchar as in_words, null::varchar sign,
        null::varchar sign_text, null::int state, null::int stands, null::int side, null::double alku, null::double loppu, null::varchar from_day, null::varchar to_day, null::varchar plates, null::varchar[] plate_kinds, null::varchar layer, null::varchar id where false"""
    return " union all by name ".join([blank, *out])


def prepare(con, cfg, area, folder):
    links = " union all ".join(f"""select LINK_ID::varchar link, coalesce(TIENIMI_SU, TIENIMI_RU)::varchar road_name, TIENUMERO::varchar road_number, AJOSUUNTA::int one_way, HALLINN_LK::int authority,
        TOIMINN_LK::int class, LINKKITYYP::int link_type, LINK_TILA::int built, SILTA_ALIK::int level from ST_Read({lit(path)})""" for layer, path in layers(folder, "dbf") if layer == LINKS)
    con.execute(f"create or replace temp table links as select * from ({links}) qualify row_number() over (partition by link) = 1")
    con.execute(f"""create or replace temp view raw as select {lit(area)} area, r.* exclude geom, l.* exclude link, ST_Transform(ST_Force2D(geom), 'EPSG:3067', 'EPSG:4326') line
        from ({rows(folder)}) r left join links l using (link)""")


def check_table(con, cfg, areas, raw, tmp):
    """`limits`: the same layers without their shapes, for `expected`; `again`: with them, for `sample`."""
    here = lambda a: raw / a if (raw / a).is_dir() else raw
    con.execute("create or replace temp table limits as " + " union all by name ".join(f"select * exclude geom from ({rows(here(a), 'dbf')})" for a in areas))
    con.execute("create or replace temp table again as " + " union all by name ".join(f"select * from ({rows(here(a))})" for a in areas))
