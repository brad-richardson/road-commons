# Our tables in Overture's schema

**Decided on 2026-12-22 and built into `rst/release.py`** (`schema_version` 2.0; no edition has it yet):

1. Both forms in one file, written by the release only.
2. A limit goes into `speed_limits` only if it is posted or of unknown basis, and nothing says that it was probably filled in or is probably wrong. For every other limit `speed_limits` is null and `not_in_overture_form` says why, in one of seven words (`WHY` in `rst/overture_form.py`).
3. The four lane columns. Where one side of a road carries the total of both, the flag `lane_count_total_of_both_sides` stands and `lane_count` is null; the total stays in `lane_count_original`. `release check` stops if such rows come without the flag.
4. No `bbox`. **Changed on 2026-12-25:** the owner wants it, so schema version 2.3 has it, in the order of Overture's release 2026-12-16.0 (`xmin`, `ymin`, `xmax`, `ymax`) and with its type. The size below was for exact numbers; Overture's are rounded outward to single precision, and so are ours. That took 36% to 38% of the room of exact numbers in three of four samples, and 94% in the fourth. See `rst/geoparquet.py` and [handback/bbox.md](handback/bbox.md).
5. `car` for "all vehicles except mopeds" and the like, with a note in the README.

What follows is the proposal as it was measured, before these decisions; the prototype wrote every limit into `speed_limits`, and could write the other shapes. The text below about `--shape` and `--bbox` is history.

Design and prototype, 22 December 2026. No converter and no existing table was changed. Code: `rst/overture_form.py`, `rst/overture_check.py`, `tests/test_overture.py`.

**Read on Overture's side:** repository `OvertureMaps/schema`, `main` at `84ca8f8` (17 December 2026), package `overture-schema-theme-transportation` 2.1.0 from PyPI; exact Parquet types from
`DESCRIBE` on one segment file of release `2026-12-16.0`. The released packages differ from `main` in the segment's models only in how two lists of words are declared. The schema has no lanes. An old draft for lanes exists there and is not used here.

**Figures** are sums over the rows of all tables in `out/` on the evening of 22 December: 18,691,902 limit rows of 120 sources (18,046,766 with a value, 4,648,670 km), 12,726,230 of traffic (89 sources) and 37,233,425 of attributes (13 sources).
They count rows, so roads that two sources have, two years of HPMS, or two directions count more than once. They include sources on hold. Other agents were converting at the time; the attribute tables had grown to 37,681,123 rows an hour later.

## Answer

Yes for limits, surface, bridges and tunnels, names, route numbers and origin: these can stand in Overture's own columns and types. No for traffic, for how a value came about, and for lanes.

**Recommended: one file with both.** Overture's nested columns wherever they say the same as the publisher, and beside them plain columns for the limit, the surface and our own facts. Written by the release tool only; `out/`, converters, validator and maps keep today's columns.

## 1. Every column of ours

"As it is": same meaning, only another place. "With a change": something is reshaped or needs care. "No place": stays ours.

### In every table

| Ours | Overture | Fits | In the new table |
|---|---|---|---|
| (none yet) | `id` VARCHAR, required | open | `id`, empty. See "What `id` means" |
| `source_id` | `sources[].dataset` VARCHAR | as it is | `sources[1].dataset` |
| `source_record_id` | `sources[].record_id` VARCHAR | as it is | `sources[1].record_id` |
| `licence` | `sources[].license` VARCHAR, SPDX id where there is one | as it is | `sources[1].license` |
| `retrieved_on` | `sources[].version` VARCHAR, "sortable identifier for the specific snapshot" | with a change | `sources[1].version` = `2026-12-22`. Not `update_time`, which is when the publisher last changed the record |
| `area` | none on segments; `country` and `region` in Overture's divisions | with a change | `country` = `CA`, `region` = `CA-QC`, empty for a whole country. Every area code we have splits this way |
| `county` | none | no place | `county` |
| `road_name` | `names.primary` | as it is | `names`. 2,437 of 47.4 million names have a space at an end or are empty; Overture forbids that, so they are trimmed |
| `road_ref` | `routes[].ref` | with a change | `routes`, one entry per number (`20;132` gives two). `network` stays empty: `I-95` is not split into network and number |
| `route_id`, `route_from`, `route_to` | none; `routes` are signed routes, not a register's | no place | unchanged |
| `direction` | `speed_limits[].when.heading`: `forward`, `backward` | with a change | in the rule for these two; the column stays, because `one_way` and `unknown` have no word there |
| `road_type` | `subclass` = `link` for `ramp`. (`road_flags: is_link` is deprecated) | with a change | `subclass`, and `road_type` stays for the other five values |
| `functional_class`, `functional_class_original` | `class` | no place | unchanged. `class` is Overture's own ranking; ours are each publisher's, 89 words. Translating them is a judgment that belongs to matching |
| `length_source_m`, `length_m`, `year` | none | no place | unchanged |
| `flags` | none | no place | `quality_flags`, so that nobody takes it for `road_flags` |
| `extra` | names starting `ext_`, which the package calls "on a deprecation path" | no place | `extra` |
| `geometry` | `geometry`, LineString only | with a change | unchanged. 917,890 rows of limits and traffic are MultiLineStrings (861,454 km), 150,806 are points: no segment could carry them as they are |
| (none) | `bbox` STRUCT of four DOUBLE | possible | left out, see "Size" |
| (none) | `theme`, `type`, `subtype`, `class`, `version`, `connectors` | required there | left out on purpose: they would make a row look like a segment |

### Speed limits

| Ours | Overture | Fits | In the new table |
|---|---|---|---|
| `speed_limit`, `speed_limit_unit` | `speed_limits[].max_speed` {`value` INTEGER 1 to 350, `unit` `mph` or `km/h`} | as it is | both places |
| `speed_limit_kmh` | none; the unit as posted is the rule there | not needed | dropped; unit and one multiplication give it back |
| `speed_limit_original` | none | no place | unchanged |
| `applies_when` | `when.during` VARCHAR, OpenStreetMap's opening hours | with a change | `during` where the words say exactly when; the text stays |
| `basis` | none | no place | unchanged. **The largest loss for anybody who takes only Overture's columns** |
| `extra.vehicles` | `when.mode` VARCHAR[], `when.vehicle` | with a change | `mode` where it can be read |
| `extra.lorry_limit`, `extra.minimum_speed_kmh` | a second rule: `max_speed` with `mode: [hgv]`; `min_speed` | with a change | a second entry in `speed_limits` |
| flag `code_variable_limit`, "variable limit" | `is_max_speed_variable` BOOLEAN | with a change | true if there is a value. Without one no rule is possible |
| (none) | `between` DOUBLE[2] | as it is | empty: the rule holds for the whole of our line |

### Traffic and observed speeds

No column of these has a place in Overture: `aadt_original`, `aadt_unit`, `aadt`, `basis`, `measured_date`, `aadt_single_unit_trucks`, `aadt_combination_trucks`, `k_factor_pct`, `directional_factor_pct` (5,017,040 km with a volume), and
`mean_speed_original`, `mean_speed_unit`, `mean_speed`, `mean_speed_kmh`. All unchanged. `aadt` stays DOUBLE: 8,771 values have a fraction.

### Road attributes

| Ours | Overture | Fits | In the new table |
|---|---|---|---|
| `surface` | `road_surface[].value` | with a change | `road_surface`, and `surface` stays with the finer word |
| `paved_width_m` | `width_rules[].value` DOUBLE, meters, edge to edge "inclusive of any shoulder" | with a change | `width_rules`; 68,222 km, all Norway. An unpaved shoulder would be missing |
| `road_width_m` | `width_rules[].value`, the same meaning: edge to edge with the shoulders, paved or not | as it is | `width_rules`, before `paved_width_m`; new on 2026-12-23, first used for Lithuania and Estonia |
| `width_unspecified_m` | none | no place | unchanged: a width as published, and the publisher does not say whether the shoulders are in it, so it is not known to be Overture's width; new on 2026-12-24, first used for three Spanish surveys (EIEL) |
| `road_reserve_width_m` | none | no place | unchanged: the land set aside for the road, often more than the road itself, so it is not Overture's width; new on 2026-12-24, first used for three Japanese city registers |
| `carriageway_width_m` | the same, but ours is without shoulders | no place | unchanged, 1,973,696 km. Putting it into `width_rules` would be wrong by the shoulders |
| `extra.structure_type`, `structures` | `road_flags`: `is_bridge`, `is_tunnel` | with a change | `road_flags`, see below |
| `lanes`, `lanes_forward`, `lanes_backward`, `lanes_one_direction` | none | no place | `lane_count…`, section 3 |
| `lane_width_m` | none | no place | 1,024,298 km |
| `iri_m_per_km`, `iri_date` | none | no place | 812,168 km |
| `access_control` | none. `access_restrictions` is about who may enter, not about junctions | no place | 2,728,436 km |
| `median`, `median_width_m` | none | no place | 940,871 km |
| `shoulder`, `shoulder_width_right_m`, `shoulder_width_left_m` | none | no place | 729,265 km |
| every `…_original` and `…_unit` | none | no place | unchanged |

### Is the posted value there everywhere?

Yes. All 18,046,766 limits with a value are whole numbers in the publisher's unit (5 to 85 mph, 3 to 130 km/h), and km/h is only a third column. In 147 rows (22 km) the number does not stand in the publisher's text: `Zone de rencontre` and
`Residencia`, read as 20 km/h, and three codes of an Irish file (`6080` is 80, with 60 in the bus lane).

### Limits that Overture cannot say in full

| Case | Example | Rows | km |
|---|---|--:|--:|
| How the value came about: `basis` is not `posted` | Iowa, 55 mph, `basis` unknown, flag `suspected_class_default` | 15,796,949 | 3,777,135 |
| … of these the law's general limit, or worked out | New South Wales, 139,982 km `statutory_default` | 2,721,609 | 529,004 |
| … flagged as probably filled in by class | | 2,770,910 | 1,056,510 |
| Which traffic: direction `unknown` | NRN Canada 206,669 km, Japan 171,767 km | 1,448,534 | 598,994 |
| One direction, not known which: `one_way` | Victoria, 427,430 km, a row for each direction of every road | 685,468 | 484,888 |
| No number at all | HPMS 999; "statutory limit applies"; several limits on one section | 645,136 | 309,536 |
| Vehicles that cannot be read or are not said | Japan `motor_vehicles towing moped; not_stated except other`; France `only: heavyGoodsVehicle …` | 27,932 | 39,207 |
| A condition kept only as text | see next table | 50,072 | 30,635 |

Rows with a vehicle or a condition that Overture cannot say, together: 77,994, **69,804 km**. They get no rule. The value stays in `speed_limit`, and `not_in_overture_form` says `vehicles` or `condition`.

| Condition | km | In Overture's form |
|---|--:|---|
| Hours, days or months given exactly | 9,284 | yes: `06:00-19:00` (Netherlands, 8,360 km with its opposite `19:00-06:00`), `Mo-Fr 07:00-18:00` (Berlin), `Sep-Jun Mo-Fr 07:00-17:00` and `24/7; Sep-Jun Mo-Fr 07:00-17:00 off` (Québec) |
| Variable, no hours (New South Wales) | 185 | yes: `is_max_speed_variable` |
| Winter, dates set every year (Finland) | 26,094 | no: there are no dates to write |
| School, hours not given (Australia) | about 3,340 | no |
| Rush-hour lane open (Netherlands) | 271 | no |
| Weather (New South Wales, "when raining") | 11 | no: Overture has no weather |
| Hamburg's, Karlsruhe's and Lozère's own words | about 120 | could be read with a few more patterns |

**Vehicles.** Overture lists the modes that a rule is for and cannot take some out. "All vehicles except towing, moped" (Japan) therefore becomes `mode: [car]`: true, and narrower than the original. Rules never become wider. By rows with a value: `car` 117,991 km,
`motor_vehicle` 37,870 km, everybody 53,114 km. Austria's class 29 is not described: rows for it alone have the flag `vehicle_class_unclear` and stay out.
**What becomes better:** Austria's limits for lorries, 52,012 km, and Finland's minimum speeds, 1,107 km, stand in `extra` today, and get rules of their own.

### Surface

| Ours | Overture | km |
|---|---|--:|
| `paved` | `paved` | 1,795,980 |
| `asphalt` | `paved` | 1,326,596 |
| `unpaved` | `unpaved` | 544,227 |
| `compacted` | `unpaved` | 417,513 |
| `gravel` | `gravel` | 266,140 |
| `dirt` | `dirt` | 98,934 |
| `concrete` | `paved` | 89,667 |
| `other` | none | 15,294 |
| `chipseal` | `paved` | 1,861 |
| `paving_stones` | `paving_stones` | 42 |
| `sett` | `paved` | 30 |
| `wood` | none | 2 |
| `metal` | `metal` | 1 |

2,705,324 km keep their word, 1,835,667 km become coarser, 15,296 km have none.

**Since schema 3.0 `road_surface` has our word, not Overture's coarser one** (the owner, 2026-12-28: he would "almost lean towards" words that their model does not declare over a column of our own design). In Parquet the value is plain text, so every reader takes it; only a
strict check against their Pydantic model refuses the six words that it lacks. `surface` stays, because it also has the values that we doubt, as `speed_limit` does beside `speed_limits`.

Their work on extensions, looked at on 2026-12-28: the draft PR [655](https://github.com/OvertureMaps/schema/pull/655) lets another package add an optional, checked field to a model (`@extends`), and the `ext_*` columns are to go
([634](https://github.com/OvertureMaps/schema/issues/634), [665](https://github.com/OvertureMaps/schema/issues/665)). It adds fields, not words to an existing list. If it comes out like that, our extra columns (`lane_count`, `aadt` and so on) could be declared under the names they have.

### Road flags

| Flag | Can we fill it? |
|---|---|
| `is_bridge`, `is_tunnel` | Yes. HPMS 18,924 and 141 km (the section is the structure); Canada's NRN 1,043 and 16 km; Digiroad 670 and 50 km; New Zealand 146 km of bridges. Ontario gives the place in meters, so there `between` is real: `[0.5708, 0.6138]` of our line, 13,760 rows. Québec gives only the length of the bridge, so a flag is set only where that is at least 90% of the row: 8,251 of 10,989 rows. The prototype does HPMS, Ontario and Québec |
| `is_under_construction` | No. Our `unbuilt` (28,125 km in the attributes) mixes planned and under construction |
| `is_covered` | Hardly: under 6 km of covered bridges and snow sheds in Canada |
| `is_abandoned`, `is_indoor` | No source |
| `is_link` | Deprecated; use `subclass` = `link` |

Attributes of ours with no flag there: toll, private, restricted, ferry, lit, one-way, access control. One-way could be written as Overture does it, a denial for the other heading, but our sources say how traffic runs and not who is forbidden, so it is not written.

## 2. The shape

| | (a) nested only | (b) flat, Overture's names | (c) both in one file |
|---|---|---|---|
| DuckDB | `speed_limits[1].max_speed.value` | `max_speed` | either |
| pandas, `read_parquet`, 373,199 rows of Iowa | not measured | 0.2 s, 322 MB | 0.9 s, 451 MB (with `bbox`); a rule is a list of dicts |
| QGIS, read through GDAL 3.13 | the limit is a JSON text; it cannot color a map | a number | a number; `names.primary` is a plain field; `routes` and `sources` are JSON texts |
| Size against today | +0.5 to +1.0% | -0.1 to +0.01% | +0.6 to +1.0% |
| Second rule for lorries, two bridges on one line | yes | no | yes |
| Honest where Overture has no words | the value is lost unless kept elsewhere | yes, but `max_speed` looks like Overture's and holds what is not | yes: empty there, and the reason in a column |
| Later step to GERS | copy, then fill `between` | build the rules then | copy, then fill `between` |

**(c) is recommended**, for two measured reasons. Size does not speak against it. And neither half can stand alone: 69,804 km of limits have a value that Overture's column must not carry, and QGIS cannot use the nested one.
It is not "nested as the truth, flat as a view": the flat columns are the record, and the nested column is filled only where it is true. `FLAT_VIEW` in `rst/overture_form.py` is a ready query with one plain row per rule.

Each fact stands once, except the limit, the surface and the paved width. Record id and name twice would add 4% (Iowa) to 9% (Québec) by themselves.

**What keeps a row from looking matched:** no `class`, `connectors`, `theme`, `type`, `subtype` or `version`; an empty `id`; `between` only within our own line; and `overture_match: none …` in the file's metadata.

### Size

| Table | Today | (a) | (b) | (c) | (c) with `bbox` |
|---|--:|--:|--:|--:|--:|
| Québec, limits, 507,484 rows | 97.04 MB | 97.71 | 96.95 | 97.81 | 109.04 |
| HPMS 2025 Iowa, limits, 373,199 rows | 46.58 MB | 46.83 | 46.52 | 46.89 | 57.25 |
| HPMS 2025 Iowa, traffic, 371,741 rows | 47.66 MB | 47.96 | 47.66 | 47.96 | 58.28 |
| Ontario, attributes, 596,110 rows | 114.68 MB | 115.78 | 114.68 | 115.82 | 128.05 |

`bbox` in Overture's DOUBLE costs 11 to 22%. It made one local query for a town faster, 0.01 s against 0.05 s. As FLOAT it would be a third of that size (3.8 against 10.4 MB in Iowa), and no longer Overture's type. Left out; `--bbox` adds it.
In seven more tables without it, (c) was 0.1% (Finland's state roads) to 2.0% (Austria) larger than today.

### What `id` means

In Overture, `id` is the id of the *feature*, unique in its whole distribution, and a GERS id "if-and-only-if the feature represents an entity that is part of GERS". A row of ours is a publisher's record, not such an entity. A key of ours must therefore not look like one:
the column stays empty here, and I would rather give the key that comes from branch `row-key` a name of its own, such as `record_key`, and keep `id` for the day of matching. The publisher's number is in `sources[1].record_id`.

## 3. Lanes

Four whole numbers, nothing nested:

| Column | Meaning |
|---|---|
| `lane_count` | through lanes of the road, both directions; on a one-way line, that line's own |
| `lane_count_forward`, `lane_count_backward` | along and against the drawn line |
| `lane_count_one_direction` | one direction, not known which: also the count for one side of a divided road |

Each with its `…_original`. These are today's columns under other names: `lanes` is avoided because Overture has used that name for a structure and may again.

Why these four, from the 13 sources with attributes:

- **The total is what sources have**: 7,196,575 km, against 752,690 km by direction and 373,913 km for one direction. 48,667 km have a count by direction or for one side and no total.
- **Direction cannot be worked out from the total.** Finland, Norway and Austria give both and they add up in every row but 1,554 in Finland, which have a lane for both ways. 621 km there have different numbers each way. Ontario and Canada's NRN give one-way lines a count by direction only.
- **One side is needed**: HPMS has it on 362,061 km. In 960,242 of 1,041,488 rows with both it is half the total, so in 8% it is not. By Trafikverket's description Sweden counts each carriageway where the road is divided; no file is here yet.
- **France** has a total on 1,337,936 km, and a direction only on one-way roads (133,648 km).
- **Special lanes do not earn a column**: bus lanes 238 km (three countries), turning lanes counted 620 km, managed lanes 4,786 km (HPMS). HPMS's turning lanes (197,694 km) are codes, not counts. All stay in `extra`.

Two things to settle in the converters, whatever the names:

1. **Kentucky gives each side of a divided road the total of both sides**: 32,588 one-way rows (4,548 km) and as many km on the other side have `lanes` = 4 where the side has 2. That is against our own definition ("on a one-way section its own"). HPMS does the same on 44,932 rows of the other side (6,506 km).
   They need a flag, `lane_count_total_of_both_sides`, like the one Virginia's volumes have, or an empty total.
2. Ontario and the NRN leave the total empty on one-way lines; Finland, Norway, France and Austria fill it. Filling it everywhere follows the definition.

44% of the km with a total (3,171,077) carry a flag for a value that looks filled in. The flags have to travel with the count.

## 4. What stays ours

| | Name |
|---|---|
| Traffic | as today; Overture has no word for it |
| How it came about | `basis`, `quality_flags`, `applies_when`, `not_in_overture_form`, every `…_original` |
| Place in the publisher's register | `route_id`, `route_from`, `route_to`, `county`, `functional_class` |
| Origin | `sources`, one entry, `property` = `""` for the whole row, in Overture's exact struct: `property`, `dataset`, `license`, `record_id`, `update_time`, `confidence`, `between`, `provider`, `resource`, `version` |

In `sources`, `confidence` stays empty: no publisher gives one, and our flags are not a number between 0 and 1. `update_time` stays empty for now. The publisher's date of a record is in `extra` under five or more names (`revised`, `changed_on`, `updated_on`, …), and each source would have to say which one it is.
Title, credit line, addresses and conditions stay in the file's metadata.

## 5. The prototype

```sh
uv run python -m rst.overture_form <table.parquet> <new.parquet>             # the prototype also had --shape nested|flat and --bbox
uv run --with overture-schema-theme-transportation==2.1.0 python -m rst.overture_check <old.parquet> <new.parquet>
```

`overture_check` puts **every row** through Overture's own Pydantic model. For that a row is dressed as a segment, with a stand-in id, `class` unknown and two invented connectors, so a pass means that the form is right, not that anything is matched. It also compares the
Parquet types with those of the release, and makes the old table back from the new file alone, comparing every column of every row.

| Table | Rows | Errors in Overture's model | Lost on the way back |
|---|--:|---|---|
| Québec, limits | 507,484 | none | nothing |
| HPMS Iowa, limits / traffic / attributes | 373,199 / 371,741 / 377,552 | none | nothing |
| Ontario, attributes | 596,110 | none | 1 route number, a space |
| Netherlands, limits | 1,706,779 | none | 5 names, a space |
| Norway, attributes | 2,750,080 | none | nothing |
| Austria, limits | 463,877 | none | nothing |
| Finland's state roads, limits | 78,931 | 69,511 rows are MultiLineStrings | nothing |
| Berlin, limits | 29,800 | 8 rows are MultiLineStrings | nothing |
| Japan, Hokkaido (`JP-01`), limits | 10,478 | none | nothing |

Four small Québec phrases stay unread ("when the school zone sign flashes", "on school days"): 40 rows. Tests: 10 functions (28 cases), one of which checks with a separate opening hours library that "outside X" is open exactly when X is not.

**A trap for the release tool.** With two threads DuckDB 2.0.1 writes the rows of a hash join in another order, although `preserve_insertion_order` is on: in most runs 100,000 to 460,000 of Ontario's 596,110 rows moved. A long `IN (…)` or `list_contains` becomes such a join by itself. With one thread, or without a join, the order held in every
run. `release.write_table` has no join of its own, but a rule in `release_known.yaml` with a long `IN` list would cause one. Today's lists there have two or three entries; from what length on it happens was not measured.

## 6. Moving over

**Do it in the release only.** `write_table` in `rst/release.py` already writes every table anew and renames `licence`. The converters, `out/`, the validator, the maps, the coverage map and the website's figures all read `out/` and stay as they are.

| File | Change |
|---|---|
| `rst/overture_form.py` | from prototype to module; the bridge rules of the other sources |
| `rst/release.py` | `write_table` calls it; `check` looks for the new columns; `road_attributes` needs a theme of its own first (`handback/road-attributes-release.md`) |
| `rst/hpms_years.py` | its query for users reads the released tables: `speed_limit_kmh`, names |
| `rst/release_fields.md`, `rst/release_readme.md` | the columns in plain words, the examples, a paragraph "in Overture's form, not matched" |
| `rst/provenance.py` | `schema_version` 2.0, for released tables |
| `rst/common_columns.py`, `rst/common_columns.yaml` | since `schema_version` 2.1: `heavy_share_pct` and `count_year` in the volumes. Overture has no column for either |
| `website/` | the sentence about the format, and any example query |
| `tests/test_release.py` | the columns it expects |
| pipelines, `convert.py`, `attributes.py`, `validate.py`, `map/`, `coverage_map/` | none, apart from Kentucky's and HPMS's lane totals |

**Old editions** stay as they are and keep `schema_version` 1.0. The index never mixes the two shapes: the fingerprint of a table covers its columns, so the first edition in the new shape holds every table anew. That is one more full copy in the bucket. `overture.back` is the query that gives the old columns
from a new file; the README should carry it, so that old queries go on working. The attributes have not been released, so their names are free to change.

**Size of the work:** about 150 changed lines in `rst/`, 20 to 30 in tests, two texts. Rewriting is quick: the Netherlands, 277 MB, took 2.6 s with two threads against 1.4 s for a plain copy.

## Decisions for the owner

1. Shape (c), written by the release only?
2. Limits that are the law's general ones, worked out, or probably filled in by class: into `speed_limits` too? The prototype writes them, with `basis` and `quality_flags` beside them. Whoever copies only `speed_limits` then takes 529,004 km of defaults for posted limits. Leaving them empty would be stricter, and leave the column empty for much of New South Wales, Flanders and Finland.
3. The four lane columns and their names; Kentucky's totals.
4. `bbox`: 11 to 22% more for quicker reading over the network, or not?
5. "All vehicles except …" as `car`: narrower and true, or no rule at all?
