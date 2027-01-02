# Road Commons, release {{edition}}

Speed limits, traffic volumes{{?road_attributes}} and road attributes such as lanes and surface{{/road_attributes}} that road authorities publish under open licences, in one set of columns: {{sources}} sources, {{tables}} tables, {{gigabytes}} GB of
GeoParquet. Each line is the publisher's own{{?approximate_line}}, except where it gives only kilometers or cross streets: there we drew the line, and the row has the flag `approximate_line`{{/approximate_line}}. Nothing was matched to a map, but the columns have the form of [Overture Maps' road segments](https://docs.overturemaps.org/schema/reference/transportation/segment/)
wherever that says the same.{{?batch}} This release is a first part: a road or a country that is missing here may well be published openly.{{/batch}}

- **Every source has its own licence.** Read it and print its credit line. Both stand beside each table, in `ATTRIBUTION.md` and in `SOURCES.csv`. None of them is share-alike: no licence here asks you to publish what you build under the same licence.
- **As far as we can tell, no OpenStreetMap data is in these files.** We compared the lines of every table with OpenStreetMap's roads and left out those that seem to come from there. Where a publisher and OpenStreetMap have the same line, OpenStreetMap has it from the publisher, or both have it from a third file. The test does not see lines that were drawn anew, and it says nothing about points and tables without lines.
{{?corrections}}{{corrections}}
{{/corrections}}{{?withdrawn}}- **Some files of older releases were withdrawn.** Please delete your copies; `withdrawn.csv` names them and says why.
{{/withdrawn}}
## No warranty

{{no_warranty}}

## What leads to wrong answers

{{?speed_limits}}- **A limit is not always a sign.** {{kinds}} The column `basis` has it for each row.
{{/speed_limits}}- **An empty cell means "not known"**, never "no limit", "unpaved" or "no". The same goes for a road that is missing.
- **Rows do not add up to length of road.** A road can have a row for each direction, for each side and for each time of day, and it can be in two sources, for example a state's and a city's, with different values. Nothing was merged or decided.
- **Values with a warning are still there,** and none was replaced by a value of ours. Only what we do not believe at all is empty in the plain column, with the publisher's own beside it in `…_original`; names that are none, such as "Unknown", are empty too. `quality_flags` lists the warnings of a row; `FIELDS.md` explains each. The most important: `suspected_class_default` (the limit looks filled in by kind of road{{?suspected_class_default}}, {{km_suspected}} km of rows{{/suspected_class_default}}),
  `source_error_likely` (cannot be right), `given_to_group` (a volume given to a group of roads, not counted on this one). To avoid them all in limits, take only rows where `speed_limits` is not empty.{{?general_rule}} {{general_rule}} Such limits are in `speed_limit` only. Whoever reads just `speed_limits` sees far fewer US limits than the tables have.{{/general_rule}}
{{?fr_signalisation_vma}}- **`fr_signalisation_vma` (France) has road signs and no roads.** Each row is the place of a sign that a program read from pictures, so it has no length, and the place is not exact. Only the rows with `B14` as `sign` in `extra` carry a limit; the others end one, or stand where a town or a motorway begins or ends.
{{/fr_signalisation_vma}}- **Some limits hold only at times.** Then `applies_when` is filled: at school times, in winter, for some lanes. For an ordinary moment take the rows without it.
- **Units differ.** `speed_limit_unit` is `km/h` or `mph`. `aadt` is vehicles on an average day of the year, and `aadt_unit` says so on each row.
- **Roads are named as the publisher does it.** Search by number, `routes[1].ref`, such as `I-71` or `E 6`; the name of the same road can be `IR 71`. Slip roads often have the number and the class of the main road: leave out `road_type` = `ramp`.{{?hpms_years}} Interstates in Alaska, Hawaii and parts of Minnesota, Wyoming and the District of Columbia have no number in the federal table: search by `functional_class` = `interstate`.{{/hpms_years}}
{{?hpms_years}}- **The USA has two years of one federal table**, `us_fhwa_hpms_2025` and `us_fhwa_hpms_2024`. Neither is right and complete alone. Use the last query below, or read "Two years of HPMS" in `FIELDS.md`.{{?hpms_fills}} In some states a table of an older year fills gaps; it has only roads for which no later year has the value.{{/hpms_fills}}
{{/hpms_years}}{{?row_key}}- **To keep notes or matches of your own, use `row_key`.** It names one stretch of road at one publisher and stays the same in later releases as long as the stretch is there. The publisher's `record_id` can change.
{{/row_key}}- **Each source has faults of its own.** Read `known_faults` in the `metadata.json` beside a table before you rely on it. `source_fields` there says which field of the publisher became ours.

## Everything as one data set

The tables here are one for each source and place. The same rows also lie together, sorted by place, with a folder for each kind of data: [`combined.json`]({{base}}/{{edition}}/combined.json) lists these files, says how to read them and has queries to copy. Take one kind, or read all as one table.
There each row also has `geometry_hash`: a publisher's limit, volume and surface on the same line have the same one. "Only in the combined files" in `FIELDS.md` explains it.

## Using it in DuckDB

DuckDB reads the files from their address and fetches only the columns and parts it needs. Start from the index of a release, as here: neither it nor the files it names ever change. A release has every table; `last_changed_in` in the index names the release in which a table last changed. `latest/latest.json` names the newest release.

**A release stays online for at least 30 days, the last one of a month for a year.** Keep your own copy if you need one for longer.
{{?speed_limits}}
**1. Which tables have limits in a country?** ({{place_name}} here)

```sql
SELECT dataset, state_name, license, km, url
FROM '{{base}}/{{edition}}/index.parquet'
WHERE country = '{{place_country}}' AND type = 'speed_limits'
ORDER BY km DESC;
```
{{?ohio}}
**2. The limit on one road:** I-71 in Ohio, without ramps

```sql
SET VARIABLE files = (SELECT list(url) FROM '{{base}}/{{edition}}/index.parquet' WHERE country = 'us' AND state = 'oh' AND type = 'speed_limits' AND dataset = 'us_fhwa_hpms_2025');
SELECT speed_limit, speed_limit_unit, basis, round(sum(length_m) / 1000) AS km
FROM read_parquet(getvariable('files'))
WHERE routes[1].ref = 'I-71' AND road_type IS DISTINCT FROM 'ramp'
GROUP BY ALL ORDER BY km DESC;
```
{{/ohio}}
**3. All limits in a box,** without those that carry a warning or hold only at times, with the credit line to print ({{box_name}} here)

```sql
INSTALL spatial; LOAD spatial;
SET VARIABLE files = (SELECT list(url) FROM '{{base}}/{{edition}}/index.parquet' WHERE {{box_where}} AND type = 'speed_limits');
SELECT l.sources[1].dataset AS source, l.names.primary AS road_name, l.speed_limit, l.speed_limit_unit, l.direction, l.basis, l.geometry, i.attribution
FROM read_parquet(getvariable('files'), union_by_name = true) l
JOIN (SELECT DISTINCT dataset, attribution FROM '{{base}}/{{edition}}/index.parquet') i ON i.dataset = l.sources[1].dataset
WHERE l.speed_limits IS NOT NULL AND NOT list_contains(l.quality_flags, 'conditional_limit')
  AND {{box_rows}}  -- so that DuckDB reads only the parts of each file that are near
  AND ST_Intersects(l.geometry, ST_MakeEnvelope({{box}}));
```

**4. The same limits as rules in Overture's form,** one row each, with their hours and vehicles (run it after the third query: it uses its files)

```sql
SELECT road_name, rule.max_speed.value AS max_speed, rule.max_speed.unit AS unit, rule."when".heading AS heading, rule."when".during AS during, rule."when".mode AS mode
FROM (SELECT l.names.primary AS road_name, unnest(l.speed_limits) AS rule FROM read_parquet(getvariable('files'), union_by_name = true) l
      WHERE {{box_rows}} AND ST_Intersects(l.geometry, ST_MakeEnvelope({{box}})));
```
{{?hpms_limits}}
**5. All limits of the USA from both federal years,** each stretch once. For one state add `AND state = 'wi'` to the first line.

```sql
{{query_limits}}
```
{{/hpms_limits}}
{{/speed_limits}}
Lists count from 1. Use `union_by_name` for several files, because `applies_when`, `geometry` and `bbox` are missing where a source has none. QGIS and spreadsheets show the plain columns; those with lists inside need a query like the fourth.

## How much there is

| Continent | Sources | Road with a limit, km | Road with a volume, km |{{?given_to_group}} More road, with a volume given to a group, km |{{/given_to_group}}
|---|--:|--:|--:|{{?given_to_group}}--:|{{/given_to_group}}
{{by_continent}}

No road counts here for two sources: where they can overlap only the largest is in, so the true figure is somewhat higher. Divided roads drawn as two lines count twice, unless the publisher marks the other side. Rows that are
probably wrong, ferry lines and roads not built yet do not count. "What the totals leave out" in `FIELDS.md` has the details.
{{?road_attributes}}
## Road attributes: how much is known

| Column | Km of road with a value | Share of the road in these tables | Km that do not look filled in |
|---|--:|--:|--:|
{{attributes}}

The share is low where publishers know a thing only for their main roads, and it differs much from place to place. **`attributes.csv` has it for every country and US state;** look there before you say how much of a place is paved. Some values
look filled in, such as two lanes on every road of a class; they have a flag, and the last column leaves them out. `lane_count` is for both directions together, or for the one direction that a line stands for. On a divided road of the US federal table it is that of both sides together, though the line lies on one of them.
{{/road_attributes}}
## Licenses

- **Each source keeps its publisher's license.** We cannot change it, and it holds for you too.
- **What we add is free of conditions.** The work of Road Commons, that is the conversion, the common columns, the warnings and these pages, is under [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/). You need not name us.
- **No share-alike data.** Releases up to 2026-12-25.0 also had a few tables under share-alike licenses, in a folder `share-alike`. Later releases have none.
- **`osm_import`** says whether the license lets the data into OpenStreetMap: `yes`; `yes, permission on file`, where the publisher gave OpenStreetMap a permission; `needs permission`, so ask the publisher first; `not settled`, where we found no clear answer; or `no`.
  For the French Licence Ouverte it is `not settled`: the French OpenStreetMap community accepts it ([wiki page, in French](https://wiki.openstreetmap.org/wiki/FR:OpenData)), but the Foundation's page does not name it.
  The answers rest on pages of the OpenStreetMap Foundation and the OSM wiki. They are not legal advice, and OpenStreetMap has rules of its own for imports.

**The credit lines to print** for the sources you use. Put their names in the second line:

```sql
SELECT DISTINCT dataset, attribution, license_name, license_url, osm_import
FROM '{{base}}/{{edition}}/index.parquet' WHERE dataset IN ({{credit_ids}})
ORDER BY dataset;
```

Say as well that the data was changed. `conditions` in `SOURCES.csv` has what else a publisher asks for.

## Where things are

```
latest/latest.json                  the name of the newest release; the only thing here that changes, with a copy of its index beside it
{{folder}}this release, which will never change
  README.md, FIELDS.md              this page; every column, flag and rule in plain words
{{?since}}  RELEASE-NOTES.md, changes.csv     what is new, changed or gone since the release before, and why
{{/since}}{{?row_changes}}  row_changes.parquet               which `row_key` came, went, or was carried on since the release before
{{/row_changes}}{{?withdrawn}}  withdrawn.csv                     files of older releases not to be used any more
{{/withdrawn}}  SOURCES.csv, ATTRIBUTION.md       publishers, licenses, dates; the credit lines
{{?road_attributes}}  attributes.csv                    share of road with a value, by place and column
{{/road_attributes}}{{?hpms_years}}  hpms_years.csv                    which federal year to take in which US state
{{/hpms_years}}  open/<continent>/<country>/<state or countrywide>/<source>/
    <type>.parquet                  {{themes}}
    metadata.json                   dates, km, known faults, and which field became what
    LICENSE.txt, ATTRIBUTION.txt    the license and the credit line to print
```

All of it is under <{{base}}>. Countries and states have their ISO 3166 codes, in small letters in the index and in paths (`us`, `oh`) and in capitals in the tables (`US`, `US-OH`). `countrywide` means that the source is for a whole
country, though not always for every road in it.

## Something wrong?

Tell us: {{report}}. Please give `dataset` and `record_id` from the column `sources` of the row and say how you know. We do not put values of our own in place of the publisher's, so tell them too if the fault is theirs. If you are a publisher and something about
your data or your credit is not right, tell us and we will correct it or take the table out.
