"""DiaLog, France's register of traffic orders (DATEX II) -> the view `raw`: a row per place and size of a rule that bans vehicles over a size.

What the numbers mean is said by DiaLog's own code (https://github.com/MTES-MCT/dialog: templates/api/regulations.xml.twig, translations/messages.fr.xlf). An authority fills in "La restriction s'applique aux véhicules dont le PTAC
est supérieur à ...", "Hauteur maximum", "Largeur maximum" or "Longueur maximum", and the feed writes the operator lessThanOrEqualTo beside every one of them, though it is the larger vehicles that are banned. PTAC is the
permitted weight in the vehicle's papers. A rule holds for a vehicle as soon as one of its restricted kinds fits, so each kind is a limit by itself; within one kind "Gabarit" it can have a height, a length and a width.

`n` is the number of the rule in the order and `p` that of the place in the rule, from 1, as in fr_dialog_limitations. Hours are as in the feed, in UTC.
Pieces of a line without length are dropped, as there; a place that is nothing else becomes a point."""
import datetime, html, json, zoneinfo
import xml.etree.ElementTree as ET

from .convert import lit

SIZES = {"grossVehicleWeight": "weight", "vehicleHeight": "height", "vehicleLength": "length", "vehicleWidth": "width"}
TYPE = "{http://www.w3.org/2001/XMLSchema-instance}type"
FIELDS = {"record_id": "varchar", "kind": "varchar", "said": "varchar", "several": "boolean", "vehicle_type": "varchar", "also_for": "varchar", "exempt": "varchar", "times": "varchar", "starts": "date", "ends": "date", "authority": "varchar",
          "order_number": "varchar", "entered_by": "varchar", "url": "varchar", "road_name": "varchar", "road_number": "varchar", "place": "varchar", "way": "varchar", "shape": "varchar"}


def local(e):
    return e.tag.rpartition("}")[2]


def find(e, *names):
    return [x for x in e.iter() if local(x) in names]


def texts(e, *names):
    return [html.unescape(x.text.strip()) for x in find(e, *names) if x.text and x.text.strip()]


def first(e, name):
    return next(iter(texts(e, name)), None)


def day(text):
    return datetime.datetime.fromisoformat(text).astimezone(zoneinfo.ZoneInfo("Europe/Paris")).date().isoformat()


def times(rule):
    """The days and hours a rule holds, in words, or None if always; its first day; and its last, if every one of its periods ends."""
    out, starts, ends = [], [], []
    periods = [c for c in find(rule, "conditions") if c.get(TYPE) == "ValidityCondition"]
    for c in periods:
        start, end = first(c, "overallStartTime"), first(c, "overallEndTime")
        starts += [day(start)] if start else []
        ends += [day(end)] if end else []
        said = []
        for p in find(c, "validPeriod"):
            hours = [f"{a[:5]}-{b[:5]} UTC" for a, b in zip(texts(p, "startTimeOfPeriod"), texts(p, "endTimeOfPeriod"))]
            said.append(" ".join(filter(None, [", ".join(texts(p, "applicableDay")), " and ".join(hours)])))
        words = " or ".join(filter(None, said)) + (", not on public holidays" if "publicHoliday" in texts(c, "specialDayType") else "")
        out.append((" ".join(filter(None, [start and f"from {day(start)}", end and f"until {day(end)}"])), words))
    if len({dates for dates, _ in out}) == 1:  # the dates are in valid_from and valid_to
        out = [("", words) for _, words in out]
    return "; ".join(dict.fromkeys(filter(None, (" ".join(filter(None, o)) for o in out)))) or None, min(starts, default=None), max(ends) if ends and len(ends) == len(periods) else None


def rows(path):
    for _, order in ET.iterparse(path):
        if local(order) != "trafficRegulationOrder":
            continue
        authority = next((first(a, "value") for a in order if local(a) == "issuingAuthority"), None)
        about = [authority, (first(order, "regulationId") or "").split("#")[0] or None, first(order, "source"), first(order, "publicUrl")]
        for n, rule in enumerate((e for e in order if local(e) == "trafficRegulation"), 1):
            if texts(rule, "accessRestrictionType") != ["noEntry"]:
                continue
            who = [c for c in find(rule, "conditions") if c.get(TYPE) not in ("ConditionSet", "ValidityCondition", "LocationCondition")]
            banned, exempt = ([c for c in who if first(c, "negate") == is_exempt] for is_exempt in ("false", "true"))
            size = [(SIZES[local(x)], x.text.strip(), sum(len(find(c, s)) for s in SIZES) > 1, first(c, "vehicleType")) for c in banned if c.get(TYPE) == "VehicleCondition" for x in find(c, *SIZES)]
            if not size:
                continue
            words = lambda conditions: "; ".join(dict.fromkeys(html.unescape(x.text.strip()) for c in conditions for x in c.iter() if len(x) == 0 and x.text and x.text.strip() and local(x) != "negate")) or None
            also, not_for = words([c for c in banned if not find(c, *SIZES)]), words(exempt)
            for p, g in enumerate(find(rule, "locationByOrder"), 1):
                seen = {}
                for kind, said, several, vehicle in size:
                    seen[kind] = seen.get(kind, 0) + 1
                    yield [":".join([order.get("id"), str(n), str(p), kind] + [str(seen[kind])] * (seen[kind] > 1)), kind, said, several, vehicle, also, not_for, *times(rule), *about,
                           first(g, "roadName"), first(g, "roadNumber"), first(g, "value"), first(g, "directionRelativeOnLinearSection"), first(g, "geoJsonGeometry")]
        order.clear()


def prepare(con, cfg, area, folder):
    con.execute(f"create or replace temp table places_ ({', '.join(f'{c} {t}' for c, t in FIELDS.items())})")
    data = list(rows(folder / "dialog.xml"))
    for i in range(0, len(data), 500):
        part = data[i:i + 500]
        con.execute(f"insert into places_ values {', '.join(['(' + ', '.join('?' * len(FIELDS)) + ')'] * len(part))}", [v for r in part for v in r])
    known = json.loads((folder / "state.json").read_text())["retrieved_at"][:10] if (folder / "state.json").exists() else "1900-01-01"
    con.execute(f"""create or replace temp view raw as select {lit(area)} as area, * exclude (shape), date {lit(known)} as read_on, 
        case when ST_Length(drawn) > 0 then ST_Collect(list_filter(list_transform(ST_Dump(ST_CollectionExtract(drawn, 2)), lambda d: d.geom), lambda x: ST_Length(x) > 0)) when ST_Dimension(drawn) = 1 then ST_StartPoint(ST_Dump(ST_CollectionExtract(drawn, 2))[1].geom) else drawn end as geom
        from (select *, ST_GeomFromGeoJSON(shape) as drawn from places_)""")
