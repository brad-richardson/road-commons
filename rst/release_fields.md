# What the columns mean

Every table of one type has the same columns in the same order. `applies_when` is only there if the source has such limits, and `geometry` and `bbox` only if the publisher gives lines or points.
An empty cell means that the publisher does not say.

Columns marked O have the name, the type and the meaning of [Overture Maps' road segments](https://docs.overturemaps.org/schema/reference/transportation/segment/), schema 2.1.0. The others are ours. The only values that Overture's schema does not know are six words in `road_surface`. No row was matched to Overture's map.

## The index and the lists beside it

`index.csv` and `index.parquet` have one row for each table, `SOURCES.csv` one for each source.

| Column | In plain words |
|---|---|
| `dataset`, `type` | our short name for the source, the same as `sources[1].dataset` in the rows; the kind of data: `speed_limits`, `speed_limit_areas`, `traffic` or `road_attributes` |
| `country`, `state`, `state_name` | ISO 3166 codes in small letters, as in the paths; in the tables they are in capitals. Sweden's counties have their own numbers (`01` is Stockholm). `countrywide`: the source is for a whole country, though not always for every road in it |
| `info_page`, `download_page` | the publisher's page about the data; the file or service we read (the first, if there are several) |
| `last_pulled`, `source_updated`, `update_frequency` | the last day we looked for the data, in US Central time; what the publisher says about its age and how often it changes |
| `terms_checked` | the day we last read the licence |
| `format`, `schema_version` | what the publisher gives; the version of the columns below |
| `release`, `last_changed_in` | the release in whose folder the file stands; the one in which the table last changed. If that is an older one, the file is the same there, byte for byte, with the same `sha256`. `last_changed_in` is in the table's own metadata too |
| `fingerprint` | a mark that changes when the rows, the columns, the licence or the notes of a table do |
| `km` | length of all rows with a value, measured on the lines as drawn. A road with a row for each direction counts twice. Points have 0. Only where a publisher gives no lines (`shape` is `none`) is it the publisher's own length |
| `km_once` | the same with each stretch of line counted once within the table; empty where that was not worked out. A divided road drawn as two lines has both. In `road_attributes` it is one side of the road only, where the publisher marks the other or we know which rows are drawn for both |
| `km_doubtful`, `km_left_out` | the part of `km` that is probably wrong; the part that is the other side of a divided road, a road not built yet, a ferry line, or left to the other year of HPMS |
| `basis`, `flags` | rows and km for each kind of value and each warning |
| `attributes` | only for `road_attributes`: for each column the rows and km with a value, the km of one side of the road, each stretch once (`km_one_side`), and of these the km that do not look filled in (`km_not_suspected`) |

In `SOURCES.csv`, `years` is the first and last `year` in the tables; it is empty where the publisher names no year.

In `SOURCES.csv`, `km_limits`, `km_volumes` and `km_attributes` (any attribute at all) are `km_once`, or `km` where that is empty, without `km_left_out`. The same road can be in two sources, so do not add them up; `README.md` has totals without that.

`heavy_vehicles` in the same two files says which vehicles `heavy_share_pct` counts there. It is empty where no share is given.

`origin_of_values` in `SOURCES.csv` and in each `metadata.json` says who made the values, as far as the publisher's own papers tell, with the address where it stands. It is our short summary, not the publisher's words, except in quotation marks.
It is empty where we do not know: the licence says only what the publisher allows, not where the values come from.
{{?road_attributes}}
`attributes.csv` has a row for each place, source and column of `road_attributes`: `km_of_road` is the road in the table, one side of divided roads, that has any value at all; `km_with_value` the part where this column has one; `share` the
second by the first; `km_not_filled_in` the part that does not look filled in. A road about which the publisher says nothing is in none of these.
{{/road_attributes}}
`changes.csv` has every table with `new`, `changed`, `same_rows`, `unchanged` or `gone`. `same_rows`: its rows and notes are those of the release before, and only the file is another, because every table got a new column or a table beside it changed. `reason` says why a table is gone. Its old file stays in the older releases as long as these are online, unless `withdrawn.csv` names it.
{{?row_changes}}
`row_changes.parquet` says what became of `row_key` in the tables that are in both releases and changed. A key that is not listed is still there, on a row that says the same about the same line; its value can be another.
Tables that are new or gone are in `changes.csv` only.

| Column | In plain words |
|---|---|
| `dataset`, `country`, `state`, `type` | the table, as in the index |
| `row_key` | the key |
| `change` | `added`: new in this release. `gone`: no longer there; the stretch has ended, was cut otherwise, or is drawn so differently that we cannot say it is the same. `carried`: the same stretch, though the row now says something else about its place |
| `how` | for `carried`: `direction`, the row said a direction before and says `unknown` now, and is the same record on the same line; `reference`, the publisher's place, direction and condition are the same and the new line lies beside the old one; `drawing`, the reference changed, and ends, length and course of the line did not |
| `record_before`, `record_now` | the publisher's own number of the row, `sources[1].record_id`, in the release before and in this one |

A key that is gone can come back in a later release, and then it is `added` again: only if a row says exactly what the first row with that key said, about the same line. So it means the same stretch as before. A row that comes back otherwise has a new key.
No key is ever given to another stretch.
{{/row_changes}}

## In every table

| Column | In plain words |
|---|---|
| `id` (O) | always empty: the row was not matched to a road of Overture |
{{?row_key}}| `row_key` | names this stretch of road at this publisher, for one direction and condition. It stays the same in later releases as long as the stretch is there, stands once in a table, and says nothing about the value |
{{/row_key}}| `names` (O) | `names.primary` is the name of the road or street, as published. Empty where the publisher writes that there is none, such as `Unnamed Rd`, `None` or `*****`, and without padding signs and codes (HPMS in Arizona); the publisher's text is then in `extra.road_name_original` (HPMS: for some of these only in the publisher's file) |
| `country`, `region` (O) | by ISO 3166: `CA`, and `CA-ON` where the table is for a state or province |
| `routes` (O) | road numbers on the signs, one entry each: `routes[1].ref` is `E 6`. Empty where the publisher has no number, such as `0`, `OH-` or an identifier (`US-1634774632`), and on Tennessee's US highways, where it gives the number of a state route. Some Interstates of Tennessee have `I-` in place of `US-`; the text before is then in `extra.road_ref_original` |
| `subclass` (O) | `link` for a slip road, else empty |
| `county` | the publisher's code for the county or district. Sweden's publisher gives none: there it is ours, by a coarse outline of the counties, and near a border it can be the neighbour's |
| `route_id`, `route_from`, `route_to` | where the piece lies on a route, in the publisher's own numbering and unit |
| `direction` | which traffic the row is for: `both` directions; `forward` or `backward`, along or against the way the line is drawn; `one_way`, one direction, not known which; `unknown` |
| `road_type` | `one_way`, `two_way`, `ramp` (a slip road) and a few others, where the publisher says so |
| `functional_class`, `functional_class_original` | kind of road in words, and the publisher's code for it |
| `length_source_m` | length in metres that the publisher gives |
| `length_m` | length in metres of the line as drawn; 0 or empty for a point |
| `year` | year the publisher says the value is for. Empty where the publisher names none, as for many speed limits: the day we downloaded the data stands in `sources[1].version` and is not that year |
| `basis` | how the value came about: `posted`, `statutory_default`, `counted`, `estimated` or `unknown`; see "Kinds of value" |
| `quality_flags` | list of warnings, empty if there are none; see "Warnings". A row without flags passed all tests, which does not prove it right |
| `extra` | other facts from the same source as JSON, under names that differ from source to source; see below |
| `sources` (O) | one entry. `dataset` is our short name for the source, as in `SOURCES.csv` and the index; `record_id` the publisher's own number for this row, which can change from release to release: give it when you report a fault; `license` the short name (SPDX) of the licence; `version` the day we downloaded the source, in UTC |
| `geometry` | the line or point, in longitude and latitude (EPSG:4326) |
| `bbox` (O) | the box around it, `xmin`, `ymin`, `xmax`, `ymax` in degrees, a meter or so too large. Ask for it first, `bbox.xmin <= … AND bbox.xmax >= …`, and a program reads only the parts of a file that are near; the box can touch your area where the line does not. Empty where there is no line |

## Only in the combined files

The files that `combined.json` lists have the columns of all types, each in every file, so that a folder of them is one table for any program. In a row those of the other types are empty. These stand in front:

| Column | In plain words |
|---|---|
| `type` | the kind of data: `speed_limits`, `speed_limit_areas`, `traffic` or `road_attributes`. It stands in the name of the folder and not in the file; DuckDB adds it with `hive_partitioning = true` |
| `dataset`, `publisher`, `license`, `license_url`, `attribution` | the source, as in the index, on every row |
| `source_file` | the table that the row comes from. Together with `row_key` it names one row |
| `geometry_hash` | the same in all rows that are drawn on the same line or point, to about 1 cm. Within one publisher it brings a limit, a volume and a surface together. A line can have several rows of a kind, for each direction, condition or year. It says nothing about roads that two publishers draw differently, and it changes when a line is drawn anew; to follow a stretch from release to release use `row_key`. Empty where there is no line or point |

`geometry_hash` follows from the line alone, so you can make it for the other tables too, in DuckDB: `left(md5(ST_AsWKB(ST_ReducePrecision(geometry, 1e-7))), 16)`. For the few lines shorter than 1 cm, which are empty after that, take `geometry` as it is.

## Kinds of value: `basis`

| `basis` | A limit | A volume |
|---|---|---|
| `posted` | set for this road by a sign, an order or a register | |
| `statutory_default` | nobody set a limit for this road; the general rule for such roads applies | |
| `counted` | | measured on this section |
| `estimated` | the publisher worked it out, for example from the kind of road | the publisher worked it out from other counts, or by a model |
| `unknown` | the publisher does not say | the publisher does not say |

A row with `unknown` can have the flag `differs_from_general_limit`: the limit is none of those that the law sets for roads in general, so somebody must have set it for this road. This is inferred from the value; the publisher does not
say so. Only a few countries were tested for it, and a limit without the flag proves nothing. Road attributes have no `basis`, because no source says how a value was made.

## Speed limits: `speed_limits.parquet`

| Column | In plain words |
|---|---|
| `speed_limit_original` | the limit exactly as published, also if it is a code or a text |
| `speed_limit_unit` | `km/h` or `mph` |
| `speed_limit` | the limit as a number, in that unit |
| `speed_limits` (O) | the same limit as a rule, if it was set for this road as far as anybody knows: `max_speed`, `is_max_speed_variable`, and in `when` the direction (`heading`), the hours (`during`, in the form of OpenStreetMap's opening hours) and the vehicles (`mode`) it is for. A second rule for trucks (`hgv`) or a `min_speed` may stand beside it |
| `not_in_overture_form` | why a limit is not in `speed_limits`; see below |
| `road_flags` (O) | `is_bridge` or `is_tunnel`, for the few sources that say where one is; `between` has the two ends as shares of the line |
| `applies_when` | if filled, the limit holds only then, such as `06:00-19:00` or `winter`. Another row, or nothing, says what holds the rest of the time |

`speed_limits` has a limit only if `basis` is `posted` or `unknown` and nothing says that the value was probably filled in or is probably wrong. So nobody who reads only that column takes a general rule for a sign.
`when.heading` counts along the line as it is drawn here; a row with `direction` = `one_way` has none, because the publisher does not say which way. `when.mode` = `car` also stands for "all vehicles except mopeds" and the like: Overture cannot take vehicles out of a rule. The rule is true and narrower than the publisher's.

| `not_in_overture_form` | The limit is not in `speed_limits` because |
|---|---|
{{why}}

If several fit, the first in this list stands there. So for all but the first three the hours and vehicles are clear.

## Traffic volumes: `traffic.parquet`

| Column | In plain words |
|---|---|
| `aadt_original` | the volume exactly as published |
| `aadt_unit` | the unit: `vehicles/day` |
| `aadt` | vehicles on an average day of the year (annual average daily traffic), unless a flag says otherwise |
| `measured_date` | day of the count, if one is given.{{?hpms}} In HPMS the manual leaves this day to each state, so it is not always that: some give one and the same day for all rows, and some have days such as 1900-01-01{{/hpms}} |
| `count_year` | year of the count behind the volume, as the publisher gives it, or that of `measured_date`. Empty where the value is an estimate without one, or where nobody says that the year is that of a count, as in all of HPMS. `year` is the year the value is for |
| `aadt_single_unit_trucks` | of these, lorries and buses in one piece |
| `aadt_combination_trucks` | of these, lorries with a trailer |
| `heavy_share_pct` | heavy vehicles in percent of all: the publisher's own share, or its number of heavy vehicles by `aadt`. **Do not compare the shares of two publishers without their definitions:** some count from 3.5 t, some by length or by axles, with or without buses. `heavy_vehicles` in `SOURCES.csv` and `metadata.json` has the definition in the publisher's words, or says that it is not stated |
| `k_factor_pct` | share of the day's traffic in the busiest hour that roads are designed for, in percent |
| `directional_factor_pct` | share of that hour's traffic in the busier direction, in percent |

## Road attributes: `road_attributes.parquet`

A row has several values. For each there is the publisher's own in `<name>_original`, and for numbers with a unit `<name>_unit`, both without the `_m` or `_m_per_km` of our column. A row has the same `sources[1].record_id` as in the
other tables of that publisher.

| Column | In plain words |
|---|---|
| `lane_count` | lanes of the road, both directions together. With the flag `lane_count_directions_not_stated` the publisher does not say whether both are in it or only one. In HPMS a divided road has its inventory line on one carriageway, and the number there is still that of both: a line with `direction` = `both` never gives the lanes of the carriageway it is drawn on. On a line that stands for one direction, that direction's own, taken from `lane_count_forward` or `lane_count_backward` if the publisher gives it only there (`lane_count_original` is empty then). Empty with the flag `lane_count_total_of_both_sides`, because the publisher gives the total of both sides on one side, and with `lanes_doubtful`, because the number is probably wrong; it is in `lane_count_original` |
| `lane_count_forward`, `lane_count_backward` | lanes along the way the line is drawn, and against it |
| `lane_count_one_direction` | lanes of one direction, not known which; also those of one side of a divided road |
| `surface` | `asphalt`, `concrete`, `chipseal`, `paving_stones`, `sett` (cobbles), `metal`, `wood`, `compacted`, `gravel`, `dirt`, `other`, or only `paved` or `unpaved` |
| `road_surface` (O) | the same word in Overture's form. Six words are not in Overture's list, so a strict check against its schema refuses them: take `paved` for `asphalt`, `concrete`, `chipseal` and `sett`, and `unpaved` for `compacted`; `wood` has no such word. Empty for `other`, and where the flag `surface_one_value` or `surface_suspected_default` says that the value was probably filled in, `surface_layers_disagree` that the publisher has two kinds on one stretch, `surface_doubtful` that it is often wrong there, or `surface_from_the_road_type` that it was concluded from the kind of road, such as a motorway; `surface` has the value in every case |
| `iri_m_per_km`, `iri_date` | roughness (International Roughness Index) and the day it was measured; the rules of the USA call less than 1.5 good and more than 2.7 poor |
| `access_control` | `full` (only by interchanges), `partial` or `none` |
| `lane_width_m` | width of one lane |
| `carriageway_width_m` | width of all lanes, without shoulders |
| `paved_width_m` | width of all that is paved |
| `road_width_m` | width from edge to edge with the shoulders, paved or not |
| `width_unspecified_m` | width as published; the publisher does not say what it includes: the lanes, all that is paved, or the whole road. It is not in `width_rules` |
| `road_reserve_width_m` | width of the land set aside for the road, from a register or a plan. It is often more than the road itself, with sidewalks, ditches or verges in it, so do not use it as the width of the road; it is not in `width_rules` |
| `width_rules` (O) | the same as `road_width_m`, or as `paved_width_m` where that is empty, by the same rule |
| `median`, `median_width_m` | what divides the two directions: `none`, `unprotected`, `curbed` or `barrier`; its width.{{?hpms}} In HPMS 99 ft (30.175 m) stands for 100 ft or more, and the inner shoulders count with the median. Tennessee's own road inventory (`us_tn_tdot_road_description`) gives the median alone, so on the same road the width of HPMS is larger, by 2.4 m in the middle of all cases{{/hpms}} |
| `shoulder` | `none`, `asphalt`, `concrete`, `stabilized`, `earth`, `combination` or `curb` |
| `shoulder_width_right_m`, `shoulder_width_left_m` | on the right and on the left along the direction of the section; on a divided road the left one is toward the median |
| `road_flags` (O) | as in the limits |

Some publishers have a table for each attribute. Such a road has a row for each, and the record id begins with the kind, such as `lanes:` or `surface:` (Austria, Finland's Digiroad, the Dutch WEGGEG, Norway). `km` then counts the road
more than once; `km_once` does not.
{{?filled_in}}
In these tables more than half of the road has a value that looks filled in, by a rule or by one number for all. Use the last column:

| Source | Column | Km of road with a value | Of these, km that do not look filled in |
|---|---|--:|--:|
{{filled_in}}
{{/filled_in}}{{?fi_digiroad_attributes}}{{?fi_vayla_attributes}}
Finland has lanes twice, in `fi_vayla_attributes` for the state roads and in `fi_digiroad_attributes`. Do not add them up.
{{/fi_vayla_attributes}}{{/fi_digiroad_attributes}}{{?us_fhwa_hpms_2025_attributes}}
In the USA the federal table and a state's own table can have the same road.
{{/us_fhwa_hpms_2025_attributes}}
{{hpms}}## Dates

`sources[1].version` is the day we downloaded the table's data, in UTC; `last_pulled` in the index is the day we last looked, in US Central time, so it can be a day earlier, or later if nothing had changed. `year` is the year the publisher
says the values are for, `count_year` the year of the count behind a volume, `measured_date` the day of a count.

## What the totals leave out

The table of continents in `README.md` leaves out:

- roads that another source there may have too: where two sources can overlap only the largest counts;
- rows that are probably wrong: those with the flag `source_error_likely`{{?whole}}, and the tables below this list{{/whole}}{{?wrong}}, {{doubtful}} in all{{/wrong}};
- the other side of divided roads, where the publisher marks it;
- ferry lines and roads not built yet{{?no_road}}, {{no_road}} km of rows{{/no_road}}.

{{not_sound}}{{left_out}}Adding up all rows would give {{rows_limits}} km of limits and {{rows_traffic}} km of volumes; do not quote those as length of road. Points have no km there.
{{?replaced}}
Not in this release, because another source here has the same roads, the values do not agree with what else is known, nothing confirms them, or their origin or license is not clear:
{{replaced}}
{{/replaced}}
## Warnings: `quality_flags`

Flags of one value of `road_attributes` carry its name in place of `<name>`, without the unit: `surface_one_value`, `lane_count_one_value`, `iri_out_of_range`.

| Flag | Meaning |
|---|---|
{{flags}}
{{?suspected_class_default}}
A limit has `suspected_class_default` if one of these is true:

- in this area at least 90% of the road class has a limit, and two limits make up at least 90% of it;
- in files of US counties and cities, and in HPMS 2024: one limit stands on at least 90% of the km of a county, or of a road class in a county, over 20 km or more;
- in HPMS 2025: one limit stands on at least 90% of the km of a road class with the same kind of route sign in a state, over 20 km or more and at least 10 roads, only without an Interstate, US or state sign.

On volumes it marks Georgia's repeated values of HPMS 2024 on local roads and minor collectors, a few round numbers.
{{/suspected_class_default}}{{?general_rule}}
On `may_be_general_limit`: {{general_rule}}
{{/general_rule}}
## What `extra` holds in each source

The names on the left are ours. In the middle are the fields of the publisher's file that they come from, as far as they can be named; some values are put together from several, or only had their type changed.
We did not translate the values. `road_name_original` and `road_ref_original` are not listed: see `names` and `routes` above.{{?hpms}} The code numbers of HPMS, for example for `ownership`, `nhs` or `structure_type`, are explained in chapter 4 of the Federal Highway Administration's
[HPMS Field Manual](https://www.fhwa.dot.gov/Policyinformation/hpms/fieldmanual/hpms_field_manual_dec2016.pdf) (December 2016). `number_signals` and `stop_signs` are counted for a whole sample section (`sample_id`) and repeated on each of its rows: take each sample once and do not add up the rows.{{/hpms}}

{{extra}}
